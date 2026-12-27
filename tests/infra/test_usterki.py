"""Regresja usterek z listy w dokumencie 09, rozdział 9 (US-47) — kontrole statyczne, działają w CI.

D-03 — po nagłej awarii Edge klient czekał ok. 20 s na 503 (limity połączenia w bramie);
D-04 — panel „Ośrodek, który potwierdza zapisy kontrolne” na D1 był zawsze zielony;
D-05 — PostgreSQL nie zapisywał śladu zmian danych, którego wymaga SR-10 (dokumenty 02, 04 i 05);
D-06 — `make up` bez pliku .env uruchamiał tylko profil core, bez monitoringu (wykryte testem INT-02);
D-10 — kampania AI zostawiała kopię WAL poprzedniego klastra, więc drugi przebieg nie wstawał;
D-11 — sonda blackbox odpowiadała w sieci klienta — test w test_compose.py (nasłuch tylko w net-mgmt);
D-12 — model brał zamknięcie bezczynnego połączenia z puli aplikacji za zapowiedź awarii (fałszywy alarm);
D-13 — `make restore` w środowisku `make demo` przepełniał mały wolumen WAL i zostawiał bazę bez startu;
D-14 — luki w `make audit` (testy w test_config_review.py);
D-15 — INT-02 bez kontenera usuwał na końcu dane zatrzymanego środowiska;
D-16 — zatrzymana sonda blackbox nie zapalała żadnego alertu (testy promtool), a D1 trzymał ostatni znany stan;
D-17 — wolne zapytanie zapisywało w logu bazy cały skrót klucza API;
D-18 — przekroczony czas kroku przerywał procedurę bez raportu, a D1 pokazywał poprzedni, dobry wynik;
D-19 — INT-02 sprawdzał usługi tylko po starcie, więc nie zauważał tej, która padła w trakcie testu.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import opslib  # noqa: E402
import verify_backup  # noqa: E402
from restore import polecenia_podmiany  # noqa: E402

HAPROXY = (ROOT / "gateway" / "haproxy.cfg").read_text(encoding="utf-8")
POSTGRES = (ROOT / "db" / "config" / "postgresql.conf").read_text(encoding="utf-8")
D1 = json.loads((ROOT / "monitoring/grafana/dashboards/d1-ciaglosc-dzialania.json").read_text(encoding="utf-8"))
KARTA = json.loads((ROOT / "ai" / "model" / "model-card.json").read_text(encoding="utf-8"))

LIMIT_503_S = 6  # najdłuższe oczekiwanie klienta na 503, gdy serwer nie odpowiada na połączenie


def ustawienie(nazwa: str) -> str:
    m = re.search(rf"^{nazwa}\s*=\s*'?([^'\n#]+?)'?\s*(?:#.*)?$", POSTGRES, re.M)
    assert m, f"brak {nazwa} w postgresql.conf"
    return m.group(1)


def test_d03_brama_nie_trzyma_klienta_po_awarii_osrodka():
    connect = re.search(r"^\s*timeout connect (\d+)s$", HAPROXY, re.M)
    retries = re.search(r"^\s*retries (\d+)$", HAPROXY, re.M)
    assert connect and retries, "timeout connect i retries muszą być jawne"
    proby = int(retries.group(1)) + 1
    assert int(connect.group(1)) * proby <= LIMIT_503_S
    assert re.search(r"^\s*option redispatch\b", HAPROXY, re.M)


def test_d04_panele_state_timeline_nie_gubia_kolorow_mapowan():
    # W trybie „thresholds” Grafana scala wartości według progów i pomija kolory mapowań wartości.
    for panel in D1["panels"]:
        if panel["type"] != "state-timeline":
            continue
        domyslne = panel["fieldConfig"]["defaults"]
        kolory = [o.get("color") for m in domyslne.get("mappings", []) for o in m.get("options", {}).values()
                  if isinstance(o, dict)]
        progi = domyslne.get("thresholds", {}).get("steps", [])
        if len({k for k in kolory if k}) > 1 and len(progi) < 2:
            assert domyslne["color"]["mode"] != "thresholds", panel["title"]


def test_prog_ryzyka_ai_na_d1_zgodny_z_karta_modelu():
    kafelek = next(p for p in D1["panels"] if p["title"] == "Ryzyko AI (10 min)")
    progi = {s["color"]: s["value"] for s in kafelek["fieldConfig"]["defaults"]["thresholds"]["steps"]}
    assert progi["red"] == KARTA["theta"]


def test_d05_slad_zmian_danych_i_polaczen_w_logu_bazy():
    assert ustawienie("log_connections") == "on"
    assert ustawienie("log_disconnections") == "on"
    assert ustawienie("log_statement") == "mod"


def test_d05_sekrety_nie_trafiaja_do_logu_zmian():
    # Skrypty inicjalizacji, które zapisują hasła ról i skróty kluczy, wyłączają log treści poleceń.
    for nazwa in ("10-roles.sh", "22-api-keys.sh"):
        tresc = (ROOT / "db" / "init" / nazwa).read_text(encoding="utf-8")
        assert tresc.index("SET log_statement = 'none';") < min(
            i for i in (tresc.find("CREATE ROLE app_rw LOGIN"), tresc.find("INSERT INTO api_keys")) if i > 0), nazwa


@pytest.mark.skipif(shutil.which("make") is None, reason="brak make")
@pytest.mark.parametrize("env_stosu, oczekiwane", [
    (None, "core,monitoring"),
    ("COMPOSE_PROFILES=core,monitoring,ai,test\n", "core,monitoring,ai,test"),
])
def test_d06_domyslne_profile_make(tmp_path, env_stosu, oczekiwane):
    # Kopia Makefile w pustym katalogu, bo .env z make demo w repozytorium zmieniałby wynik.
    shutil.copy(ROOT / "Makefile", tmp_path)
    if env_stosu:
        (tmp_path / ".env").write_text(env_stosu, encoding="utf-8")
    srodowisko = {k: v for k, v in os.environ.items() if k not in ("COMPOSE_PROFILES", "MAKEFLAGS", "MAKELEVEL")}
    wynik = subprocess.run(["make", "-s", "-f", "Makefile", "-f", "-", "pokaz"], cwd=tmp_path, env=srodowisko,
                           input="pokaz:\n\t@echo $$COMPOSE_PROFILES\n", capture_output=True, text=True, check=True)
    assert wynik.stdout.strip() == oczekiwane


def test_d10_kampania_ai_usuwa_wszystkie_wolumeny_nakladki_s1():
    kampania = (ROOT / "ai" / "lab" / "campaign.sh").read_text(encoding="utf-8")
    usuwane = set(re.search(r'^SITE_VOLUMES="([^"]+)"', kampania, re.M)[1].split())
    nakladka = (ROOT / "chaos" / "compose.s1.yml").read_text(encoding="utf-8")
    wolumeny = set(re.findall(r"^  ([\w-]+):", nakladka.split("\nvolumes:\n", 1)[1], re.M))
    assert {"edge-wal", "edge-wal-kopia"} <= wolumeny <= usuwane


def test_d12_model_nie_uzywa_liczby_polaczen_z_baza():
    sygnaly = (ROOT / "ai" / "feniks_ai" / "signals.py").read_text(encoding="utf-8")
    assert "pg_stat_activity_count" not in sygnaly
    assert not [m for m, zapytanie in KARTA["sygnaly"].items() if m == "pg_conn" or "pg_stat_activity" in zapytanie]


def podmiana(tmp_path: Path, stan: str) -> tuple[subprocess.CompletedProcess, Path, Path]:
    """Uruchamia skrypt podmiany z restore.py na atrapie katalogów: 16 segmentów WAL, potrzebny jest pierwszy."""
    rel = "18/docker"
    baza, stara, wal = tmp_path / "from" / rel, tmp_path / "to" / rel, tmp_path / "pgwal"
    for d in (baza / "pg_wal" / "archive_status", stara, wal):
        d.mkdir(parents=True)
    for n in range(0x14, 0x24):
        (baza / "pg_wal" / f"0000000200000000000000{n:02X}").write_text(f"segment {n}")
    (baza / "pg_wal" / "00000002.history").write_text("1\t0/14029F30\n")
    (baza / "postgresql.auto.conf").write_text("restore_command = 'x'\nrecovery_target_xid = '1645'\n")
    (stara / "stare-dane").write_text("sprzed incydentu")
    (wal / "000000010000000000000015").write_text("stary WAL")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    atrapy = {"pg_controldata": f"echo 'Database cluster state:               {stan}'\n"
                                "echo \"Latest checkpoint's REDO WAL file:    000000020000000000000014\"\n",
              "chown": "exit 0\n"}
    for nazwa, tresc in atrapy.items():
        (bin_ / nazwa).write_text("#!/bin/sh\n" + tresc)
        (bin_ / nazwa).chmod(0o755)
    skrypt = polecenia_podmiany(rel, True, str(tmp_path / "from"), str(tmp_path / "to"), str(wal))
    wynik = subprocess.run(["sh", "-c", skrypt], env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"},
                           capture_output=True, text=True, check=False)
    return wynik, stara, wal


def test_d13_podmiana_kopiuje_tylko_potrzebny_wal(tmp_path):
    wynik, nowa, wal = podmiana(tmp_path, "shut down")
    assert wynik.returncode == 0, wynik.stderr
    assert sorted(p.name for p in wal.iterdir()) == ["00000002.history", "000000020000000000000014"]
    assert (nowa / "pg_wal").is_symlink() and (nowa / "pg_wal").resolve() == wal.resolve()
    assert (nowa / "postgresql.auto.conf").read_text() == "restore_command = 'x'\n"
    assert not (nowa / "stare-dane").exists()


def test_d13_podmiana_nic_nie_usuwa_gdy_kopia_nie_jest_gotowa(tmp_path):
    wynik, stara, wal = podmiana(tmp_path, "in production")
    assert wynik.returncode == 3
    assert (stara / "stare-dane").exists() and (wal / "000000010000000000000015").exists()


@pytest.mark.skipif(not all(map(shutil.which, ("git", "make", "openssl", "curl", "jq"))), reason="brak narzędzi")
def test_d15_int02_nie_rusza_danych_zatrzymanego_srodowiska(tmp_path):
    dziennik, bin_ = tmp_path / "wywolania", tmp_path / "bin"
    bin_.mkdir()
    # atrapa docker: kontenerów nie ma (make down), ale wolumeny z danymi zostały
    (bin_ / "docker").write_text(f"""#!/bin/sh
