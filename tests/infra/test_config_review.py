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
