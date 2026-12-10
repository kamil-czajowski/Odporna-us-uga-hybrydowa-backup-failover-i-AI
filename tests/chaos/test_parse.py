"""Parsowanie wyjścia narzędzi: log PostgreSQL, `docker logs -t`, df, skrypty w kontenerach."""
from __future__ import annotations

import pytest
from feniks_chaos.parse import (
    first_json,
    is_enospc,
    is_panic,
    lsn_to_int,
    parse_call_result,
    parse_df,
    parse_kv_lines,
    parse_s6_output,
    parse_tagged,
    pg_log_pid,
    pg_log_time,
    pg_setting_seconds,
    split_docker_ts,
)

T0 = 1796765400.0          # 2026-12-08T21:30:00Z
PANIC = ('2026-12-08 21:30:00.123 UTC [4242] PANIC:  could not write to file "pg_wal/xlogtemp.4242": '
         "No space left on device")


def test_pg_log_line():
    assert pg_log_time(PANIC) == pytest.approx(T0 + 0.123)
    assert pg_log_pid(PANIC) == 4242
    assert is_panic(PANIC) and is_enospc(PANIC)
    assert pg_log_time("bez znacznika czasu") is None and pg_log_pid("x") is None
    assert not is_panic("2026-12-08 21:30:00.123 UTC [1] LOG:  checkpoint starting: wal")


def test_split_docker_ts():
    ts, rest = split_docker_ts("2026-12-08T21:30:00.123456789Z " + PANIC)
    assert ts == pytest.approx(T0 + 0.123456) and rest == PANIC
    assert split_docker_ts("2026-12-08T21:30:00Z")[0] == pytest.approx(T0)      # FinishedAt bez ułamka
    assert split_docker_ts("zwykła linia") == (None, "zwykła linia")


def test_parse_df():
    out = "Filesystem 1-blocks Used Available Capacity Mounted on\ntmpfs 201326592 16777216 184549376 9% /pgwal\n"
    assert parse_df(out) == {"system_plikow": "tmpfs", "rozmiar": 201326592, "zajete": 16777216,
                             "wolne": 184549376, "montowanie": "/pgwal"}
    assert parse_df("/dev/vda1 100 50 50 50% /var/lib/postgresql")["montowanie"] == "/var/lib/postgresql"
    assert parse_df("") is None
    assert parse_df("df: /brak: No such file or directory") is None


def test_parse_tagged_and_kv_lines():
    out = "#df tmpfs 1 2 3 4% /pgwal\nśmieci\n#memstat anon 100\n#memstat shmem 200\n#mem 300 400\n"
    tags = parse_tagged(out)
    assert tags["df"] == ["tmpfs 1 2 3 4% /pgwal"] and tags["mem"] == ["300 400"]
    assert parse_kv_lines(tags["memstat"]) == {"anon": 100, "shmem": 200}
    assert parse_kv_lines(["oom 0", "oom_kill 2", "zle x"]) == {"oom": 0, "oom_kill": 2}


def test_first_json_skips_noise():
    assert first_json(["psql: error", "{zepsuty", '{"a": 1}', '{"b": 2}']) == {"a": 1}
    assert first_json(["brak"]) is None


def test_parse_s6_output():
    out = ("#S6 t_przed 2026-12-08T21:30:00.123456Z\n#S6 lsn_przed 0/3000060\n#S6 xid 812\n"
           '{"operacja":"nadpisanie","tabela":"orders","id":5}\n'
           '{"operacja":"usuniecie","tabela":"order_items","id":7,"pozycja":1}\n'
           "#S6 t_po 2026-12-08T21:30:00.200000Z\n")
    markers, rows = parse_s6_output(out)
    assert markers == {"t_przed": "2026-12-08T21:30:00.123456Z", "lsn_przed": "0/3000060", "xid": "812",
                       "t_po": "2026-12-08T21:30:00.200000Z"}
    assert [r["id"] for r in rows] == [5, 7]


def test_parse_call_result():
    assert parse_call_result("5242880|4980\n") == (5242880, 4980)
    assert parse_call_result("ERROR: x\n") is None


@pytest.mark.parametrize("lsn, value", [("0/3000060", 0x3000060), ("1/0", 1 << 32), ("A/FF", (10 << 32) | 255),
                                        (None, None), ("", None), ("x/y", None), ("123", None)])
def test_lsn_to_int(lsn, value):
    assert lsn_to_int(lsn) == value


@pytest.mark.parametrize("text, seconds", [("60s", 60.0), ("5min", 300.0), ("0", 0.0), ("200ms", 0.2),
                                           ("1h", 3600.0), ("-1", -1.0), (None, None), ("abc", None)])
def test_pg_setting_seconds(text, seconds):
    assert pg_setting_seconds(text) == seconds