echo "$*" >> "{dziennik}"
case "$*" in "volume ls"*) echo feniks_edge-pgdata ;; esac
""")
    (bin_ / "docker").chmod(0o755)
    r = subprocess.run(["bash", str(ROOT / "tests/infra/int-02.sh"), "--dowody", str(tmp_path / "dowody")],
                       env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"}, capture_output=True, text=True,
                       timeout=60, check=False)
    assert r.returncode == 2 and "wolumeny z danymi" in r.stderr
    assert "down" not in dziennik.read_text() and not (tmp_path / "dowody").exists()


def test_d16_kafle_d1_pokazuja_stan_biezacy():
    # Zapytanie zakresowe z lastNotNull trzyma ostatnią wartość, choć metryki już nie ma.
    for panel in D1["panels"]:
        if panel["type"] == "stat" and panel["options"].get("graphMode") == "none":
            assert all(t.get("instant") and not t.get("range") for t in panel["targets"]), panel["title"]


def test_d17_skrot_klucza_api_nie_miesci_sie_w_logu():
    assert 0 <= int(ustawienie("log_parameter_max_length")) < 64      # skrót SHA-256 zapisany szesnastkowo ma 64 znaki


def test_d18_przekroczony_czas_to_nieudany_krok_a_nie_wyjatek(tmp_path, monkeypatch):
    with pytest.raises(opslib.OpsError, match="przekroczony czas 0.2 s"):
        opslib.run(["sleep", "5"], timeout=0.2, cwd=tmp_path)
    # RB-05: weryfikacja repozytorium wisi → raport „blad” i metryka 0, żeby D1 nie pokazywał starego wyniku
    zapisane = []

    class Atrapa:
        def __init__(self, *_): pass
        def logs(self): return ""
        def stop(self): pass

    def wisi(*_, **__):
        raise opslib.OpsError("docker compose … → przekroczony czas 900 s")
    monkeypatch.setattr(verify_backup, "Verifier", Atrapa)
    monkeypatch.setattr(verify_backup, "archive_current_segment", lambda _: None)
    monkeypatch.setattr(verify_backup, "compose", wisi)
    monkeypatch.setattr(verify_backup, "zapisz_metryki", zapisane.append)
    monkeypatch.setattr(sys, "argv", ["verify_backup.py", "--out", str(tmp_path / "rb05")])
    assert verify_backup.main() == 1 and zapisane == [False]
    assert "przekroczony czas" in json.loads((tmp_path / "rb05" / "report.json").read_text())["przyczyna"]


@pytest.mark.skipif(not all(map(shutil.which, ("git", "make", "openssl", "curl", "jq"))), reason="brak narzędzi")
@pytest.mark.parametrize("pada", [False, True])
def test_d19_int02_zauwaza_usluge_ktora_padla_w_trakcie_testu(tmp_path, pada):
    repo, bin_, dowody, padla = (tmp_path / n for n in ("repo", "bin", "dowody", "padla"))
    skrypty = {
        # INT-01 przechodzi, ale w jego trakcie zatrzymuje się Grafana
        repo / "tests/infra/check-e2e.sh": f"""{f"touch '{padla}'" if pada else ":"}
