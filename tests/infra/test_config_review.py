"""US-33 — statyczna część przeglądu konfiguracji (działa w CI, bez uruchamiania środowiska).

`scripts/config_review.py` ma macierz „który kontener widzi który sekret” wpisaną na stałe, żeby przegląd nie
porównywał konfiguracji z samą sobą. Ten test pilnuje, żeby zmiana sekretów w Compose bez zmiany macierzy
(i dokumentu 05) nie przeszła niezauważona. Działające środowisko sprawdza `make audit`, a to, czy przegląd
wykrywa błędy — `tests/security/check-audit.sh`.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import config_review as cr  # noqa: E402


@pytest.fixture(scope="module")
def model() -> dict:
    if shutil.which("docker") is None:
        pytest.skip("brak Docker CLI")
    polecenie = ["docker", "compose", "-f", "docker-compose.yml", "--profile", "*", "config", "--format", "json"]
    r = subprocess.run(polecenie, cwd=ROOT, env={**os.environ, "FENIKS_SECRETS_DIR": "./secrets"},
                       capture_output=True, text=True, timeout=60, check=False)
    if r.returncode != 0 and "is not a docker command" in r.stderr:
        pytest.skip("brak Docker Compose v2")
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_macierz_sekretow_zgodna_z_compose(model):
    pliki = {n: Path(s["file"]).resolve().relative_to((ROOT / "secrets").resolve()).as_posix()
             for n, s in model["secrets"].items()}
    faktyczne = {n: {pliki[s["source"]] for s in svc.get("secrets") or []} for n, svc in model["services"].items()}
    assert faktyczne == cr.SEKRETY
    assert not {s for m in faktyczne.values() for s in m} & cr.TYLKO_HOST


def test_porty_i_sieci_zgodne_z_compose(model):
    porty = {(n, p["host_ip"], int(p["published"])) for n, s in model["services"].items() for p in s.get("ports") or []}
    assert porty == {(n, "127.0.0.1", port) for n, port in cr.PORTS.items()}
    assert {n for n, s in model["networks"].items() if not s.get("internal")} == cr.OTWARTE_SIECI


def test_alerty_must_maja_reguly():
    reguly = "".join(f.read_text(encoding="utf-8") for f in (ROOT / "monitoring").rglob("*.yml"))
    assert {a for a in cr.ALERTY if f"alert_id: {a}" not in reguly} == set()


def test_wyniki_przegladu():
    p = cr.Przeglad()
    p.sekcja("test")
    p.dodaj("a", "SR-01", True)
    p.dodaj("b", "SR-01", False, "opis", odstepstwo=True)
    p.dodaj("c", "SR-01", False)
    p.proba("d", "SR-01", lambda: 1 / 0)
    assert [r["wynik"] for r in p.wyniki] == ["zgodne", "odstępstwo", "NIEZGODNE", "NIEZGODNE"]
    assert "ZeroDivisionError" in p.wyniki[3]["szczegoly"]


def test_obszar_przerwany_wyjatkiem_jest_niezgodnoscia():
    p = cr.Przeglad()

    def obszar(p: cr.Przeglad) -> None:
        p.dodaj("a", "SR-01", True)
        raise KeyError("db-primary")
    p.obszar_kontroli(obszar)
    assert [r["wynik"] for r in p.wyniki] == ["zgodne", "NIEZGODNE"] and "KeyError" in p.wyniki[1]["szczegoly"]


def test_szukane_sa_skroty_kluczy_api_i_klucze_prywatne(tmp_path):
    skrot, pem = "ab" * 32, "MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgAbCdEfGhIjKlMnOp"
    pliki = {"haslo_bazy": "h" * 32, "api_key_hashes": f"# opis\nloadgen {skrot} orders:read,orders:write\n",
             "pki/gateway.key": f"-----BEGIN PRIVATE KEY-----\n{pem}\n-----END PRIVATE KEY-----\n",
             "pki/gateway.crt": "-----BEGIN CERTIFICATE-----\n" + "c" * 64, ".create-bucket.x/credentials": "k" * 40,
             "s3_identities.json": "{}"}
    for nazwa, tresc in pliki.items():
        (tmp_path / nazwa).parent.mkdir(exist_ok=True)
        (tmp_path / nazwa).write_text(tresc)
    assert cr.tajne_wartosci(tmp_path) == {"h" * 32: "haslo_bazy", skrot: "api_key_hashes", pem: "pki/gateway.key"}


@pytest.mark.parametrize("zrodlo, cel, oczekiwany", [
    ("{S}/pki/ca.crt", "/run/secrets/ca.crt", "pki/ca.crt"),
    ("{S}/breakglass_key", "/opt/notatka", "breakglass_key"),                       # poza /run/secrets też się liczy
    ("/host_mnt{S}/breakglass_key", "/opt/notatka", "breakglass_key"),              # Docker Desktop na macOS
    ("{S}", "/dane", "(cały katalog sekretów)"),
    ("/run/desktop/docker-desktop-bind-mounts/Ubuntu/5f2c", "/run/secrets/ca.crt", "pki/ca.crt"),   # WSL2
    ("/run/desktop/docker-desktop-bind-mounts/Ubuntu/77aa", "/run/secrets/inny", "(nieznany plik /run/secrets/inny)"),
    ("/srv/konfiguracja.yml", "/etc/konfiguracja.yml", None),
])
def test_plik_sekretu_po_sciezce_zrodlowej(zrodlo, cel, oczekiwany):
    montowanie = {"Type": "bind", "Source": zrodlo.replace("{S}", str(cr.SECRETS)), "Destination": cel}
    assert cr.plik_sekretu(montowanie, {"/run/secrets/ca.crt": "pki/ca.crt"}) == oczekiwany


def test_katalog_nadrzedny_tez_ujawnia_sekrety():
    assert cr.plik_sekretu({"Type": "bind", "Source": str(cr.SECRETS.parent), "Destination": "/repo"}, {}) \
        == "(cały katalog sekretów)"
    wolumen = {"Type": "volume", "Source": "/var/lib/docker/volumes/x/_data", "Destination": "/d"}
    assert cr.plik_sekretu(wolumen, {}) is None


def test_cele_sekretow_z_compose_daja_te_sama_macierz(model):
    for usluga, oczekiwane in cr.SEKRETY.items():
        assert set(cr.cele_sekretow(model, usluga).values()) == oczekiwane, usluga


@pytest.mark.skipif(shutil.which("bash") is None, reason="brak bash")
@pytest.mark.parametrize("regula, opcje, kod, zapisy", [
    ("GOVERNANCE 7 None", ["--sprawdz"], 0, 0),
    ("None None None", ["--sprawdz"], 1, 0),          # przegląd ma zgłosić brak retencji, a nie ją po cichu ustawić
    ("None None None", [], 0, 1),                     # make up nadal naprawia przerwane pierwsze uruchomienie
])
def test_przeglad_bucketu_niczego_nie_naprawia(tmp_path, regula, opcje, kod, zapisy):
    (tmp_path / "pki").mkdir()
    for f in ("breakglass_key", "breakglass_secret", "pki/ca.crt"):
        (tmp_path / f).write_text("x")
    dziennik, bin_ = tmp_path / "wywolania", tmp_path / "bin"
    bin_.mkdir()
    # atrapa docker: aws-cli odpowiada podaną regułą, a po put-object-lock-configuration już docelową
    (bin_ / "docker").write_text(f"""#!/bin/sh
echo "$*" >> "{dziennik}"
case "$*" in
  *get-object-lock-configuration*) if grep -q put-object-lock "{dziennik}"; then echo "Enabled GOVERNANCE 7 None"
      else echo "Enabled {regula}"; fi ;;
  *get-bucket-versioning*) echo Enabled ;;
esac
""")
    (bin_ / "docker").chmod(0o755)
    r = subprocess.run(["bash", str(ROOT / "storage" / "create-bucket.sh"), *opcje], capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "FENIKS_SECRETS_DIR": str(tmp_path)},
                       timeout=60, check=False)
    assert r.returncode == kod, r.stdout + r.stderr
    assert dziennik.read_text().count("put-object-lock-configuration") == zapisy
    if kod:
        assert "bez domyślnej retencji" in r.stderr
