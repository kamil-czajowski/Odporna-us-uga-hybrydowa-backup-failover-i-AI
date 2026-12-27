"""Wspólne narzędzia procedur DR (RB-01, RB-02, RB-05) i testów DR-01/DR-02 — tylko biblioteka standardowa.

- polecenia `docker compose` z plikami i profilami ze zmiennych środowiskowych (COMPOSE_FILE,
  COMPOSE_PROFILES), więc działają także z nakładką S1;
- dziennik kroków (JSON Lines) z czasem UTC w milisekundach, operatorem i wynikiem — dokument 06, §6;
- zapytania do Prometheusa przez `docker compose exec prometheus wget` (Prometheus nie ma portu na hoście);
- żądania HTTPS przez bramę z weryfikacją lokalnym CA.

Sekrety (hasła, klucze) czytamy z katalogu FENIKS_SECRETS_DIR i podajemy kontenerom wyłącznie przez
stdin — nigdy w argumentach procesów ani zmiennych środowiskowych `docker exec`.
"""
from __future__ import annotations

import datetime as dt
import getpass
import hashlib
import json
import os
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRETS = Path(os.environ.get("FENIKS_SECRETS_DIR", ROOT / "secrets"))
if not SECRETS.is_absolute():
    SECRETS = ROOT / SECRETS
GATEWAY = "https://localhost:8443"
PGDATA = "/var/lib/postgresql/18/docker"


class OpsError(RuntimeError):
    """Krok procedury się nie powiódł."""


class Refused(OpsError):
    """Procedura odmawia działania — stan środowiska nie spełnia warunków (nic nie zmieniono)."""


def utc_now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def iso(t: dt.datetime | None = None) -> str:
    return (t or utc_now()).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_iso(s: str) -> dt.datetime:
    # Python 3.11+ czyta też „+00” z PostgreSQL i „Z”
    t = dt.datetime.fromisoformat(s.strip().replace(" ", "T"))
    return t if t.tzinfo else t.replace(tzinfo=dt.UTC)


def operator() -> str:
    try:
        return os.environ.get("FENIKS_OPERATOR") or getpass.getuser()
    except Exception:  # noqa: BLE001
        return "nieznany"


def secret(name: str) -> str:
    path = SECRETS / name
    if not path.is_file():
        raise Refused(f"brak sekretu {path} — make init")
    return path.read_text().strip()


def run(cmd: list[str], *, input: str | None = None, timeout: float = 120, check: bool = True,
        cwd: Path = ROOT) -> subprocess.CompletedProcess:
    try:
        r = subprocess.run(cmd, input=input, capture_output=True, text=True, timeout=timeout, cwd=cwd, check=False)
    except subprocess.TimeoutExpired as e:   # jak każdy nieudany krok: raport, dziennik i metryka mają powstać
        raise OpsError(f"{' '.join(cmd[:6])}… → przekroczony czas {timeout:g} s") from e
    if check and r.returncode != 0:
        raise OpsError(f"{' '.join(cmd[:6])}… → kod {r.returncode}: {(r.stderr or r.stdout).strip()[-400:]}")
    return r


def compose(*args: str, **kw) -> subprocess.CompletedProcess:
    return run(["docker", "compose", *args], **kw)


def container(service: str) -> str | None:
    """Identyfikator kontenera usługi (także zatrzymanego) albo None."""
    r = compose("ps", "-a", "-q", service, check=False)
    ids = r.stdout.split()
    return ids[0] if ids else None


def running(service: str) -> bool:
    cid = container(service)
    if not cid:
        return False
    r = run(["docker", "inspect", "-f", "{{.State.Running}}", cid], check=False)
    return r.stdout.strip() == "true"


def network_ip(service: str, network: str) -> str:
    cid = container(service)
    if not cid:
        raise OpsError(f"brak kontenera {service}")
    project = os.environ.get("COMPOSE_PROJECT_NAME", "feniks")
    fmt = "{{(index .NetworkSettings.Networks \"" + f"{project}_{network}" + "\").IPAddress}}"
    ip = run(["docker", "inspect", "-f", fmt, cid]).stdout.strip()
    if not ip:
        raise OpsError(f"{service} nie ma adresu w sieci {network}")
    return ip