echo 'WYNIK INT-01: 9 PASS, 0 FAIL'""",
        bin_ / "make": "exit 0",
        bin_ / "docker": f"""case "$*" in
  *NCPU*) echo 4 ;;
  *MemTotal*) echo 8000000000 ;;
  *"config --images"*) echo obraz ;;
  "image inspect"*) exit 1 ;;
  *"config --services"*) printf 'db-primary\\ngrafana\\n' ;;
  *"ps --services"*) echo db-primary; [ -e '{padla}' ] || echo grafana ;;
  *"ps -aq grafana") echo 123 ;;
  inspect*) echo "grafana: exited, kod wyjścia 137, zabity z braku pamięci: true" ;;
  *version*) echo 29 ;;
esac""",
    }
    for plik, tresc in skrypty.items():
        plik.parent.mkdir(parents=True, exist_ok=True)
        plik.write_text(f"#!/bin/sh\n{tresc}\n", encoding="utf-8")
        plik.chmod(0o755)
    git = ["git", "-C", str(repo), "-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    for polecenie in (["init", "-q"], ["add", "."], ["commit", "-q", "--no-gpg-sign", "-m", "repo"]):
        subprocess.run([*git, *polecenie], check=True)
    r = subprocess.run(["bash", str(ROOT / "tests/infra/int-02.sh"), "--zrodlo", str(repo), "--dowody", str(dowody)],
                       env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}"}, capture_output=True, text=True,
                       timeout=60, check=False)
    raport = json.loads((dowody / "report.json").read_text(encoding="utf-8"))
    assert r.returncode == int(pada), r.stdout + r.stderr
    assert raport["etap_z_bledem"] == ("uslugi-koniec" if pada else None)
    assert ("grafana: exited, kod wyjścia 137" in r.stdout) == pada
