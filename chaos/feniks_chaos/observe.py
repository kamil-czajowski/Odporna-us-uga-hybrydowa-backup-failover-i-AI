"""Obserwacje w trakcie scenariusza: próbki stanu baz i wolumenu WAL oraz śledzenie logu bazy.

Próbki trafiają do `obserwacje.jsonl` w katalogu przebiegu (jedna linia = jedna chwila). Nie są
częścią logu wstrzyknięć — to materiał dowodowy (np. rozmiar WAL i wolne miejsce w czasie S1),
dopóki Prometheus i eksportery nie mają konfiguracji (US-34, US-35). Nazwy pól odpowiadają
prekursorom z dok. 08, §5: rozmiar WAL, wolne miejsce na wolumenie WAL, stan slotu, opóźnienie
replikacji, błędy i wiek archiwizacji.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from .common import REPLICA_SQL
from .injlog import clean, utc_iso
from .lab import Lab
from .parse import first_json, is_enospc, is_panic, parse_df, parse_kv_lines, parse_tagged, pg_log_time, split_docker_ts

PRIMARY_SQL = """
SELECT json_build_object(
  'czas_db', to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"'),
  'lsn', pg_current_wal_lsn()::text,
  'wal_bajty', (SELECT coalesce(sum(size), 0) FROM pg_ls_waldir()),
  'wal_pliki', (SELECT count(*) FROM pg_ls_waldir()),
  'wal_przyszle_bajty', (SELECT coalesce(sum(size), 0) FROM pg_ls_waldir()
             WHERE name ~ '^[0-9A-F]{24}$' AND name > pg_walfile_name(pg_current_wal_insert_lsn())),
  'wal_do_odzysku_bajty', (SELECT coalesce(sum(size), 0) FROM pg_ls_waldir()
             WHERE name ~ '^[0-9A-F]{24}$' AND name < pg_walfile_name(least(
               (SELECT min(restart_lsn) FROM pg_replication_slots), (SELECT redo_lsn FROM pg_control_checkpoint())))),
  'slot', (SELECT json_build_object('aktywny', active, 'wal_status', wal_status,
             'zatrzymany_wal_bajty', pg_wal_lsn_diff(pg_current_wal_lsn(), restart_lsn),
             'bezpieczny_zapas_bajty', safe_wal_size)
           FROM pg_replication_slots WHERE slot_name = 'dr_slot'),
  'replikacja', (SELECT json_build_object('stan', state,
             'opoznienie_odtworzenia_s', extract(epoch FROM replay_lag),
             'opoznienie_bajty', pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn))
           FROM pg_stat_replication WHERE application_name = 'db-replica' LIMIT 1),
  'archiwizacja', (SELECT json_build_object('tryb', current_setting('archive_mode'),
             'zarchiwizowane', archived_count, 'bledy', failed_count,
             'ostatni_sukces', last_archived_time, 'ostatni_blad', last_failed_time)
           FROM pg_stat_archiver),
  'polaczenia_klientow', (SELECT count(*) FROM pg_stat_activity WHERE backend_type = 'client backend')
);
"""

# Skrypt w kontenerze db-primary (jedno `docker exec` na próbkę): wolumen WAL, pamięć cgroup
# kontenera (strony tmpfs wolumenu WAL S1 liczą się do limitu 512M) i stan bazy jako JSON.
PRIMARY_SCRIPT = """
df -P -B1 "$WAL" 2>/dev/null | tail -n 1 | sed 's/^/#df /'
cg=/sys/fs/cgroup
echo "#mem $(cat $cg/memory.current 2>/dev/null || echo -) $(cat $cg/memory.peak 2>/dev/null || echo -)"
grep -E '^(anon|file|shmem) ' $cg/memory.stat 2>/dev/null | sed 's/^/#memstat /'
grep -E '^(oom|oom_kill) ' $cg/memory.events 2>/dev/null | sed 's/^/#memev /'
psql -X -q -At -d postgres 2>&1 <<'SQL' | sed 's/^/#sql /'
""" + PRIMARY_SQL + """
SQL
"""


def wal_location(lab: Lab) -> dict:
    """Gdzie baza główna trzyma WAL: katalog danych, katalog pg_wal (po rozwinięciu dowiązania)
    i systemy plików obu (df). `osobny_wolumen` = pg_wal na innym punkcie montowania niż dane."""
    script = ('d=$(psql -X -At -d postgres -c "SHOW data_directory"); w=$(readlink -f "$d/pg_wal"); '
              'echo "#dane $d"; echo "#wal $w"; '
              'df -P -B1 "$d" | tail -n 1 | sed "s/^/#df_dane /"; df -P -B1 "$w" | tail -n 1 | sed "s/^/#df_wal /"')
    out = lab.exec("db-primary", "sh", "-c", script, user="postgres", timeout=30).stdout
    tags = parse_tagged(out)
    data_df = parse_df(tags.get("df_dane", [""])[-1])
    wal_df = parse_df(tags.get("df_wal", [""])[-1])
    if not (data_df and wal_df and tags.get("wal")):
        raise RuntimeError(f"nie udało się ustalić położenia WAL: {out[-500:]}")
    return {"katalog_danych": tags["dane"][-1], "katalog_wal": tags["wal"][-1], "dane": data_df, "wal": wal_df,
            "osobny_wolumen": wal_df["montowanie"] != data_df["montowanie"]}


class Sampler(threading.Thread):
    """Co `co_s` sekund dopisuje próbkę do pliku JSONL i udostępnia ostatnią w `last`."""

    def __init__(self, lab: Lab, path: Path, *, wal_dir: str, co_s: float = 5.0, t0: float | None = None,
                 replica: bool = True, extra: Callable[[], dict] | None = None) -> None:
        super().__init__(name="probkowanie", daemon=True)
        self.lab = lab
        self.path = Path(path)
        self.wal_dir = wal_dir
        self.co_s = co_s
        self.t0 = t0 if t0 is not None else time.time()
        self.replica = replica
        self.extra = extra
        self.stop_event = threading.Event()
        self.last: dict | None = None
        self.samples: list[dict] = []
        self._lock = threading.Lock()

    def sample_once(self) -> dict:
        t = time.time()
        rec: dict = {"czas": utc_iso(t), "t_s": round(t - self.t0, 3)}
        try:
            res = self.lab.exec("db-primary", "sh", "-s", user="postgres", env={"WAL": self.wal_dir},
                                input=PRIMARY_SCRIPT, timeout=30, check=False)
            tags = parse_tagged(res.stdout)
            rec["wal"] = parse_df(tags.get("df", [""])[-1])
            mem = tags.get("mem", ["- -"])[-1].split()
            pamiec = {"obecnie": int(mem[0]) if mem and mem[0].isdigit() else None,
                      "szczyt": int(mem[1]) if len(mem) > 1 and mem[1].isdigit() else None}
            pamiec.update(parse_kv_lines(tags.get("memstat", [])))
            pamiec.update(parse_kv_lines(tags.get("memev", [])))
            rec["pamiec_kontenera"] = pamiec
            rec["baza"] = first_json(tags.get("sql", []))
            if rec["baza"] is None:
                rec["baza_blad"] = (" ".join(tags.get("sql", [])) or res.stderr.strip() or "brak odpowiedzi")[:300]
        except Exception as e:  # noqa: BLE001 — próbka ma zapisać stan także wtedy, gdy kontener padł
            rec["baza"] = None
            rec["baza_blad"] = str(e).splitlines()[0][:300]
        if rec.get("baza") is None:
            state = self.lab.state("db-primary")
            if state:
                rec["kontener"] = {k: state.get(k) for k in ("Status", "Running", "ExitCode", "OOMKilled")}
        if self.replica:
            try:
                rec["replika"] = self.lab.psql_json(REPLICA_SQL, service="db-replica", timeout=20)
            except Exception as e:  # noqa: BLE001
                rec["replika"] = None
                rec["replika_blad"] = str(e).splitlines()[0][:200]
        if self.extra:
            rec.update(self.extra())
        rec = clean(rec)
        with self._lock:
            self.last = rec
            self.samples.append(rec)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
        return rec

    def run(self) -> None:
        while not self.stop_event.is_set():
            started = time.monotonic()
            self.sample_once()
            self.stop_event.wait(max(self.co_s - (time.monotonic() - started), 0.2))

    def stop(self) -> None:
        self.stop_event.set()
        if self.is_alive():
            self.join(40)


class LogFollower(threading.Thread):
    """Śledzi `docker logs -f -t` kontenera, zapisuje linie do pliku i wyłapuje PANIC / ENOSPC."""

    def __init__(self, lab: Lab, service: str, path: Path, *, since: str) -> None:
        super().__init__(name=f"log-{service}", daemon=True)
        self.cmd = ["docker", "logs", "-f", "-t", "--since", since, lab.cid(service)]
        self.path = Path(path)
        self.proc: subprocess.Popen | None = None
        self.panics: list[dict] = []
        self.enospc: list[dict] = []
        self.lines = 0
        self.ended = threading.Event()

    def run(self) -> None:
        try:
            self.proc = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                         bufsize=1, errors="replace")
            assert self.proc.stdout is not None
            with self.path.open("a", encoding="utf-8") as f:
                for line in self.proc.stdout:
                    f.write(line)
                    f.flush()
                    self.lines += 1
                    docker_ts, content = split_docker_ts(line.rstrip("\n"))
                    entry = {"linia": content.strip(), "czas": pg_log_time(content) or docker_ts}
                    if is_panic(content):
                        self.panics.append(entry)
                    if is_enospc(content):
                        self.enospc.append(entry)
        finally:
            self.ended.set()

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if self.is_alive():
            self.join(10)
