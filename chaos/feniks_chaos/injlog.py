"""Log wstrzyknięć — JSON Lines, jedno zdarzenie na linię (schemat `feniks-chaos/1`).

Log jest źródłem prawdy o tym, co i kiedy zrobił scenariusz: z niego zbiór danych AI (US-39)
bierze chwilę startu scenariusza, okna zdarzeń niegroźnych S7 i fizyczny moment awarii, a testy
DR — T_fail (DR-01) i T_target (DR-02). Opis pól: chaos/README.md, rozdział „Log wstrzyknięć”.

Zapis jest odporny na przerwanie: każda linia trafia na dysk od razu (flush + fsync), więc po
awarii lub Ctrl+C w pliku zostają wszystkie zdarzenia do chwili przerwania. Zdarzenie niezgodne
ze schematem (np. NaN, czas bez milisekund, nieznany typ) nie zostanie zapisane — `event()`
zgłasza wtedy wyjątek.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import re
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

SCHEMA = "feniks-chaos/1"
SCENARIOS = ("S1", "S5", "S6", "S7")
EVENT_TYPES = (
    "start",          # początek przebiegu: plan (z ziarna), opcje, operator
    "wstrzykniecie",  # początek wstrzyknięcia awarii lub zdarzenia S7 (to, co widzi telemetria)
    "wycofanie",      # koniec wstrzyknięcia: toksyna usunięta, łącze przywrócone, pik zakończony
    "znacznik",       # chwila ważna dla testów i etykiet (np. T_target dla PITR, stan repliki)
    "awaria",         # wykryta awaria (fizyczna: PANIC bazy, zabity kontener)
    "pominiete",      # krok pominięty — brak komponentu (z podaną przyczyną)
    "blad",           # błąd w trakcie scenariusza
    "koniec",         # koniec przebiegu: wynik, stan końcowy, polecenia przywracania
)
OUTCOMES = (
    "ok",           # krok wykonany zgodnie z planem
    "pominiete",    # krok pominięty
    "blad",         # błąd
    "awaria",       # osiągnięto lub wykryto stan awarii
    "brak_awarii",  # S1: limit czasu minął bez awarii (wynik nieoczekiwany)
    "uszkodzenie",  # S6: dane uszkodzone zgodnie z planem
    "przerwane",    # przerwane przez operatora (Ctrl+C, SIGTERM) — wykonano sprzątanie
    "odmowa",       # środowisko nie spełnia warunków — nic nie zostało zmienione
)
FIELDS = ("schemat", "czas", "t_s", "przebieg", "scenariusz", "nr", "zdarzenie", "krok", "ziarno",
          "cele", "parametry", "wynik", "opis")

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
RUN_ID_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}Z-(S1|S5|S6|S7)(-\d+)?$")
STEP_RE = re.compile(r"^[a-z0-9_]{1,48}$")
MAX_SEED = 2**63 - 1


def utc_iso(ts: float | None = None) -> str:
    """Czas UTC w ISO 8601 z milisekundami i sufiksem Z, np. `2026-12-08T21:30:00.123Z`.

    Milisekundy są obcinane, nie zaokrąglane — znacznik nigdy nie wypada po zdarzeniu.
    """
    d = dt.datetime.now(dt.UTC) if ts is None else dt.datetime.fromtimestamp(ts, dt.UTC)
    return d.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_iso(text: str) -> float:
    """Odwrotność `utc_iso` (przyjmuje też inne poprawne zapisy ISO 8601 ze strefą)."""
    d = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    if d.tzinfo is None:
        raise ValueError(f"czas bez strefy: {text!r}")
    return d.timestamp()


def make_run_id(scenario: str, ts: float | None = None) -> str:
    """Identyfikator przebiegu: `<czas UTC startu>-<scenariusz>`, np. `2026-12-08T21-30-00Z-S1`."""
    if scenario not in SCENARIOS:
        raise ValueError(f"nieznany scenariusz {scenario!r}")
    d = dt.datetime.now(dt.UTC) if ts is None else dt.datetime.fromtimestamp(ts, dt.UTC)
    return d.strftime("%Y-%m-%dT%H-%M-%SZ") + f"-{scenario}"


def clean(value: Any) -> Any:
    """Sprowadza wartość do typów JSON: NaN i ±inf → None, krotki i zbiory → listy, Path → str."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Mapping):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(clean(v) for v in value)
    if isinstance(value, Path):
        return str(value)
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


def _non_finite(value: Any) -> bool:
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, dict):
        return any(_non_finite(v) for v in value.values())
    if isinstance(value, list):
        return any(_non_finite(v) for v in value)
    return False


