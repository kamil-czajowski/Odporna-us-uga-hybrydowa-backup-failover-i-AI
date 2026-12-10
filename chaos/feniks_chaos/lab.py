"""Dostęp do laboratorium FENIKS: Docker, psql w kontenerach baz i API Toxiproxy łącza vpn-link.

Zasady bezpieczeństwa (docs/05, rozdział 11; ADR-010):
- skrypt działa wyłącznie na kontenerach projektu Compose `feniks` z etykietą `feniks.lab=true`
  i właściwą etykietą usługi — każdy kontener jest sprawdzany przed pierwszym użyciem, a potem
  wywoływany po identyfikatorze, więc nie trafi w inny kontener o tej samej nazwie;
- łączem steruje wyłącznie API Toxiproxy na 127.0.0.1:8475 (z hosta), a lista proxy musi być
  zgodna z `wan/vpn-link.json`;
- gdy czegoś brakuje, scenariusz odmawia działania (`Refused`), zanim cokolwiek zmieni.
"""
from __future__ import annotations

import json
import os
import subprocess
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "feniks"
TOXIPROXY_API = "http://127.0.0.1:8475"
VPN_LINK_CONFIG = ROOT / "wan" / "vpn-link.json"
LINK_PROXIES = ("dr-s3", "edge-pg")   # F08 (WAL i kopie do S3), F07 (replikacja)
COMPOSE_FILES_LABEL = "com.docker.compose.project.config_files"


class Refused(RuntimeError):
    """Środowisko nie spełnia warunków scenariusza — nic nie zostało zmienione."""


class CommandError(RuntimeError):
    def __init__(self, cmd: Sequence[str], res: subprocess.CompletedProcess) -> None:
        self.cmd, self.res = list(cmd), res
        out = ((res.stdout or "") + (res.stderr or "")).strip()
        super().__init__(f"polecenie zakończone kodem {res.returncode}: {' '.join(cmd[:6])}…\n{out[-2000:]}")


