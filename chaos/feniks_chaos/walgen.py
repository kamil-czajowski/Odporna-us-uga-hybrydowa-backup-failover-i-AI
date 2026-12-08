"""Generator zapisu (WAL) o zadanym tempie — obciążenie dla S1 i piki zapisu S7.

Zastępuje ruch biznesowy, dopóki nie ma aplikacji i `loadgen` (US-10, US-11): zamiast zamówień
przez bramę wstawia wiersze ok. 1 KiB do tabeli `feniks_chaos.obciazenie` w bazie `postgres`
bazy głównej (baza `orders` zostaje nietknięta — złota suma kontrolna US-13 i S6 jej nie widzą).

Tempo jest mierzone w bajtach WAL, nie w wierszach: procedura w bazie co chwilę porównuje WAL,
który sama wygenerowała (różnica `pg_current_wal_insert_lsn()` wokół każdej porcji, razem
z pełnymi obrazami stron i rekordem zatwierdzenia), z celem `tempo × czas`. Wątek na hoście
wywołuje procedurę krokami po kilka sekund i przed każdym krokiem pyta funkcję `rate_fn` o
bieżące tempo — tak S1 realizuje harmonogram natężenia ruchu, a S7 stałe tempo piku.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable

from .lab import Lab
from .parse import parse_call_result

APP_NAME = "feniks-chaos-generator"
MAX_RATE_BPS = 8 * 1024 * 1024      # górna granica tempa (bezpiecznik) — 8 MiB/s

SETUP_SQL = r"""
CREATE SCHEMA IF NOT EXISTS feniks_chaos;
COMMENT ON SCHEMA feniks_chaos IS 'FENIKS US-38: obciążenie zapisem dla scenariuszy chaos (tylko laboratorium)';
CREATE TABLE IF NOT EXISTS feniks_chaos.obciazenie (
    t    timestamptz NOT NULL DEFAULT clock_timestamp(),
    dane text        NOT NULL
);
-- Wstawia wiersze ok. 1 KiB tak, by WAL wygenerowany przez tę sesję rósł w tempie tempo_bps
-- przez czas_s sekund. Zwraca liczbę bajtów WAL i wierszy. Każda porcja to osobna transakcja.
CREATE OR REPLACE PROCEDURE feniks_chaos.generuj_wal(
    tempo_bps double precision, czas_s double precision,
    INOUT bajty bigint DEFAULT 0, INOUT wiersze bigint DEFAULT 0)
LANGUAGE plpgsql AS $$
DECLARE
    t0 timestamptz := clock_timestamp();
    el double precision;
    cel double precision;
    na_wiersz double precision := 1100;   -- początkowe oszacowanie WAL na wiersz [B]
    n integer;
    a pg_lsn;
    d double precision;
BEGIN
    bajty := 0;
    wiersze := 0;
    IF tempo_bps <= 0 THEN
        PERFORM pg_sleep(czas_s);
        RETURN;
    END IF;
    LOOP
        el := extract(epoch FROM clock_timestamp() - t0);
        EXIT WHEN el >= czas_s;
        cel := tempo_bps * el;
        IF bajty < cel THEN
            n := greatest(1, least(500, ceil((cel - bajty) / na_wiersz)::integer));
            a := pg_current_wal_insert_lsn();
            INSERT INTO feniks_chaos.obciazenie (dane)
                SELECT rpad(md5(random()::text), 1000, md5(random()::text)) FROM generate_series(1, n);
            COMMIT;
            d := pg_wal_lsn_diff(pg_current_wal_insert_lsn(), a);
            bajty := bajty + d::bigint;
            wiersze := wiersze + n;
            na_wiersz := 0.8 * na_wiersz + 0.2 * greatest(d / n, 200);
        ELSE
            PERFORM pg_sleep(least(0.2, (bajty - cel) / tempo_bps));
        END IF;
    END LOOP;
END
$$;
"""


def install(lab: Lab) -> None:
    """Tworzy schemat, tabelę i procedurę generatora (idempotentnie) w bazie `postgres`."""
    lab.psql(SETUP_SQL, timeout=60)


def terminate_sessions(lab: Lab) -> None:
    """Przerywa sesje generatora (np. przy Ctrl+C) — bez czekania na koniec bieżącego kroku."""
    lab.psql(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE application_name = '{APP_NAME}';",
             check=False, timeout=20)


class WalGenerator(threading.Thread):
    """Wątek wywołujący `feniks_chaos.generuj_wal` krokami po `krok_s` sekund."""

    def __init__(self, lab: Lab, rate_fn: Callable[[float], float], *, krok_s: float = 5.0,
                 name: str = "generator-wal", max_failures: int = 3) -> None:
        super().__init__(name=name, daemon=True)
        self.lab = lab
        self.rate_fn = rate_fn
        self.krok_s = krok_s
        self.max_failures = max_failures
        self.stop_event = threading.Event()
        self.bytes = 0
        self.rows = 0
        self.steps = 0
        self.current_rate = 0.0
        self.errors: list[str] = []
        self.error: str | None = None
        self.started_at: float | None = None
        self.stopped_at: float | None = None

    def run(self) -> None:
        self.started_at = time.time()
        failures = 0
        try:
            while not self.stop_event.is_set():
                rate = min(max(float(self.rate_fn(time.time())), 0.0), MAX_RATE_BPS)
                self.current_rate = rate
                try:
                    out = self.lab.psql(f"CALL feniks_chaos.generuj_wal({rate:.1f}, {self.krok_s:.1f});",
                                        app=APP_NAME, timeout=self.krok_s + 60)
                except Exception as e:  # noqa: BLE001 — chwilowy błąd ponawiamy, trwały kończy generator
                    if self.stop_event.is_set():
                        break
                    failures += 1
                    self.errors.append(str(e).strip().splitlines()[-1][:300] if str(e).strip() else repr(e))
                    if failures >= self.max_failures:
                        self.error = self.errors[-1]
                        break
                    self.stop_event.wait(1.0)
                    continue
                failures = 0
                result = parse_call_result(out)
                if result:
                    self.bytes += result[0]
                    self.rows += result[1]
                self.steps += 1
        finally:
            self.current_rate = 0.0
            self.stopped_at = time.time()

    def stop(self, *, terminate: bool = False, wait_s: float = 15.0) -> None:
        self.stop_event.set()
        if terminate:
            terminate_sessions(self.lab)
        if self.is_alive():
            self.join(wait_s)

    def summary(self) -> dict:
        span = (self.stopped_at or time.time()) - (self.started_at or time.time())
        return {"wal_bajty": self.bytes, "wiersze": self.rows, "kroki": self.steps,
                "czas_s": round(span, 3), "srednie_tempo_bps": round(self.bytes / span, 1) if span > 0 else 0.0,
                "blad": self.error, "bledy_chwilowe": len(self.errors) - (1 if self.error else 0)}