def validate_event(ev: Any) -> list[str]:
    """Zwraca listę niezgodności zdarzenia ze schematem `feniks-chaos/1` (pusta = poprawne)."""
    if not isinstance(ev, dict):
        return ["zdarzenie nie jest obiektem JSON"]
    errors = [f"brak pola {k}" for k in FIELDS if k not in ev]
    errors += [f"nieznane pole {k}" for k in ev if k not in FIELDS]
    if errors:
        return errors
    if ev["schemat"] != SCHEMA:
        errors.append(f"schemat {ev['schemat']!r} zamiast {SCHEMA!r}")
    if not isinstance(ev["czas"], str) or not TS_RE.match(ev["czas"]):
        errors.append(f"czas {ev['czas']!r} nie jest UTC ISO 8601 z milisekundami (…T…:…:….mmmZ)")
    if isinstance(ev["t_s"], bool) or not isinstance(ev["t_s"], (int, float)):
        errors.append("t_s nie jest liczbą")
    run_match = RUN_ID_RE.match(ev["przebieg"]) if isinstance(ev["przebieg"], str) else None
    if run_match is None:
        errors.append(f"przebieg {ev['przebieg']!r} niezgodny z <RRRR-MM-DDTgg-mm-ssZ>-<scenariusz>")
    if ev["scenariusz"] not in SCENARIOS:
        errors.append(f"nieznany scenariusz {ev['scenariusz']!r}")
    elif run_match is not None and run_match.group(1) != ev["scenariusz"]:
        errors.append("scenariusz niezgodny z identyfikatorem przebiegu")
    if isinstance(ev["nr"], bool) or not isinstance(ev["nr"], int) or ev["nr"] < 1:
        errors.append("nr nie jest liczbą całkowitą ≥ 1")
    if ev["zdarzenie"] not in EVENT_TYPES:
        errors.append(f"nieznany typ zdarzenia {ev['zdarzenie']!r}")
    if not isinstance(ev["krok"], str) or not STEP_RE.match(ev["krok"]):
        errors.append(f"krok {ev['krok']!r} — oczekiwany identyfikator [a-z0-9_]")
    if isinstance(ev["ziarno"], bool) or not isinstance(ev["ziarno"], int) or not 0 <= ev["ziarno"] <= MAX_SEED:
        errors.append("ziarno nie jest liczbą całkowitą z zakresu 0…2^63−1")
    if not isinstance(ev["cele"], list) or not all(isinstance(c, str) and c for c in ev["cele"]):
        errors.append("cele nie są listą niepustych napisów")
    if not isinstance(ev["parametry"], dict):
        errors.append("parametry nie są obiektem")
    elif _non_finite(ev["parametry"]):
        errors.append("parametry zawierają NaN lub nieskończoność")
    if ev["wynik"] not in OUTCOMES:
        errors.append(f"nieznany wynik {ev['wynik']!r}")
    if not isinstance(ev["opis"], str):
        errors.append("opis nie jest napisem")
    return errors


def validate_file(path: Path) -> tuple[list[dict], list[str]]:
    """Wczytuje i sprawdza cały log: każde zdarzenie, numerację 1…n, jeden przebieg, start i koniec."""
    events: list[dict] = []
    errors: list[str] = []
    for i, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            errors.append(f"linia {i}: pusta")
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError as e:
            errors.append(f"linia {i}: niepoprawny JSON ({e.msg})")
            continue
        errors += [f"linia {i}: {e}" for e in validate_event(ev)]
        events.append(ev)
    if not events:
        return events, errors + ["log jest pusty"]
    for i, ev in enumerate(events, start=1):
        if ev.get("nr") != i:
            errors.append(f"zdarzenie {i}: nr {ev.get('nr')} zamiast {i}")
            break
    for key in ("przebieg", "scenariusz", "ziarno"):
        if len({json.dumps(ev.get(key)) for ev in events}) > 1:
            errors.append(f"pole {key} różni się między zdarzeniami jednego logu")
    if events[0].get("zdarzenie") != "start":
        errors.append("pierwsze zdarzenie nie jest typu start")
    if events[-1].get("zdarzenie") != "koniec":
        errors.append("ostatnie zdarzenie nie jest typu koniec (przebieg niezakończony?)")
    return events, errors


class InjectionLog:
    """Zapis logu wstrzyknięć jednego przebiegu. Bezpieczny dla wątków."""

    def __init__(self, path: Path, run_id: str, scenario: str, seed: int, *,
                 clock: Callable[[], float] = time.time) -> None:
        if not RUN_ID_RE.match(run_id):
            raise ValueError(f"niepoprawny identyfikator przebiegu {run_id!r}")
        self.path = Path(path)
        self.run_id = run_id
        self.scenario = scenario
        self.seed = seed
        self._clock = clock
        self._t0: float | None = None
        self._nr = 0
        self._lock = threading.Lock()
        self.events: list[dict] = []

    def event(self, zdarzenie: str, krok: str, *, cele: Iterable[str] = (), parametry: Mapping | None = None,
              wynik: str = "ok", opis: str = "", ts: float | None = None) -> dict:
        """Dopisuje zdarzenie. `ts` — chwila opisywanego zdarzenia (domyślnie teraz), np. czas
        z linii PANIC w logu bazy albo chwila tuż przed `docker kill`."""
        with self._lock:
            now = self._clock() if ts is None else ts
            if self._t0 is None:
                self._t0 = now
            ev = clean({
                "schemat": SCHEMA,
                "czas": utc_iso(now),
                "t_s": round(now - self._t0, 3),
                "przebieg": self.run_id,
                "scenariusz": self.scenario,
                "nr": self._nr + 1,
                "zdarzenie": zdarzenie,
                "krok": krok,
                "ziarno": self.seed,
                "cele": list(cele),
                "parametry": dict(parametry or {}),
                "wynik": wynik,
                "opis": opis,
            })
            errors = validate_event(ev)
            if errors:
                raise ValueError("zdarzenie niezgodne ze schematem: " + "; ".join(errors))
            line = json.dumps(ev, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
                f.flush()
                os.fsync(f.fileno())
            self._nr += 1
            self.events.append(ev)
            return ev
