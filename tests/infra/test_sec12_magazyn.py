"""US-54, SEC-12 (część statyczna) — izolacja API wewnętrznych magazynu kopii (T-22, ADR-011).

SeaweedFS w trybie `weed server` ma nieuwierzytelnione API mastera, serwera wolumenów i filera, a przez
filer można usunąć wersje kopii chronione Object Lock (T-22; ustalenie D-01 z PoC-2, dokument 09).
Test pilnuje konfiguracji `object-storage` w modelu, który zbuduje Compose (`docker compose config`):

- master, wolumeny i filer (HTTP i gRPC) nasłuchują tylko na 127.0.0.1 (`-ip.bind`) i tak się ogłaszają
  (`-ip`); metryki — jeśli ktoś je włączy — też tylko na loopback;
- na zewnątrz wyłącznie brama S3 przez HTTPS: certyfikat i klucz, bez `-s3.port.https` (wtedy port
  `-s3.port` zostałby zwykłym HTTP); Iceberg i Lance wyłączone; bez WebDAV, SFTP, MQ, osobnego
  serwera IAM i serwera diagnostycznego `-debug` (nasłuchuje na wszystkich adresach);
- magazyn nie publikuje portów na hoście, nie używa sieci hosta, a proxy `vpn-link` (jedyna droga
  z drugiego ośrodka) prowadzą do magazynu tylko na port 8333.

Wyjątek znany: port gRPC bramy S3 (`-s3.port` + 10000 = 18333) nasłuchuje na adresie `-s3.ip.bind`
(SeaweedFS 4.54 nie pozwala go wyłączyć ani związać osobno) — opis i decyzja w dokumencie 05, rozdział 5.
Część na działającym środowisku: tests/infra/check-env.sh (G1–G3: porty 8888, 9333, 8080, 18888,
19333, 18080 nieosiągalne z db-replica, 8333 osiągalny, filer działa na loopback).

Uruchomienie z katalogu głównego repozytorium (bez Docker CLI z Compose v2 testy są pomijane):

    python -m pytest tests/infra -v
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SVC = "object-storage"
LOOPBACK = "127.0.0.1"
S3_PORT = "8333"
# Flagi `weed server` włączające dodatkowe serwery sieciowe (`weed server -h`, SeaweedFS 4.54)
EXTRA_SERVERS = ("-webdav", "-sftp", "-mq.broker", "-mq.agent", "-iam", "-debug")
TRUE = {"", "true", "t", "1", "TRUE", "True", "T"}  # wartości logiczne flag Go (sama flaga = true)


@pytest.fixture(scope="module")
def compose() -> dict:
    if shutil.which("docker") is None:
        pytest.skip("brak Docker CLI")
    res = subprocess.run(
        ["docker", "compose", "-f", str(ROOT / "docker-compose.yml"), "--profile", "*", "config",
         "--format", "json"],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False,
    )
    if res.returncode != 0 and "is not a docker command" in res.stderr:
        pytest.skip("brak Docker Compose v2")
    assert res.returncode == 0, f"docker compose config: {res.stderr}"
    return json.loads(res.stdout)


@pytest.fixture(scope="module")
def storage(compose) -> dict:
    return compose["services"][SVC]


@pytest.fixture(scope="module")
def flags(storage) -> dict[str, str]:
    """Flagi `weed server` z polecenia usługi: nazwa → wartość ("" dla flagi bez wartości)."""
    assert storage.get("entrypoint") == ["/usr/bin/weed"]
    cmd = storage.get("command") or []
    assert cmd[:1] == ["server"], "object-storage: oczekiwano `weed server`"
    out: dict[str, str] = {}
    for arg in cmd[1:]:
        assert arg.startswith("-"), f"nieoczekiwany argument {arg!r}"
        name, _, value = arg.partition("=")
        out["-" + name.lstrip("-")] = value
    return out


def test_api_wewnetrzne_tylko_na_loopback(flags):
    assert flags.get("-ip.bind") == LOOPBACK, "master, wolumeny i filer muszą nasłuchiwać tylko na 127.0.0.1"
    assert flags.get("-ip") == LOOPBACK, "adres ogłaszany przez komponenty — loopback"
    assert flags.get("-metricsIp", LOOPBACK) == LOOPBACK


def test_s3_tylko_przez_https(flags):
    assert "-s3" in flags and flags["-s3"] in TRUE
    assert flags.get("-s3.port") == S3_PORT
    assert flags.get("-s3.cert.file") and flags.get("-s3.key.file"), "S3 bez TLS"
    assert "-s3.port.https" not in flags, "z -s3.port.https port -s3.port zostaje zwykłym HTTP"
    assert flags.get("-s3.config"), "tożsamości i uprawnienia S3 (dokument 05, rozdział 9: bez dostępu anonimowego)"


def test_dodatkowe_serwery_wylaczone(flags):
    assert flags.get("-s3.port.iceberg") == "0"
    assert flags.get("-s3.port.lance") == "0"
    enabled = [f for f in EXTRA_SERVERS if f in flags and flags[f] in TRUE]
    assert not enabled, f"włączone dodatkowe serwery: {enabled}"


def test_magazyn_bez_portow_na_hoscie(storage):
    assert not storage.get("ports"), "object-storage nie publikuje portów (ADR-011)"
    assert "network_mode" not in storage


def test_tunel_prowadzi_do_magazynu_tylko_na_port_s3():
    proxies = json.loads((ROOT / "wan" / "vpn-link.json").read_text())
    to_storage = [p["upstream"] for p in proxies if p["upstream"].rsplit(":", 1)[0] == SVC]
    assert to_storage == [f"{SVC}:{S3_PORT}"], to_storage
