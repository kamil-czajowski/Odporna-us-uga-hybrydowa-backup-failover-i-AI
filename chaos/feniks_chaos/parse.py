"""Czyste funkcje parsowania wyjścia narzędzi (bez Dockera — testowane jednostkowo)."""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

# log_line_prefix = '%m [%p] %q%u@%d %h ' (db/config/postgresql.conf): czas w UTC z milisekundami
PG_LOG_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}) UTC \[(\d+)\]")
# `docker logs -t`: znacznik RFC 3339 z nanosekundami na początku linii
DOCKER_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?Z ?(.*)$")


def pg_log_time(line: str) -> float | None:
    """Czas zdarzenia z linii logu PostgreSQL (prefiks %m) jako znacznik epoki, albo None."""
    m = PG_LOG_TS_RE.search(line)
    if not m:
        return None
    d = dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=dt.UTC)
    return d.timestamp()


def pg_log_pid(line: str) -> int | None:
    m = PG_LOG_TS_RE.search(line)
    return int(m.group(2)) if m else None


def split_docker_ts(line: str) -> tuple[float | None, str]:
    """Rozdziela znacznik `docker logs -t` i treść linii. Nanosekundy obcina do mikrosekund."""
    m = DOCKER_TS_RE.match(line)
    if not m:
        return None, line
    frac = (m.group(2) or "0")[:6].ljust(6, "0")
    d = dt.datetime.strptime(f"{m.group(1)}.{frac}", "%Y-%m-%dT%H:%M:%S.%f").replace(tzinfo=dt.UTC)
    return d.timestamp(), m.group(3)


def is_panic(line: str) -> bool:
    return "PANIC:" in line


def is_enospc(line: str) -> bool:
    return "No space left on device" in line


def parse_df(text: str) -> dict | None:
    """Ostatnia linia `df -P -B1 <ścieżka>` → rozmiar, zajęte i wolne miejsce [B], punkt montowania."""
    lines = [ln for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        return None
    parts = lines[-1].split()
    if len(parts) < 6 or not all(p.isdigit() for p in parts[1:4]):
        return None
    return {"system_plikow": parts[0], "rozmiar": int(parts[1]), "zajete": int(parts[2]),
            "wolne": int(parts[3]), "montowanie": " ".join(parts[5:])}


def parse_tagged(text: str) -> dict[str, list[str]]:
    """Linie `#<znacznik> <treść>` z wyjścia skryptu w kontenerze → {znacznik: [treść, …]}."""
    out: dict[str, list[str]] = {}
    for line in text.splitlines():
        if not line.startswith("#"):
            continue
        tag, _, rest = line[1:].partition(" ")
        out.setdefault(tag, []).append(rest.strip())
    return out


def parse_kv_lines(lines: list[str]) -> dict[str, int]:
    """Linie `klucz liczba` (np. memory.stat, memory.events) → słownik."""
    out: dict[str, int] = {}
    for line in lines:
        key, _, value = line.partition(" ")
        if value.strip().lstrip("-").isdigit():
            out[key] = int(value.strip())
    return out


def first_json(lines: list[str]) -> Any:
    """Pierwsza linia będąca poprawnym obiektem JSON (np. wynik `SELECT json_build_object(…)`)."""
    for line in lines:
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return None


def parse_s6_output(text: str) -> tuple[dict[str, str], list[dict]]:
    """Wyjście skryptu S6: znaczniki `#S6 klucz wartość` i wiersze JSON zmienionych rekordów."""
    markers: dict[str, str] = {}
    rows: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#S6 "):
            key, _, value = line[4:].partition(" ")
            markers[key] = value.strip()
        elif line.startswith("{"):
            rows.append(json.loads(line))
    return markers, rows


def parse_call_result(text: str) -> tuple[int, int] | None:
    """Wynik `CALL feniks_chaos.generuj_wal(…)` w trybie -At: `bajty|wiersze`."""
    for line in text.splitlines():
        a, sep, b = line.strip().partition("|")
        if sep and a.isdigit() and b.isdigit():
            return int(a), int(b)
    return None


def lsn_to_int(lsn: str | None) -> int | None:
    """LSN PostgreSQL `X/Y` (szesnastkowo) → liczba bajtów od początku WAL."""
    if not lsn or "/" not in lsn:
        return None
    hi, _, lo = lsn.partition("/")
    try:
        return (int(hi, 16) << 32) | int(lo, 16)
    except ValueError:
        return None


def pg_setting_seconds(value: str | None) -> float | None:
    """Ustawienie czasu z pg_settings (`setting || unit`, np. `60s`, `5min`, `0`) → sekundy."""
    if value is None:
        return None
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)(ms|s|min|h|d)?", value.strip())
    if not m:
        return None
    factor = {"ms": 0.001, "s": 1.0, "min": 60.0, "h": 3600.0, "d": 86400.0}.get(m.group(2) or "s", 1.0)
    return float(m.group(1)) * factor
