"""US-16, US-30 — generator sekretów i lokalnego PKI `scripts/init-secrets.sh` (wywołuje go `make init`).

Uruchamia skrypt w katalogu tymczasowym i sprawdza: komplet plików dla sekcji `secrets:` w
docker-compose.yml, uprawnienia, certyfikaty (podpis lokalnego CA, nazwy SAN, okres ważności), hasła,
klucze API i plik ich skrótów, tożsamości S3 z szablonu storage/s3-identities.json, ponowne uruchomienie
(niczego nie zmienia, uzupełnia tylko brakujące pliki) oraz odmowy: katalog w repozytorium, którego Git
nie ignoruje, i plik pochodny niezgodny z kluczami.

Wymaga bash, openssl i git (bez nich testy są pomijane); porównanie z docker-compose.yml — Docker CLI
z Compose v2. Uruchomienie z katalogu głównego repozytorium:

    python -m pytest tests/infra -v
"""
from __future__ import annotations

import configparser
import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "init-secrets.sh"
TEMPLATE = ROOT / "storage" / "s3-identities.json"

# usługa → nazwy SAN (dokument 05, rozdział 7; aliasy tunelu — dokument 03, rozdział 4)
SANS = {
    "gateway": ["DNS:gateway", "DNS:localhost", "DNS:feniks.test", "IP:127.0.0.1"],
    "app-primary": ["DNS:app-primary"],
    "app-standby": ["DNS:app-standby"],
    "db-primary": ["DNS:db-primary", "DNS:edge-db.vpn"],
    "db-replica": ["DNS:db-replica"],
    "object-storage": ["DNS:object-storage", "DNS:dr-s3.vpn"],
}
PASSWORDS = ["postgres_password", "app_rw_password", "replicator_password", "monitoring_password",
             "dr_operator_password", "grafana_admin_password", "repo_cipher_pass"]
S3_KEYS = ["breakglass", "pgbr_writer_edge", "pgbr_writer_dr", "pgbr_reader"]
API_CLIENTS = {"loadgen": "orders:read,orders:write", "rpo-probe": "probe:write"}

# Pliki spoza sekcji `secrets:` Compose (nagłówek skryptu): klucz CA, break-glass, zapis w DR (US-26)
# i klucze API (US-12)
EXTRA = {"ca-private/ca.key", "breakglass_key", "breakglass_secret", "pgbr_writer_dr_key",
         "pgbr_writer_dr_secret", "api_key_loadgen", "api_key_rpo_probe", "api_key_hashes"}