def psql(service: str, sql: str, db: str = "postgres", *, timeout: float = 60, check: bool = True) -> str:
    """Zapytanie przez gniazdo lokalne jako postgres (peer) — tylko odczyt stanu i kroki administracyjne."""
    r = compose("exec", "-T", "-u", "postgres", service, "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
                "-d", db, "-c", sql, timeout=timeout, check=check)
    return r.stdout.strip()


def gateway_state() -> dict[str, str]:
    """{serwer: stan} z runtime API bramy, np. {"edge": "MAINT", "dr": "UP"}."""
    r = run([str(ROOT / "scripts" / "gateway.sh"), "state"], check=False, timeout=20)
    out = {}
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ("edge", "dr"):
            out[parts[0]] = parts[1]
    return out


def gateway_set(state: str, server: str) -> None:
    run([str(ROOT / "scripts" / "gateway.sh"), state, server], timeout=20)


def https(method: str, path: str, *, key: str | None = None, body: dict | None = None,
          timeout: float = 5) -> tuple[int, dict | str]:
    ctx = ssl.create_default_context(cafile=str(SECRETS / "pki" / "ca.crt"))
    headers = {"Content-Type": "application/json"}
    if key:
        headers["X-API-Key"] = key
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(GATEWAY + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:300]
    except Exception as e:  # noqa: BLE001
        return 0, f"{type(e).__name__}: {e}"


def prom_query(query: str, *, range_s: tuple[float, float, float] | None = None) -> list[dict]:
    """Zapytanie PromQL; range_s = (start, end, krok) w sekundach epoki dla query_range."""
    if range_s:
        start, end, step = range_s
        url = ("http://localhost:9090/api/v1/query_range?" +
               urllib.parse.urlencode({"query": query, "start": start, "end": end, "step": step}))
    else:
        url = "http://localhost:9090/api/v1/query?" + urllib.parse.urlencode({"query": query})
    r = compose("exec", "-T", "prometheus", "wget", "-qO-", url, check=False, timeout=30)
    try:
        return json.loads(r.stdout)["data"]["result"]
    except Exception:  # noqa: BLE001
        return []


def prom_alerts() -> list[dict]:
    r = compose("exec", "-T", "prometheus", "wget", "-qO-", "http://localhost:9090/api/v1/alerts",
                check=False, timeout=30)
    try:
        return json.loads(r.stdout)["data"]["alerts"]
    except Exception:  # noqa: BLE001
        return []


def wait_for(cond, *, timeout: float, interval: float = 0.5, what: str = "warunek"):
    end = time.monotonic() + timeout
    while True:
        v = cond()
        if v:
            return v
        if time.monotonic() > end:
            raise OpsError(f"przekroczony czas oczekiwania ({timeout:.0f} s): {what}")
        time.sleep(interval)


class Timeline:
    """Dziennik kroków procedury (JSONL): kto, kiedy, co, wynik — dokument 06, §6 i dokument 09, §8."""

    def __init__(self, path: Path, procedure: str, echo: bool = True) -> None:
        self.path = path
        self.procedure = procedure
        self.echo = echo
        self.op = operator()
        path.parent.mkdir(parents=True, exist_ok=True)

    def event(self, step: str, result: str = "ok", **fields) -> dict:
        rec = {"czas": iso(), "procedura": self.procedure, "krok": step, "wynik": result,
               "operator": self.op, **fields}
        with self.path.open("a") as f:
            f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        if self.echo:
            extra = fields.get("opis") or ""
            print(f"[{rec['czas']}] [{self.procedure}] {step}: {result}{' — ' + extra if extra else ''}", flush=True)
        return rec


