"""SEC-06 (US-30, SR-08) — blokada sekretów: gitleaks jako hook pre-commit i w CI.

Test zakłada tymczasowe repozytorium Git z plikiem, w którym są fałszywe sekrety znanych formatów
(klucz dostępu AWS i klucz prywatny PEM). Wartości powstają w trakcie testu z losowych bajtów, a w kodzie
nie ma ciągu, który gitleaks uznałby za sekret — skan tego repozytorium w CI nie oznacza tego pliku.
Sprawdza, że:

- polecenie hooka `gitleaks` z .pre-commit-config.yaml odrzuca plik dodany do indeksu (kod 1), wskazuje
  regułę i plik, a samego sekretu nie wypisuje (`--redact`);
- skan historii jak w zadaniu CI wykrywa sekret po commicie;
- kontrola negatywna: plik bez sekretów przechodzi oba skany (kod 0);
- hook i CI używają tej samej wersji gitleaks.

gitleaks z PATH albo ze zmiennej GITLEAKS; bez niego testy skanów są pomijane, a w CI pominięcie jest
błędem (ci/sprawdz_pominiete.py). Uruchomienie z katalogu głównego repozytorium:

    python -m pytest tests/security -v
"""
from __future__ import annotations

import base64
import os
import re
import secrets
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PRE_COMMIT = ROOT / ".pre-commit-config.yaml"
CI = ROOT / ".github" / "workflows" / "ci.yml"

# Wpis hooka `gitleaks` z .pre-commit-hooks.yaml wydania 8.30.1 (`--verbose` niżej, dla wszystkich skanów)
HOOK = ["--pre-commit", "--redact", "--staged"]
# Skan w zadaniu „Sekrety (gitleaks)” w .github/workflows/ci.yml
CI_SCAN = ["--redact", "--log-opts=--full-history --diff-filter=tuxdb HEAD"]
RULES = {"aws-access-token", "private-key"}


def ci_version() -> str:
    m = re.search(r'^\s*GITLEAKS_VERSION:\s*"([^"]+)"', CI.read_text(), re.MULTILINE)
    assert m, "brak GITLEAKS_VERSION w .github/workflows/ci.yml"
    return m.group(1)


@pytest.fixture(scope="module")
def gitleaks() -> str:
    path = os.environ.get("GITLEAKS") or shutil.which("gitleaks")
    if not path:
        pytest.skip("brak gitleaks (PATH albo zmienna GITLEAKS)")
    return path


def git(repo: Path, *args: str) -> None:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True, timeout=30)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "SEC-06")
    git(r, "config", "user.email", "sec06@example.invalid")
    (r / "README.md").write_text("Repozytorium testu SEC-06\n")
    git(r, "add", "README.md")
    git(r, "commit", "-q", "-m", "start")
    return r


def scan(gitleaks: str, repo: Path, mode: list[str]) -> tuple[int, str]:
    res = subprocess.run(
        [gitleaks, "git", "--no-banner", "--verbose", *mode, "."],
        cwd=repo, capture_output=True, text=True, timeout=180, check=False,
    )
    return res.returncode, res.stdout + res.stderr


def fake_secrets() -> tuple[str, list[str]]:
    """Treść pliku z fałszywymi sekretami i lista wartości, których nie wolno wypisać."""
    aws = "AKIA" + base64.b32encode(secrets.token_bytes(10)).decode()  # 16 znaków A–Z, 2–7
    body = base64.b64encode(secrets.token_bytes(600)).decode()
    kind = "PRIVATE" + " KEY"
    pem = "\n".join([f"-----BEGIN {kind}-----", *(body[i:i + 64] for i in range(0, len(body), 64)),
                     f"-----END {kind}-----"])
    return f"AWS_ACCESS_KEY_ID={aws}\n{pem}\n", [aws, body[:64]]


def rules(output: str) -> set[str]:
    return set(re.findall(r"RuleID:\s*(\S+)", output))


def test_hook_i_ci_ta_sama_wersja_gitleaks():
    text = PRE_COMMIT.read_text()
    assert re.search(r"^\s*-\s*repo:\s*https://github\.com/gitleaks/gitleaks\s*$", text, re.MULTILINE)
    assert re.search(r"^\s*-\s*id:\s*gitleaks\s*$", text, re.MULTILINE)
    m = re.search(r"^\s*rev:\s*([0-9a-f]{40})\s*#\s*frozen:\s*v(\S+)\s*$", text, re.MULTILINE)
    assert m, "rev hooka gitleaks: pełny SHA commita z wersją w komentarzu (# frozen: vX.Y.Z)"
    assert m.group(2) == ci_version()


def test_gitleaks_w_wersji_z_ci(gitleaks):
    res = subprocess.run([gitleaks, "version"], capture_output=True, text=True, timeout=60, check=False)
    assert res.returncode == 0, res.stderr
    assert res.stdout.strip().removeprefix("v") == ci_version()


def test_hook_odrzuca_sekret_w_indeksie(gitleaks, repo):
    content, values = fake_secrets()
    (repo / "config.env").write_text(content)
    git(repo, "add", "config.env")
    code, out = scan(gitleaks, repo, HOOK)
    assert code == 1, out
    assert RULES <= rules(out), out
    assert "config.env" in out
    for v in values:
        assert v not in out, "sekret w wyniku mimo --redact"


def test_ci_wykrywa_sekret_w_historii(gitleaks, repo):
    content, values = fake_secrets()
    (repo / "config.env").write_text(content)
    git(repo, "add", "config.env")
    git(repo, "commit", "-q", "-m", "sekret")  # w tymczasowym repozytorium nie ma hooków
    (repo / "config.env").unlink()
    git(repo, "commit", "-q", "-am", "usunięcie pliku nie usuwa sekretu z historii")
    code, out = scan(gitleaks, repo, CI_SCAN)
    assert code == 1, out
    assert RULES <= rules(out), out
    for v in values:
        assert v not in out, "sekret w wyniku mimo --redact"


def test_kontrola_negatywna_plik_bez_sekretow(gitleaks, repo):
    (repo / "config.env").write_text("AWS_DEFAULT_REGION=us-east-1\nPGSSLMODE=verify-full\n")
    git(repo, "add", "config.env")
    code, out = scan(gitleaks, repo, HOOK)
    assert code == 0, out
    git(repo, "commit", "-q", "-m", "konfiguracja bez sekretów")
    code, out = scan(gitleaks, repo, CI_SCAN)
    assert code == 0, out
