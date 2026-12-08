"""US-15, US-18 — statyczna walidacja docker-compose.yml.

Sprawdza reguły z dokumentu 03 (rozdział 4 — sieci i segmentacja, rozdział 11 — profile, limity,
etykiety), dokumentu 05 (sekrety tylko jako pliki) i dokumentu 12 (obrazy przypięte do digestu)
na modelu, który Compose faktycznie zbuduje (`docker compose config`), a nie na samym YAML-u.

Uruchomienie z katalogu głównego repozytorium (wymaga Docker CLI z Compose v2; bez niego testy
są pomijane):

    python -m pytest tests/infra -v

Pliki sekretów nie muszą istnieć — `docker compose config` ich nie otwiera.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "docker-compose.yml"

PROFILES = {"core", "monitoring", "ai", "backup-ops", "test"}
SITES = {"edge", "dr", "global", "mgmt", "client"}

# Sieci bez `internal: true` — tylko te, przez które publikujemy porty na 127.0.0.1 hosta.
NON_INTERNAL = {"net-client", "net-ops", "net-chaos"}

# Dozwoleni członkowie sieci — dokument 03, rozdział 4, po ADR-012: bez N02 net-inet (Won't),
# jeden agent `alloy` zamiast alloy-edge i alloy-dr. Usługi Should i usługi, które dodadzą
# właściciele innych zadań, są tu z góry, żeby ich dodanie nie wymagało zmiany testu.
ALLOWED_MEMBERS = {
    "net-client": {"gateway", "blackbox", "loadgen", "rpo-probe"},                      # N01
    "net-edge-dmz": {"gateway", "blackbox", "app-primary"},                             # N03
    "net-edge-data": {"app-primary", "db-primary", "backup-scheduler",
                      "pg-exporter-edge", "node-exporter-edge", "alloy"},               # N04
    "net-vpn-edge": {"db-primary", "backup-scheduler", "vpn-link"},                     # N05
    "net-vpn-cloud": {"vpn-link", "db-replica", "object-storage"},                      # N06
    "net-dr-front": {"gateway", "blackbox", "app-standby"},                             # N07
    "net-dr-data": {"app-standby", "db-replica", "pg-exporter-dr",
                    "node-exporter-dr", "alloy"},                                       # N08
    "net-dr-vault": {"object-storage", "backup-verifier", "alloy"},                     # N09
    "net-mgmt": {"prometheus", "alertmanager", "grafana", "loki", "blackbox",
                 "ai-predictor", "mailpit", "gateway", "alloy", "rpo-probe"},           # N10
    "net-logs": {"socket-proxy", "alloy"},                                              # N11 (Should)
    "net-ops": {"grafana", "mailpit", "loadgen"},                                       # N12
    "net-chaos": {"vpn-link"},                                                          # N13
}

EDGE_NETS = {"net-edge-dmz", "net-edge-data", "net-vpn-edge"}
DR_NETS = {"net-vpn-cloud", "net-dr-front", "net-dr-data", "net-dr-vault"}
EDGE_DATA = {"net-edge-data", "net-vpn-edge"}
DR_DATA = {"net-vpn-cloud", "net-dr-data", "net-dr-vault"}
APPS = {"app-primary", "app-standby"}

PINNED_IMAGE = re.compile(r"^[^@\s]+:[^@\s]+@sha256:[0-9a-f]{64}$")
SECRET_LIKE = re.compile(r"PASS|SECRET|TOKEN|KEY", re.IGNORECASE)


@pytest.fixture(scope="module")
def compose() -> dict:
    if shutil.which("docker") is None:
        pytest.skip("brak Docker CLI")
    res = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), "--profile", "*", "config", "--format", "json"],
        cwd=ROOT, capture_output=True, text=True, timeout=60, check=False,
    )
    if res.returncode != 0 and "is not a docker command" in res.stderr:
        pytest.skip("brak Docker Compose v2")
    assert res.returncode == 0, f"docker compose config: {res.stderr}"
    return json.loads(res.stdout)


@pytest.fixture(scope="module")
def services(compose: dict) -> dict:
    return compose["services"]


def members(services: dict) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for name, svc in services.items():
        for net in svc.get("networks") or {}:
            out.setdefault(net, set()).add(name)
    return out


def nets_of(svc: dict) -> set[str]:
    return set(svc.get("networks") or {})


# --------------------------------------------------------------------------- profile, etykiety, limity

def test_kazda_usluga_ma_profil(services):
    bez = {n for n, s in services.items() if not s.get("profiles")}
    assert not bez, f"usługi bez profilu uruchomią się przy samym `docker compose up`: {bez}"
    zle = {n: s["profiles"] for n, s in services.items() if not set(s["profiles"]) <= PROFILES}
    assert not zle, f"nieznane profile (dozwolone: {sorted(PROFILES)}): {zle}"


def test_kazda_usluga_ma_etykiety_feniks(services):
    for name, svc in services.items():
        labels = svc.get("labels") or {}
        assert labels.get("feniks.lab") == "true", f"{name}: brak etykiety feniks.lab=true"
        assert labels.get("feniks.site") in SITES, f"{name}: feniks.site musi być jednym z {sorted(SITES)}"


def test_kazda_usluga_ma_limity_cpu_i_pamieci(services):
    for name, svc in services.items():
        limits = (svc.get("deploy") or {}).get("resources", {}).get("limits", {})
        assert float(limits.get("cpus", 0)) > 0, f"{name}: brak limitu CPU"
        assert int(limits.get("memory", 0)) > 0, f"{name}: brak limitu pamięci"


def test_suma_limitow_pamieci_miesci_sie_w_budzecie(services):
    # dokument 03, rozdział 11: stale działające profile core i monitoring ok. 3,7 GiB, razem
    # z usługami na żądanie (ai, backup-ops, test) ok. 4,8 GB; dokument 12, rozdział 1: Docker
    # na laptopie ma >= 6 GB pamięci
    def suma(names) -> int:
        return sum(int(services[n]["deploy"]["resources"]["limits"]["memory"]) for n in names)

    stale = [n for n, s in services.items() if set(s["profiles"]) & {"core", "monitoring"}]
    assert suma(stale) <= 4 * 1024**3, f"core + monitoring: {suma(stale) / 1024**3:.2f} GiB > 4 GiB"
    assert suma(services) <= 6 * 1024**3, f"wszystkie profile: {suma(services) / 1024**3:.2f} GiB > 6 GiB"


def test_bez_automatycznego_restartu(services):
    # awaria wstrzyknięta w teście DR ma trwać do decyzji operatora (odgrodzenie Edge, RB-01)
    zle = {n: s["restart"] for n, s in services.items() if s.get("restart") not in (None, "no")}
    assert not zle, f"usługi z polityką restart: {zle}"


# --------------------------------------------------------------------------- obrazy i sekrety

def test_obrazy_przypiete_do_wersji_i_digestu(services):
    for name, svc in services.items():
        if "build" in svc:
            continue  # obrazy budowane lokalnie — patrz test_dockerfile_bazy_przypiete
        assert PINNED_IMAGE.match(svc.get("image", "")), f"{name}: obraz bez wersji i digestu: {svc.get('image')}"


def test_dockerfile_bazy_przypiete(services):
    dockerfiles = {Path(s["build"]["context"]) / s["build"].get("dockerfile", "Dockerfile")
                   for s in services.values() if "build" in s}
    sprawdzone = 0
    for df in sorted(dockerfiles):
        if not df.exists():
            continue  # kod usługi jeszcze nie trafił do main (np. app/ z PR US-10)
        for line in df.read_text().splitlines():
            if line.strip().upper().startswith("FROM "):
                ref = line.split()[1]
                assert PINNED_IMAGE.match(ref), f"{df.relative_to(ROOT)}: obraz bazowy bez digestu: {ref}"
                sprawdzone += 1
    assert sprawdzone, "nie znaleziono żadnego Dockerfile do sprawdzenia"


def test_sekrety_nie_trafiaja_do_zmiennych_srodowiskowych(services):
    # dokument 05, rozdział 6: tylko pliki w /run/secrets (zmienne widać w `docker inspect`)
    for name, svc in services.items():
        for var in svc.get("environment") or {}:
            if SECRET_LIKE.search(var):
                assert var.endswith("_FILE"), f"{name}: {var} wygląda na sekret w zmiennej środowiskowej"


# --------------------------------------------------------------------------- sieci i segmentacja

def test_porty_tylko_na_localhost(services):
    for name, svc in services.items():
        for port in svc.get("ports") or []:
            assert port.get("host_ip") == "127.0.0.1", f"{name}: port {port.get('published')} poza 127.0.0.1"


def test_sieci_wewnetrzne(compose):
    for name, net in compose["networks"].items():
        if name in NON_INTERNAL:
            continue
        assert net.get("internal") is True, f"{name}: sieć ośrodka musi być internal (bez Internetu)"


def test_brak_sieci_i_lacza_won_t(compose, services):
    assert "net-inet" not in compose["networks"], "N02 net-inet jest Won't (ADR-012)"
    assert "inet-link" not in services, "C02 inet-link jest Won't (ADR-012)"


def test_czlonkowie_sieci_zgodni_z_dokumentem_03(services):
    for net, names in members(services).items():
        assert net in ALLOWED_MEMBERS, f"sieć {net} spoza dokumentu 03"
        obce = names - ALLOWED_MEMBERS[net]
        assert not obce, f"{net}: usługi spoza dokumentu 03, rozdział 4: {sorted(obce)}"


def test_edge_i_dr_nie_maja_wspolnej_sieci(services):
    for net, names in members(services).items():
        sites = {services[n]["labels"]["feniks.site"] for n in names}
        assert not {"edge", "dr"} <= sites, f"{net} łączy usługi Edge i DR: {sorted(names)}"
        if net in EDGE_NETS:
            assert "dr" not in sites, f"{net} (strefa Edge) zawiera usługę DR"
        if net in DR_NETS:
            assert "edge" not in sites, f"{net} (strefa DR) zawiera usługę Edge"


def test_tunel_to_jedyna_droga_danych_miedzy_osrodkami(services):
    oba_tunele = {n for n, s in services.items() if {"net-vpn-edge", "net-vpn-cloud"} <= nets_of(s)}
    assert oba_tunele == {"vpn-link"}, f"obie strony tunelu łączy tylko vpn-link, a są: {oba_tunele}"
    # Wyjątek: jeden agent Alloy dla obu ośrodków (ADR-012) — kontener w kilku sieciach
    # nie przekazuje ruchu między nimi, więc nie tworzy ścieżki baza ↔ baza ani baza ↔ S3.
    most = {n for n, s in services.items() if nets_of(s) & EDGE_DATA and nets_of(s) & DR_DATA}
    obce = most - {"vpn-link", "alloy"}
    assert not obce, f"usługi spinające dane Edge i DR poza tunelem: {obce}"


def test_aplikacje_bez_dostepu_do_tunelu_i_magazynu_kopii(services):
    # SEC-03 (część statyczna): aplikacje nie mają ścieżki do S3 ani do łącza WAN
    for name in APPS & services.keys():
        zakazane = nets_of(services[name]) & {"net-vpn-edge", "net-vpn-cloud", "net-dr-vault"}
        assert not zakazane, f"{name} w sieciach tunelu lub sejfu: {zakazane}"


def test_api_vpn_link_tylko_z_hosta(services):
    vpn = services["vpn-link"]
    chaos_ip = vpn["networks"]["net-chaos"]["ipv4_address"]
    assert f"-host={chaos_ip}" in vpn["command"], "API Toxiproxy musi nasłuchiwać tylko w net-chaos"
    assert [(p["host_ip"], p["target"]) for p in vpn["ports"]] == [("127.0.0.1", 8474)]


def test_proxy_vpn_link_zgodne_z_przeplywami_f07_f08(services):
    vpn = services["vpn-link"]["networks"]
    proxies = {p["name"]: p for p in json.loads((ROOT / "wan" / "vpn-link.json").read_text())}
    assert set(proxies) == {"edge-pg", "dr-s3"}
    # F07: replika (strona DR) → edge-db.vpn:15432 → db-primary:5432
    assert proxies["edge-pg"]["listen"] == f"{vpn['net-vpn-cloud']['ipv4_address']}:15432"
    assert proxies["edge-pg"]["upstream"] == "db-primary:5432"
    assert "edge-db.vpn" in vpn["net-vpn-cloud"]["aliases"]
    # F08: Edge → dr-s3.vpn:18333 → object-storage:8333
    assert proxies["dr-s3"]["listen"] == f"{vpn['net-vpn-edge']['ipv4_address']}:18333"
    assert proxies["dr-s3"]["upstream"] == "object-storage:8333"
    assert "dr-s3.vpn" in vpn["net-vpn-edge"]["aliases"]