def write_sha256sums(directory: Path) -> None:
    lines = []
    for p in sorted(directory.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS":
            lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(directory)}")
    (directory / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def evidence_dir(test: str, stamp: str | None = None) -> Path:
    d = ROOT / "evidence" / test / (stamp or utc_now().strftime("%Y-%m-%dT%H-%M-%SZ"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def archive_current_segment(tl: Timeline) -> None:
    """`pg_switch_wal()` na bazie głównej i oczekiwanie, aż zamknięty segment trafi do archiwum S3."""
    if not running("db-primary"):
        tl.event("archiwizacja_segmentu", "pominiete", opis="db-primary nie działa")
        return
    seg = psql("db-primary", "select pg_walfile_name(pg_current_wal_lsn())")
    psql("db-primary", "select pg_switch_wal()")
    wait_for(lambda: (psql("db-primary", "select coalesce(last_archived_wal, '') from pg_stat_archiver") or "") >= seg,
             timeout=120, interval=1, what=f"segment {seg} w archiwum")
    tl.event("archiwizacja_segmentu", opis=f"segment {seg} zarchiwizowany")


# ------------------------------------------------------------------ backup-verifier (RB-05, RB-02)

class Verifier:
    """Jednorazowa instancja PostgreSQL z kopii w repozytorium (usługa backup-verifier, profil backup-ops).

    `start()` odtwarza kopię do wolumenu verifier-pgdata (klucz pgbr-reader) i uruchamia serwer;
    `checks()` waliduje dane; `stop()` zatrzymuje serwer czysto (katalog nadaje się do podmiany w RB-02).
    """

    def __init__(self, name: str) -> None:
        self.name = name

    def start(self, restore_args: list[str], timeout: float = 600) -> None:
        run(["docker", "rm", "-f", self.name], check=False)
        compose("--profile", "backup-ops", "run", "-d", "--no-deps", "--name", self.name,
                "backup-verifier", "verifier.sh", "restore", *restore_args, timeout=60)

        def ready():
            st = run(["docker", "inspect", "-f", "{{.State.Running}}", self.name], check=False).stdout.strip()
            if st != "true":
                logs = run(["docker", "logs", "--tail", "30", self.name], check=False)
                raise OpsError(f"backup-verifier zakończył pracę: {(logs.stdout + logs.stderr)[-800:]}")
            r = run(["docker", "exec", "-u", "postgres", self.name, "psql", "-XAtq", "-d", "postgres",
                     "-c", "select pg_is_in_recovery()"], check=False)
            return r.returncode == 0 and r.stdout.strip() == "f"

        wait_for(ready, timeout=timeout, interval=1, what="odtworzona instancja gotowa (po promocji)")

    def psql(self, sql: str, db: str = "orders", *, timeout: float = 300) -> str:
        r = run(["docker", "exec", "-u", "postgres", self.name, "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
                 "-d", db, "-c", sql], timeout=timeout)
        return r.stdout.strip()

    def checks(self) -> dict:
        """Walidacja danych: złota suma (seed.py --verify), liczności, pg_amcheck (indeksy B-tree i sterty)."""
        out: dict = {}
        cmd = f"docker exec -i -u postgres {self.name} psql -X -U postgres -d orders -v ON_ERROR_STOP=1"
        r = run([os.environ.get("PYTHON", "python3"), str(ROOT / "scripts" / "seed.py"), "--verify", "--psql", cmd],
                check=False, timeout=900)
        out["zlota_suma"] = {"zgodna": r.returncode == 0,
                             "wyjscie": [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()][-3:]}
        counts = self.psql("select json_build_object('customers', (select count(*) from customers), "
                           "'products', (select count(*) from products), 'orders', (select count(*) from orders), "
                           "'order_items', (select count(*) from order_items), "
                           "'heartbeats', (select count(*) from heartbeats))")
        out["licznosci"] = json.loads(counts)
        self.psql("create extension if not exists amcheck")
        am = run(["docker", "exec", "-u", "postgres", self.name, "pg_amcheck", "-d", "orders", "--heapallindexed"],
                 check=False, timeout=900)
        self.psql("drop extension if exists amcheck")
        out["pg_amcheck"] = {"zgodny": am.returncode == 0, "wyjscie": (am.stdout + am.stderr).strip()[-500:]}
        out["wynik"] = "ok" if out["zlota_suma"]["zgodna"] and out["pg_amcheck"]["zgodny"] else "blad"
        return out

    def stop(self, remove: bool = True) -> None:
        run(["docker", "exec", "-u", "postgres", self.name, "pg_ctl", "-D", PGDATA, "stop", "-m", "fast", "-w"],
            check=False, timeout=120)
        run(["docker", "wait", self.name], check=False, timeout=120)
        if remove:
            run(["docker", "rm", "-f", self.name], check=False)

    def logs(self) -> str:
        r = run(["docker", "logs", self.name], check=False)
        return r.stdout + r.stderr