# 0644: pliki czytane w kontenerach przez użytkownika innego niż root (nagłówek skryptu, PUBLIC)
PUBLIC = {"pki/gateway.key", "pki/app-primary.key", "pki/app-standby.key", "app_rw_password",
          "monitoring_password", "grafana_admin_password", "api_key_hashes", "api_key_loadgen",
          "api_key_rpo_probe"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def tools_or_skip() -> None:
    for tool in ("bash", "openssl", "git"):
        if shutil.which(tool) is None:
            pytest.skip(f"brak {tool}")


def run(out: Path, *, check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(["bash", str(SCRIPT), str(out)], capture_output=True, text=True, timeout=120,
                         check=False)
    if check:
        assert res.returncode == 0, res.stdout + res.stderr
    return res


def files(d: Path) -> dict[str, Path]:
    return {p.relative_to(d).as_posix(): p for p in sorted(d.rglob("*")) if p.is_file()}


def snapshot(d: Path) -> dict[str, tuple[bytes, int, int]]:
    return {k: (p.read_bytes(), p.stat().st_mode, p.stat().st_mtime_ns) for k, p in files(d).items()}


def openssl(*args: str) -> str:
    res = subprocess.run(["openssl", *args], capture_output=True, text=True, timeout=30, check=False)
    assert res.returncode == 0, res.stderr
    return res.stdout


def cert_sans(path: Path) -> list[str]:
    text = openssl("x509", "-noout", "-text", "-in", str(path))
    m = re.search(r"X509v3 Subject Alternative Name:.*?\n\s*(.+)", text)
    assert m, f"{path.name}: brak SAN"
    return [s.strip().replace("IP Address:", "IP:") for s in m.group(1).split(",")]


def cert_days(path: Path) -> int:
    dates = dict(line.split("=", 1) for line in openssl("x509", "-noout", "-dates", "-in", str(path)).splitlines())
    fmt = "%b %d %H:%M:%S %Y %Z"
    start, end = (datetime.strptime(dates[k], fmt) for k in ("notBefore", "notAfter"))
    return (end - start).days


@pytest.fixture(scope="module")
def generated(tmp_path_factory) -> Path:
    tools_or_skip()
    out = tmp_path_factory.mktemp("sekrety") / "secrets"
    run(out)
    return out


@pytest.fixture
def copy(generated, tmp_path) -> Path:
    dst = tmp_path / "secrets"
    shutil.copytree(generated, dst)
    return dst


@pytest.fixture(scope="module")
def compose_secret_files(generated) -> set[str]:
    """Pliki z sekcji `secrets:` w docker-compose.yml, względem katalogu sekretów."""
    if shutil.which("docker") is None:
        pytest.skip("brak Docker CLI")
    res = subprocess.run(
        ["docker", "compose", "-f", str(ROOT / "docker-compose.yml"), "--profile", "*", "config",
         "--format", "json"],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False,
        env={**os.environ, "FENIKS_SECRETS_DIR": str(generated)},
    )
    if res.returncode != 0 and "is not a docker command" in res.stderr:
        pytest.skip("brak Docker Compose v2")
    assert res.returncode == 0, res.stderr
    paths = [Path(s["file"]) for s in json.loads(res.stdout)["secrets"].values()]
    assert all(p.is_relative_to(generated) for p in paths), paths
    return {p.relative_to(generated).as_posix() for p in paths}


def test_komplet_plikow_dla_compose(generated, compose_secret_files):
    have = set(files(generated))
    assert compose_secret_files <= have, f"brak: {sorted(compose_secret_files - have)}"
    assert have == compose_secret_files | EXTRA, f"nieoczekiwane: {sorted(have - compose_secret_files - EXTRA)}"


def test_uprawnienia(generated):
    for d in (generated, generated / "pki", generated / "ca-private"):
        assert d.stat().st_mode & 0o777 == 0o700, d
    for name, p in files(generated).items():
        want = 0o644 if name in PUBLIC or name.endswith(".crt") else 0o600
        assert p.stat().st_mode & 0o777 == want, f"{name}: {oct(p.stat().st_mode & 0o777)}"


def test_certyfikaty_uslug(generated):
    pki = generated / "pki"
    ca = pki / "ca.crt"
    assert "CA:TRUE" in openssl("x509", "-noout", "-text", "-in", str(ca))
    assert cert_days(ca) == 365
    for svc, sans in SANS.items():
        crt, key = pki / f"{svc}.crt", pki / f"{svc}.key"
        assert openssl("verify", "-CAfile", str(ca), str(crt)).strip().endswith("OK")
        assert cert_sans(crt) == sans, svc
        assert cert_days(crt) == 90, svc
        text = openssl("x509", "-noout", "-text", "-in", str(crt))
        assert "CA:FALSE" in text and "TLS Web Server Authentication" in text, svc
        assert openssl("x509", "-noout", "-pubkey", "-in", str(crt)) == openssl("pkey", "-pubout", "-in", str(key))


def test_hasla_losowe_i_rozne(generated):
    values = [(generated / f).read_text() for f in PASSWORDS]
    assert all(HEX64.match(v) for v in values)  # 64 znaki, bez znaku nowej linii
    assert len(set(values)) == len(values)


def test_klucze_api_i_plik_skrotow(generated):
    lines = [ln for ln in (generated / "api_key_hashes").read_text().splitlines() if not ln.startswith("#")]
    want = []
    for client, scopes in API_CLIENTS.items():
        key = (generated / f"api_key_{client.replace('-', '_')}").read_text()
        assert HEX64.match(key), client  # 32 losowe bajty jako 64 małe znaki szesnastkowe, bez \n
        want.append(f"{client} {hashlib.sha256(key.encode()).hexdigest()} {scopes}")
    assert lines == want


def test_tozsamosci_s3_z_szablonu(generated):
    got = json.loads((generated / "s3_identities.json").read_text())
    template = json.loads(TEMPLATE.read_text())
    assert [i["name"] for i in got["identities"]] == [i["name"] for i in template["identities"]]
    assert [i["actions"] for i in got["identities"]] == [i["actions"] for i in template["identities"]]
    creds = {(c["accessKey"], c["secretKey"]) for i in got["identities"] for c in i["credentials"]}
    files_ = {((generated / f"{k}_key").read_text(), (generated / f"{k}_secret").read_text()) for k in S3_KEYS}
    assert creds == files_
    assert all(len(a) == 20 and len(s) == 40 for a, s in creds)


def test_bucket_w_uprawnieniach_s3_zgodny_z_pgbackrest():
    buckets = set()
    for name in ("pgbackrest-edge.conf", "pgbackrest-dr.conf"):
        c = configparser.RawConfigParser()
        c.read(ROOT / "db" / "config" / name)
        buckets.add(c["global"]["repo1-s3-bucket"])
    scoped = {a.split(":", 1)[1] for i in json.loads(TEMPLATE.read_text())["identities"]
              for a in i["actions"] if ":" in a}
    assert len(buckets) == 1 and scoped == buckets


def test_ponowne_uruchomienie_niczego_nie_zmienia(copy):
    before = snapshot(copy)
    res = run(copy)
    assert "bez zmian" in res.stdout
    assert snapshot(copy) == before


def test_uzupelnia_tylko_brakujace_pliki(copy):
    pki = copy / "pki"
    key_before = (pki / "gateway.key").read_bytes()
    serial_before = openssl("x509", "-noout", "-serial", "-in", str(pki / "gateway.crt"))
    (copy / "monitoring_password").unlink()
    (pki / "gateway.crt").unlink()
    before = snapshot(copy)
    res = run(copy)
    assert res.stdout.split().count("monitoring_password") == 1
    assert "pki/gateway.crt" in res.stdout
    after = snapshot(copy)
    assert {k: after[k] for k in before} == before  # pozostałe pliki bez zmian
    assert (pki / "gateway.key").read_bytes() == key_before  # odnowienie: nowy certyfikat, ten sam klucz
    assert openssl("x509", "-noout", "-serial", "-in", str(pki / "gateway.crt")) != serial_before
    assert cert_sans(pki / "gateway.crt") == SANS["gateway"]


@pytest.mark.parametrize("key_file, derived", [("api_key_loadgen", "api_key_hashes"),
                                               ("pgbr_reader_secret", "s3_identities.json")])
def test_plik_pochodny_niezgodny_z_kluczem(copy, key_file, derived):
    (copy / key_file).write_text("0" * len((copy / key_file).read_text()))
    res = run(copy, check=False)
    assert res.returncode != 0 and derived in res.stderr
    (copy / derived).unlink()  # procedura z komunikatu: usuń plik pochodny i uruchom ponownie
    run(copy)
    assert (copy / key_file).read_text().strip("0") == ""  # klucza nie nadpisał
    assert run(copy).returncode == 0


def test_certyfikat_bez_wymaganej_nazwy_san(copy):
    pki = copy / "pki"
    shutil.copy(pki / "db-replica.crt", pki / "db-primary.crt")  # inny certyfikat tego samego CA
    shutil.copy(pki / "db-replica.key", pki / "db-primary.key")
    res = run(copy, check=False)
    assert res.returncode != 0 and "pki/db-primary.crt" in res.stderr and "edge-db.vpn" in res.stderr


def test_odmowa_katalogu_w_repozytorium():
    tools_or_skip()
    target = ROOT / "docs" / "sekrety-test-odmowy"
    res = run(target, check=False)
    assert res.returncode != 0 and "nie jest ignorowany" in res.stderr
    assert not target.exists()
    res = run(ROOT, check=False)
    assert res.returncode != 0 and "katalog repozytorium" in res.stderr
