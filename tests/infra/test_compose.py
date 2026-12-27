"""US-15, US-18, US-20, US-22 — statyczna walidacja docker-compose.yml i konfiguracji baz.

Sprawdza reguły z dokumentu 03 (rozdział 4 — sieci i segmentacja, rozdział 11 — profile, limity,
etykiety), dokumentu 05 (sekrety tylko jako pliki) i dokumentu 12 (obrazy przypięte do digestu)
na modelu, który Compose faktycznie zbuduje (`docker compose config`), a nie na samym YAML-u,
oraz parametry replikacji i kopii z dokumentu 06 (rozdziały 4 i 5) w plikach z db/.

Uruchomienie z katalogu głównego repozytorium (wymaga Docker CLI z Compose v2; bez niego testy
są pomijane):

    python -m pytest tests/infra -v

Pliki sekretów nie muszą istnieć — `docker compose config` ich nie otwiera.
"""
from __future__ import annotations

import configparser
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "docker-compose.yml"
DB = ROOT / "db"

PROFILES = {"core", "monitoring", "ai", "backup-ops", "test"}
SITES = {"edge", "dr", "global", "mgmt", "client"}

# Sieci bez `internal: true` — tylko te, przez które publikujemy porty na 127.0.0.1 hosta.
NON_INTERNAL = {"net-client", "net-ops", "net-chaos"}

