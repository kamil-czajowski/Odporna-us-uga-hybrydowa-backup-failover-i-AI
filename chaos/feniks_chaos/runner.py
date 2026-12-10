"""Wspólny szkielet przebiegu: katalog, log wstrzyknięć, komunikaty i sprzątanie.

Sprzątanie działa jak stos: każdy krok, który coś zmienia (wyłączone proxy, toksyna, generator),
od razu rejestruje funkcję wycofania. Przy przerwaniu (Ctrl+C, SIGTERM) albo błędzie funkcje
wykonują się w odwrotnej kolejności. Gdy scenariusz osiągnie zamierzony stan awarii (S1 — PANIC
bazy, S5 — zabite kontenery), rozbraja wycofanie tego stanu: awaria trwa do decyzji operatora
(bez polityki `restart:`, docs/03, rozdział 11), a log `koniec` podaje polecenia przywracania.
"""
from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .injlog import InjectionLog, make_run_id, utc_iso


@dataclass
class Cleanup:
    name: str
    fn: Callable[[], None]
    armed: bool = True

    def disarm(self) -> None:
        self.armed = False


class RunContext:
    """Jeden przebieg scenariusza: `chaos/runs/<przebieg>/wstrzykniecia.jsonl` (+ pliki obserwacji)."""

    def __init__(self, scenario: str, seed: int, runs_dir: Path, *, quiet: bool = False) -> None:
        self.scenario = scenario
        self.seed = seed
        self.t_start = time.time()
        base = make_run_id(scenario, self.t_start)
        run_id, n = base, 1
        while (Path(runs_dir) / run_id).exists():
            n += 1
            run_id = f"{base}-{n}"
        self.run_id = run_id
        self.dir = Path(runs_dir) / run_id
        self.dir.mkdir(parents=True)
        self.log = InjectionLog(self.dir / "wstrzykniecia.jsonl", run_id, scenario, seed)
        self.quiet = quiet
        self._cleanups: list[Cleanup] = []

    def say(self, msg: str) -> None:
        if not self.quiet:
            print(f"[{utc_iso()}] [{self.scenario}] {msg}", flush=True)

    def elapsed(self) -> float:
        return time.time() - self.t_start

    def on_cleanup(self, name: str, fn: Callable[[], None]) -> Cleanup:
        c = Cleanup(name, fn)
        self._cleanups.append(c)
        return c

    def run_cleanups(self) -> list[str]:
        """Wykonuje uzbrojone wycofania (od ostatniego). Zwraca listę błędów — sprzątanie nie
        przerywa się na pierwszym niepowodzeniu."""
        errors = []
        while self._cleanups:
            c = self._cleanups.pop()
            if not c.armed:
                continue
            try:
                c.fn()
            except Exception as e:  # noqa: BLE001 — wycofujemy wszystko, co się da
                errors.append(f"{c.name}: {e}")
                self.say(f"BŁĄD sprzątania {c.name}: {e}")
        return errors

    def sleep_until(self, t_rel: float, *, step: float = 1.0, check: Callable[[], bool] | None = None) -> bool:
        """Czeka do chwili `t_rel` [s od startu przebiegu]. Zwraca True, gdy `check()` przerwał
        czekanie wcześniej (np. wykryto awarię)."""
        while True:
            remaining = t_rel - self.elapsed()
            if remaining <= 0:
                return False
            if check and check():
                return True
            time.sleep(min(step, remaining))
