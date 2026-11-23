"""Wspólne funkcje skryptów PoC — wyłącznie biblioteka standardowa Pythona (3.9+).

Skrypty PoC sterują Dockerem przez CLI (`docker`, `docker compose`), generują sekrety i PKI
poza repozytorium (katalogi .secrets/ i .pki/ są w .gitignore) i zapisują dowody do evidence/poc/.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import platform
import re
import secrets
import statistics
import string
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Callable, Iterable, Optional

ROOT = Path(__file__).resolve().parents[2]
POC_DIR = ROOT / "poc"
EVIDENCE_DIR = ROOT / "evidence" / "poc"
IMAGE = "feniks/postgres-pgbackrest:poc"
IMAGE_DIR = POC_DIR / "images" / "postgres-pgbackrest"


# --------------------------------------------------------------------------- czas i log

def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(ts: Optional[float] = None) -> str:
    d = utc_now() if ts is None else dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    return d.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def stamp() -> str:
    return utc_now().strftime("%Y-%m-%dT%H-%M-%SZ")


def log(msg: str) -> None:
    print(f"[{iso()}] {msg}", flush=True)


# --------------------------------------------------------------------------- polecenia

class CommandError(RuntimeError):
    def __init__(self, cmd: list[str], res: subprocess.CompletedProcess):
        self.cmd, self.res = cmd, res
        super().__init__(
            f"polecenie zakończone kodem {res.returncode}: {' '.join(cmd)}\n"
            f"--- stdout ---\n{res.stdout}\n--- stderr ---\n{res.stderr}"
        )


def run(cmd: list[str], *, check: bool = True, input: Optional[str] = None,
        cwd: Optional[Path] = None, timeout: Optional[float] = None) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, input=input, text=True, capture_output=True, cwd=cwd, timeout=timeout)
    if check and res.returncode != 0:
        raise CommandError(cmd, res)
    return res


def wait_until(fn: Callable[[], bool], *, timeout: float, interval: float = 0.5, what: str = "warunek") -> float:
    """Czeka, aż fn() zwróci True; zwraca czas oczekiwania w sekundach."""
    t0 = time.monotonic()
    last_err = None
    while time.monotonic() - t0 < timeout:
        try:
            if fn():
                return time.monotonic() - t0
        except Exception as e:  # noqa: BLE001 — w pętli oczekiwania błąd = „jeszcze nie”
            last_err = e
        time.sleep(interval)
    raise TimeoutError(f"przekroczono {timeout} s oczekiwania na: {what}; ostatni błąd: {last_err}")


class Compose:
    """Cienka nakładka na `docker compose` dla jednego projektu PoC."""

    def __init__(self, project_dir: Path, project: str, profiles: Iterable[str] = ()):
        self.dir = project_dir
        self.project = project
        self.profiles = [a for p in profiles for a in ("--profile", p)]

    def __call__(self, *args: str, check: bool = True, timeout: Optional[float] = None) -> subprocess.CompletedProcess:
        cmd = ["docker", "compose", "-p", self.project, "-f", str(self.dir / "compose.yaml"), *self.profiles, *args]
        return run(cmd, check=check, cwd=self.dir, timeout=timeout)

    def cid(self, service: str) -> str:
        out = self("ps", "-a", "-q", service).stdout.strip()
        if not out:
            raise RuntimeError(f"brak kontenera usługi {service}")
        return out.splitlines()[0]

    def logs(self, service: str) -> str:
        res = self("logs", "--no-color", "-t", service, check=False)
        return res.stdout + res.stderr


def dexec(cid: str, *cmd: str, user: Optional[str] = None, check: bool = True,
          input: Optional[str] = None, timeout: Optional[float] = None) -> subprocess.CompletedProcess:
    """`docker exec` (szybsze niż `docker compose exec` — ważne przy pomiarach czasu)."""
    args = ["docker", "exec"] + (["-i"] if input is not None else []) + (["-u", user] if user else []) + [cid, *cmd]
    return run(args, check=check, input=input, timeout=timeout)


def http_json(method: str, url: str, body: Optional[dict] = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        raw = r.read().decode() or "{}"
    return json.loads(raw)


# --------------------------------------------------------------------------- obraz, sekrety, PKI

def ensure_image(rebuild: bool = False) -> str:
    """Buduje obraz PostgreSQL + pgBackRest, jeśli go nie ma. Zwraca wersję pgBackRest."""
    have = run(["docker", "image", "inspect", IMAGE], check=False).returncode == 0
    if rebuild or not have:
        log(f"budowanie obrazu {IMAGE} (PostgreSQL 18 + pgBackRest z PGDG)")
        run(["docker", "build", "-t", IMAGE, str(IMAGE_DIR)], timeout=900)
    return run(["docker", "run", "--rm", "--entrypoint", "pgbackrest", IMAGE, "version"]).stdout.strip()


def _write_secret(path: Path, value: str) -> None:
    path.write_text(value)
    os.chmod(path, 0o600)


def gen_secrets(directory: Path, names: Iterable[str], *, length: int = 32) -> dict[str, str]:
    """Generuje losowe sekrety (jeden plik na sekret, prawa 0600). Istniejących nie nadpisuje."""
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    values = {}
    for name in names:
        p = directory / name
        if not p.exists():
            _write_secret(p, secrets.token_urlsafe(length))
        values[name] = p.read_text().strip()
    return values


def gen_access_key() -> tuple[str, str]:
    alphabet = string.ascii_uppercase + string.digits
    return "FNX" + "".join(secrets.choice(alphabet) for _ in range(17)), secrets.token_urlsafe(30)


def gen_pki(directory: Path, specs: list[str]) -> None:
    """Generuje CA i certyfikaty w kontenerze (openssl z obrazu PoC). specs: 'nazwa=SAN1,SAN2'."""
    if (directory / "ca.crt").exists() and all((directory / f"{s.split('=')[0]}.crt").exists() for s in specs):
        return
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)
    user = ["--user", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []
    run(["docker", "run", "--rm", *user,
         "-v", f"{directory}:/pki", "-v", f"{POC_DIR / 'common' / 'pki.sh'}:/pki.sh:ro",
         "--entrypoint", "bash", IMAGE, "/pki.sh", "/pki", *specs])
    log(f"PKI gotowe w {directory.relative_to(ROOT)}")


# --------------------------------------------------------------------------- dowody

def environment_info() -> dict:
    def out(cmd: list[str]) -> str:
        r = run(cmd, check=False)
        return (r.stdout or r.stderr).strip()

    return {
        "data_utc": iso(),
        "host_os": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": sys.version.split()[0],
        "docker_server": out(["docker", "version", "--format", "{{.Server.Version}}"]),
        "docker_compose": out(["docker", "compose", "version", "--short"]),
        "docker_cpus_mem": out(["docker", "info", "--format", "{{.NCPU}} CPU, {{.MemTotal}} B RAM"]),
    }


def image_ids(images: Iterable[str]) -> dict[str, str]:
    res = {}
    for img in images:
        r = run(["docker", "image", "inspect", img, "--format", "{{.Id}}"], check=False)
        res[img] = r.stdout.strip() or "brak"
    return res


def redact(text: str, secret_values: Iterable[str]) -> str:
    for s in sorted({v for v in secret_values if v and len(v) >= 8}, key=len, reverse=True):
        text = text.replace(s, "<REDACTED>")
    return text


def write_evidence(directory: Path, files: dict[str, str], secret_values: Iterable[str]) -> None:
    """Zapisuje pliki dowodów z usunięciem sekretów i dopisuje SHA256SUMS."""
    secret_values = list(secret_values)
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        p = directory / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(redact(content, secret_values))
    sums = []
    for p in sorted(directory.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS":
            sums.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(directory).as_posix()}")
    (directory / "SHA256SUMS").write_text("\n".join(sums) + "\n")


def jdump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n"


def stats(values: list[float]) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return {}
    return {
        "n": len(values),
        "min": round(min(values), 3),
        "mediana": round(statistics.median(values), 3),
        "max": round(max(values), 3),
    }


PG_TS = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) UTC")


def pg_log_time(line: str) -> Optional[float]:
    """Czas z prefiksu linii logu PostgreSQL (log_line_prefix zaczyna się od %m, strefa UTC)."""
    m = PG_TS.search(line)
    if not m:
        return None
    return dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=dt.timezone.utc).timestamp()