def run(cmd: Sequence[str], *, input: str | None = None, timeout: float = 60.0,
        check: bool = True, env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess:
    res = subprocess.run(list(cmd), input=input, text=True, capture_output=True, timeout=timeout,
                         env=dict(env) if env is not None else None)
    if check and res.returncode != 0:
        raise CommandError(cmd, res)
    return res


def expected_proxies(path: Path = VPN_LINK_CONFIG) -> dict[str, tuple[str, str]]:
    """Proxy łącza vpn-link z konfiguracji w repozytorium: nazwa → (listen, upstream)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {p["name"]: (p["listen"], p["upstream"]) for p in data}


def check_labels(info: Mapping[str, Any], project: str, service: str) -> list[str]:
    """Niezgodności etykiet kontenera z laboratorium FENIKS (pusta lista = kontener nasz)."""
    labels = (info.get("Config") or {}).get("Labels") or {}
    problems = []
    if labels.get("com.docker.compose.project") != project:
        problems.append(f"projekt Compose {labels.get('com.docker.compose.project')!r} zamiast {project!r}")
    if labels.get("com.docker.compose.service") != service:
        problems.append(f"usługa {labels.get('com.docker.compose.service')!r} zamiast {service!r}")
    if labels.get("feniks.lab") != "true":
        problems.append("brak etykiety feniks.lab=true")
    return problems


def compose_command(info: Mapping[str, Any] | None, root: Path = ROOT) -> str:
    """Polecenie `docker compose` z plikami, z których Compose utworzył kontener (etykieta
    `com.docker.compose.project.config_files`), np. z nakładką S1. Ścieżki względem repozytorium
    — poza nim sama nazwa pliku, żeby log nie zawierał ścieżek z komputera operatora."""
    labels = ((info or {}).get("Config") or {}).get("Labels") or {}
    base = os.path.realpath(root)
    files = []
    for f in (labels.get(COMPOSE_FILES_LABEL) or "").split(","):
        if not f.strip():
            continue
        real = os.path.realpath(f.strip())
        files.append(os.path.relpath(real, base) if real.startswith(base + os.sep) else os.path.basename(real))
    if not files or files == ["docker-compose.yml"]:
        return "docker compose"
    return "docker compose " + " ".join(f"-f {f}" for f in files)


class Lab:
    """Środowisko `feniks` na lokalnym Dockerze."""

    def __init__(self, project: str = PROJECT, *, runner: Callable[..., subprocess.CompletedProcess] = run,
                 api: str = TOXIPROXY_API) -> None:
        if not api.startswith("http://127.0.0.1:"):
            raise Refused(f"API Toxiproxy musi być na 127.0.0.1 (ADR-010), podano {api}")
        self.project = project
        self.api_url = api
        self._run = runner
        self._ids: dict[str, str] = {}
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # bez proxy HTTP hosta

    # ------------------------------------------------------------------ kontenery

    def name(self, service: str) -> str:
        return f"{self.project}-{service}-1"

    def inspect(self, service: str) -> dict | None:
        """`docker inspect` kontenera usługi albo None, gdy kontenera nie ma."""
        res = self._run(["docker", "inspect", self.name(service)], check=False, timeout=30)
        if res.returncode != 0:
            return None
        data = json.loads(res.stdout or "[]")
        return data[0] if data else None

    def require(self, service: str, *, running: bool = True) -> str:
        """Sprawdza, że kontener usługi istnieje, należy do laboratorium (etykiety) i — domyślnie —
        działa. Zwraca identyfikator kontenera, którego używają kolejne wywołania."""
        info = self.inspect(service)
        if info is None:
            raise Refused(f"brak kontenera {self.name(service)} — czy środowisko `{self.project}` działa?")
        problems = check_labels(info, self.project, service)
        if problems:
            raise Refused(f"kontener {self.name(service)} nie należy do laboratorium FENIKS: {'; '.join(problems)}")
        if running and not info["State"]["Running"]:
            raise Refused(f"kontener {self.name(service)} nie działa (stan: {info['State']['Status']})")
        self._ids[service] = info["Id"]
        return info["Id"]

    def cid(self, service: str) -> str:
        return self._ids.get(service) or self.require(service, running=False)

    def state(self, service: str) -> dict | None:
        """Stan kontenera (Running, Status, ExitCode, OOMKilled, FinishedAt…) albo None."""
        res = self._run(["docker", "inspect", "-f", "{{json .State}}", self.cid(service)], check=False, timeout=30)
        return json.loads(res.stdout) if res.returncode == 0 and res.stdout.strip() else None

    def compose_cmd(self, service: str) -> str:
        """`docker compose` z tymi samymi plikami, z których uruchomiono usługę (do poleceń przywracania)."""
        return compose_command(self.inspect(service))

    def running(self, service: str) -> bool:
        info = self.inspect(service)
        return bool(info and info["State"]["Running"] and not check_labels(info, self.project, service))

    def exec(self, service: str, *cmd: str, user: str | None = None, env: Mapping[str, str] | None = None,
             input: str | None = None, timeout: float = 60.0, check: bool = True) -> subprocess.CompletedProcess:
        args = ["docker", "exec"]
        if input is not None:
            args.append("-i")
        if user:
            args += ["-u", user]
        for k, v in (env or {}).items():
            args += ["-e", f"{k}={v}"]
        return self._run([*args, self.cid(service), *cmd], input=input, timeout=timeout, check=check)

    def psql(self, sql: str, *, db: str = "postgres", service: str = "db-primary", timeout: float = 60.0,
             check: bool = True, variables: Mapping[str, Any] | None = None, app: str | None = None) -> str:
        """SQL jako superużytkownik `postgres` przez gniazdo lokalne (peer) — konto administracyjne
        bazy, dostępne tylko z hosta przez `docker exec`. SQL trafia na stdin, nie do argumentów."""
        args = ["psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-d", db]
        for k, v in (variables or {}).items():
            args += ["-v", f"{k}={v}"]
        env = {"PGAPPNAME": app} if app else None
        res = self.exec(service, *args, user="postgres", env=env, input=sql, timeout=timeout, check=check)
        return res.stdout

    def psql_json(self, sql: str, **kw: Any) -> Any:
        """Zapytanie zwracające jeden wiersz z jedną wartością JSON."""
        out = self.psql(sql, **kw).strip()
        return json.loads(out.splitlines()[-1]) if out else None

    def kill(self, services: Sequence[str], signal: str = "KILL") -> subprocess.CompletedProcess:
        ids = [self.cid(s) for s in services]
        return self._run(["docker", "kill", "--signal", signal, *ids], timeout=60)

    def logs(self, service: str, *, since: str | None = None, timestamps: bool = True) -> str:
        args = ["docker", "logs"] + (["-t"] if timestamps else []) + (["--since", since] if since else [])
        res = self._run([*args, self.cid(service)], check=False, timeout=60)
        return (res.stdout or "") + (res.stderr or "")

    # ------------------------------------------------------------------ Toxiproxy (vpn-link)

    def api(self, method: str, path: str, body: Any = None, *, timeout: float = 10.0) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.api_url + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with self._opener.open(req, timeout=timeout) as r:
                raw = r.read().decode()
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            raise RuntimeError(f"API Toxiproxy: {method} {path} → HTTP {e.code} {detail}") from e
        return json.loads(raw) if raw.strip() else None

    def proxies(self) -> dict[str, dict]:
        return self.api("GET", "/proxies")

    def check_vpn_link(self) -> dict[str, dict]:
        """Kontener vpn-link należy do laboratorium, API odpowiada na 127.0.0.1:8475, a proxy są
        dokładnie te z wan/vpn-link.json. Zwraca stan proxy."""
        self.require("vpn-link")
        try:
            current = self.proxies()
        except (OSError, RuntimeError) as e:
            raise Refused(f"API Toxiproxy {self.api_url} nie odpowiada: {e}") from e
        expected = expected_proxies()
        actual = {k: (v.get("listen"), v.get("upstream")) for k, v in current.items()}
        if actual != expected:
            raise Refused(f"proxy vpn-link niezgodne z wan/vpn-link.json: {actual} zamiast {expected}")
        return current

    def set_proxy_enabled(self, name: str, enabled: bool) -> dict:
        # PATCH — POST na /proxies/<nazwa> jest w Toxiproxy przestarzały
        return self.api("PATCH", f"/proxies/{name}", {"enabled": enabled})

    def toxics(self, proxy: str) -> list[dict]:
        return self.api("GET", f"/proxies/{proxy}/toxics") or []

    def add_toxic(self, proxy: str, toxic: Mapping[str, Any]) -> dict:
        return self.api("POST", f"/proxies/{proxy}/toxics", dict(toxic))

    def remove_toxic(self, proxy: str, name: str) -> bool:
        """Usuwa toksynę; zwraca False, gdy jej już nie było."""
        try:
            self.api("DELETE", f"/proxies/{proxy}/toxics/{name}")
            return True
        except RuntimeError as e:
            if "HTTP 404" in str(e):
                return False
            raise