# Dozwoleni członkowie sieci — dokument 03, rozdział 4: tylko usługi, które istnieją. Nowa usługa
# albo nowe podłączenie do sieci wymaga świadomej zmiany tej listy.
# backup-scheduler (US-22) jest tylko w N05: z bazą łączy się przez gniazdo uniksowe, nie przez N04.
ALLOWED_MEMBERS = {
    "net-client": {"gateway", "blackbox", "rpo-probe"},                                 # N01
    "net-edge-dmz": {"gateway", "blackbox", "app-primary"},                             # N03
    "net-edge-data": {"app-primary", "db-primary",
                      "pg-exporter-edge", "node-exporter-edge", "alloy"},               # N04
    "net-vpn-edge": {"db-primary", "backup-scheduler", "vpn-link"},                     # N05
    "net-vpn-cloud": {"vpn-link", "db-replica", "object-storage"},                      # N06
    "net-dr-front": {"gateway", "blackbox", "app-standby"},                             # N07
    "net-dr-data": {"app-standby", "db-replica", "pg-exporter-dr",
                    "node-exporter-dr", "alloy"},                                       # N08
    "net-dr-vault": {"object-storage", "backup-verifier"},                              # N09
    "net-mgmt": {"prometheus", "grafana", "blackbox", "ai-predictor", "gateway",
                 "alloy", "rpo-probe"},                                                 # N10
    "net-ops": {"grafana"},                                                             # N12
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


def mounts(svc: dict) -> dict[str, dict]:
    """Punkt montowania w kontenerze → wpis `volumes` (bind albo wolumen nazwany)."""
    return {m["target"]: m for m in svc.get("volumes") or []}


def secret_files(svc: dict) -> dict[str, str]:
    """Nazwa pliku w /run/secrets → nazwa sekretu z sekcji `secrets:`."""
    return {Path(s.get("target") or s["source"]).name: s["source"] for s in svc.get("secrets") or []}


def same_path(source: str, path: Path) -> bool:
    return Path(source).resolve() == path.resolve()


def pg_conf(path: Path) -> dict[str, str]:
    """postgresql.conf → {parametr: wartość bez apostrofów}; pomija komentarze i puste linie."""
    out = {}
    for line in path.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            key, value = (x.strip() for x in line.split("=", 1))
            out[key] = value.strip("'")
    return out


def pgbr_conf(name: str) -> configparser.RawConfigParser:
    conf = configparser.RawConfigParser()
    conf.read_string((DB / "config" / name).read_text())
    return conf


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
    # dokument 03, rozdział 11: stale działające profile core i monitoring ok. 3,9 GiB, razem
    # z usługami na żądanie (ai, backup-ops, test) 4,9 GiB; dokument 12, rozdział 1: Docker
    # na laptopie ma >= 6 GB pamięci
    def suma(names) -> int:
        return sum(int(services[n]["deploy"]["resources"]["limits"]["memory"]) for n in names)

    stale = [n for n, s in services.items() if set(s["profiles"]) & {"core", "monitoring"}]
    assert suma(stale) <= 4 * 1024**3, f"core + monitoring: {suma(stale) / 1024**3:.2f} GiB > 4 GiB"
    assert suma(services) <= 6 * 1024**3, f"wszystkie profile: {suma(services) / 1024**3:.2f} GiB > 6 GiB"


def test_gomemlimit_seaweedfs_ponizej_limitu_pamieci(services):
    # US-22: bez miękkiego limitu Go sterta SeaweedFS po serii kopii dochodziła do limitu cgroup
    svc = services["object-storage"]
    m = re.fullmatch(r"(\d+)MiB", str((svc.get("environment") or {}).get("GOMEMLIMIT", "")))
    assert m, "object-storage: brak GOMEMLIMIT w MiB"
    limit = int(svc["deploy"]["resources"]["limits"]["memory"])
    assert int(m[1]) * 1024**2 <= 0.85 * limit, "GOMEMLIMIT musi zostawić zapas poniżej limitu kontenera"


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


def test_sondy_i_alloy_nasluchuja_tylko_w_sieci_monitoringu(services):
    # D-11: blackbox stoi też w sieci klienta, a jego /probe odpytuje dowolny adres; Alloy — w sieciach baz
    def adres(usluga: str) -> str:
        return services[usluga]["networks"]["net-mgmt"]["ipv4_address"]
    assert f"--web.listen-address={adres('blackbox')}:9115" in services["blackbox"]["command"]
    assert f"--server.http.listen-addr={adres('alloy')}:12345" in services["alloy"]["command"]
    assert services["rpo-probe"]["environment"]["FENIKS_PROBE_METRICS_HOST"] == adres("rpo-probe")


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


# --------------------------------------------------------------------------- replikacja i kopie (US-20, US-22)

PGBR_CONF = "/etc/pgbackrest/pgbackrest.conf"
WRITER_EDGE = {"s3_key": "pgbr_writer_edge_key", "s3_key_secret": "pgbr_writer_edge_secret"}
READER = {"s3_key": "pgbr_reader_key", "s3_key_secret": "pgbr_reader_secret"}


def test_archiwizacja_wal_i_zapasowe_zrodlo_wal_repliki():
    # dokument 06: rozdział 4 (replikacja, restore_command) i rozdział 5 (archiwizacja WAL)
    conf = pg_conf(DB / "config" / "postgresql.conf")
    assert conf["wal_level"] == "replica"
    assert conf["archive_mode"] == "on"
    assert conf["archive_command"] == "pgbackrest --stanza=feniks archive-push %p"
    assert conf["archive_timeout"] == "60", "segment WAL najpóźniej co 60 s (FR-04)"
    assert conf["restore_command"] == 'pgbackrest --stanza=feniks archive-get %f "%p"'
    assert conf["max_slot_wal_keep_size"] == "2GB", "limit WAL zatrzymanego przez slot (T-18)"


def test_slot_dr_slot_tworzy_inicjalizacja_bazy_glownej(services):
    sql = (DB / "init" / "30-replication.sql").read_text()
    assert re.search(r"pg_create_physical_replication_slot\('dr_slot',\s*true\)", sql), \
        "slot dr_slot z natychmiastową rezerwacją WAL"
    init = mounts(services["db-primary"])["/docker-entrypoint-initdb.d"]
    assert same_path(init["source"], DB / "init")
    assert "--slot=dr_slot" in (DB / "scripts" / "replica-start.sh").read_text()


def test_pgbackrest_edge_przez_tunel_kluczem_zapisu(services):
    g = pgbr_conf("pgbackrest-edge.conf")["global"]
    # F08: dr-s3.vpn:18333 → vpn-link → object-storage:8333
    assert (g["repo1-s3-endpoint"], g["repo1-storage-port"]) == ("dr-s3.vpn", "18333")
    # retencja w konfiguracji pgBackRest (ADR-012: bez backup-maint) — expire musi działać
    assert g["repo1-retention-full"] == "3"
    assert g.get("expire-auto", "y") == "y", "expire-auto=n wyłączyłoby retencję"
    # paczki małych plików: kilka obiektów S3 na kopię zamiast ok. 1300
    assert g.get("repo1-bundle") == "y"
    for name in ("db-primary", "backup-scheduler"):
        svc = services[name]
        conf = mounts(svc)[PGBR_CONF]
        assert same_path(conf["source"], DB / "config" / "pgbackrest-edge.conf") and conf.get("read_only"), name
        sec = secret_files(svc)
        assert {k: sec.get(k) for k in WRITER_EDGE} == WRITER_EDGE, f"{name}: klucz pgbr-writer-edge"
        assert (sec.get("repo_cipher_pass"), sec.get("ca.crt")) == ("repo_cipher_pass", "ca_crt"), name


def test_pgbackrest_dr_bezposrednio_kluczem_odczytu(services):
    g = pgbr_conf("pgbackrest-dr.conf")["global"]
    # F09: replika → object-storage:8333 w N06, bez tunelu
    assert (g["repo1-s3-endpoint"], g["repo1-storage-port"]) == ("object-storage", "8333")
    svc = services["db-replica"]
    assert "net-vpn-cloud" in nets_of(svc) & nets_of(services["object-storage"])
    conf = mounts(svc)[PGBR_CONF]
    assert same_path(conf["source"], DB / "config" / "pgbackrest-dr.conf") and conf.get("read_only")
    sec = secret_files(svc)
    assert {k: sec.get(k) for k in READER} == READER, "db-replica: klucz pgbr-reader"
    assert not set(sec.values()) & set(WRITER_EDGE.values()), "replika nie dostaje klucza zapisu"
    assert sec.get("repo_cipher_pass") == "repo_cipher_pass"


def test_repozytorium_wspolne_dla_edge_i_dr():
    edge, dr = pgbr_conf("pgbackrest-edge.conf"), pgbr_conf("pgbackrest-dr.conf")
    for key in ("repo1-type", "repo1-path", "repo1-s3-bucket", "repo1-s3-region", "repo1-s3-uri-style",
                "repo1-cipher-type", "repo1-storage-verify-tls", "repo1-storage-ca-file"):
        assert edge["global"][key] == dr["global"][key], key
    # po promocji repliki kopie i expire w DR (US-26) idą do tego samego repozytorium — te same zasady
    for key in ("repo1-retention-full", "repo1-bundle", "compress-type"):
        assert edge["global"][key] == dr["global"][key], key
    assert edge["global"]["repo1-s3-bucket"] == "feniks-pgbackrest"
    assert edge["global"]["repo1-cipher-type"] == "aes-256-cbc", "szyfrowanie po stronie klienta (SR-06)"
    assert edge["global"]["repo1-storage-verify-tls"] == "y"
    assert edge["feniks"]["pg1-path"] == dr["feniks"]["pg1-path"] == "/var/lib/postgresql/18/docker"


def test_konfiguracja_pgbackrest_bez_sekretow():
    # klucze S3 i hasło szyfrowania tylko z plików /run/secrets (feniks-entrypoint.sh → conf.d)
    for name in ("pgbackrest-edge.conf", "pgbackrest-dr.conf"):
        conf = pgbr_conf(name)
        keys = {k for section in conf.sections() for k in conf[section]}
        assert not keys & {"repo1-s3-key", "repo1-s3-key-secret", "repo1-cipher-pass"}, name


def test_backup_scheduler_w_edge_tylko_z_tunelem_i_gniazdem(services):
    svc, prim = services["backup-scheduler"], services["db-primary"]
    assert svc["profiles"] == ["core"] and svc["labels"]["feniks.site"] == "edge"
    assert svc["image"] == prim["image"], "ten sam obraz co baza (pgBackRest, supercronic)"
    # S3 wyłącznie przez tunel (N05); z bazą — przez gniazdo uniksowe, bez sieci N04
    assert nets_of(svc) == {"net-vpn-edge"}
    m, pm = mounts(svc), mounts(prim)
    assert m["/var/lib/postgresql"]["source"] == pm["/var/lib/postgresql"]["source"] == "edge-pgdata"
    assert m["/var/lib/postgresql"].get("read_only"), "pliki klastra tylko do odczytu"
    assert m["/run/postgresql"]["source"] == pm["/run/postgresql"]["source"] == "edge-pgsocket"
    assert m["/run/postgresql"].get("read_only")
    assert set(secret_files(svc)) == {"ca.crt", "s3_key", "s3_key_secret", "repo_cipher_pass"}
    assert svc["depends_on"]["db-primary"]["condition"] == "service_healthy"
    assert svc.get("healthcheck", {}).get("test"), "healthcheck: stanza gotowa"


def test_harmonogram_kopii_pelnej_i_roznicowej():
    # dokument 06, rozdział 5 (laboratorium): kopia pełna co 24 h, różnicowa co 1 h
    jobs = {}
    for line in (DB / "config" / "backup.crontab").read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            fields = line.split()
            jobs[" ".join(fields[5:])] = fields[:5]
    assert set(jobs) == {"backup.sh full", "backup.sh diff"}
    full, diff = jobs["backup.sh full"], jobs["backup.sh diff"]
    assert full[0].isdigit() and full[1].isdigit() and full[2:] == ["*", "*", "*"], f"pełna raz na dobę: {full}"
    assert diff[0].isdigit() and diff[1:] == ["*", "*", "*", "*"], f"różnicowa co godzinę: {diff}"
    assert full[0] != diff[0], "różne minuty — kopia różnicowa nie trafia na pełną"


def test_supercronic_przypiety_do_wersji_i_sum_sha256():
    df = (DB / "image" / "Dockerfile").read_text()
    assert re.search(r"^ARG SUPERCRONIC_VERSION=v\d+\.\d+\.\d+$", df, re.MULTILINE)
    for arch in ("AMD64", "ARM64"):
        assert re.search(rf"^ARG SUPERCRONIC_SHA256_{arch}=[0-9a-f]{{64}}$", df, re.MULTILINE), arch
    assert "sha256sum -c" in df, "pobrany plik musi być sprawdzony sumą SHA-256"
