"""Log wstrzyknięć: format czasu, identyfikator przebiegu, zapis JSONL i walidacja schematu."""
from __future__ import annotations

import json
import threading

import pytest
from feniks_chaos import injlog
from feniks_chaos.injlog import (
    FIELDS,
    SCHEMA,
    InjectionLog,
    make_run_id,
    parse_iso,
    utc_iso,
    validate_event,
    validate_file,
)

T0 = 1796765400.0          # 2026-12-08T21:30:00Z
RUN = "2026-12-08T21-30-00Z-S1"


def make_log(tmp_path, scenario="S1", run_id=RUN, seed=7, clock=None):
    ticks = iter([T0 + i * 0.5 for i in range(10_000)])
    return InjectionLog(tmp_path / "w.jsonl", run_id, scenario, seed, clock=clock or (lambda: next(ticks)))


def good_event(**over):
    ev = {"schemat": SCHEMA, "czas": "2026-12-08T21:30:00.000Z", "t_s": 0.0, "przebieg": RUN, "scenariusz": "S1",
          "nr": 1, "zdarzenie": "start", "krok": "start", "ziarno": 7, "cele": [], "parametry": {}, "wynik": "ok",
          "opis": ""}
    ev.update(over)
    return ev


# ------------------------------------------------------------------ czas i identyfikator

def test_utc_iso_has_milliseconds_and_z_suffix():
    assert utc_iso(T0) == "2026-12-08T21:30:00.000Z"
    assert injlog.TS_RE.match(utc_iso())


def test_utc_iso_truncates_instead_of_rounding():
    # 0.9999 s nie może stać się następną sekundą — znacznik nigdy nie wypada po zdarzeniu
    assert utc_iso(T0 + 0.9999) == "2026-12-08T21:30:00.999Z"


def test_parse_iso_round_trip():
    assert parse_iso(utc_iso(T0 + 1.25)) == pytest.approx(T0 + 1.25)
    assert parse_iso("2026-12-08T21:30:00.123456Z") == pytest.approx(T0 + 0.123456)
    with pytest.raises(ValueError):
        parse_iso("2026-12-08T21:30:00")      # bez strefy


def test_make_run_id():
    assert make_run_id("S6", T0) == "2026-12-08T21-30-00Z-S6"
    assert injlog.RUN_ID_RE.match(make_run_id("S7"))
    with pytest.raises(ValueError):
        make_run_id("S2", T0)                  # S2–S4: Won't (ADR-012)


# ------------------------------------------------------------------ zapis

def test_event_line_has_all_fields_in_order(tmp_path):
    log = make_log(tmp_path)
    log.event("start", "start", parametry={"plan": {"a": 1}}, opis="początek — zażółć gęślą jaźń")
    line = (tmp_path / "w.jsonl").read_text(encoding="utf-8").splitlines()[0]
    ev = json.loads(line)
    assert tuple(ev) == FIELDS
    assert ev["schemat"] == SCHEMA and ev["przebieg"] == RUN and ev["ziarno"] == 7
    assert "zażółć gęślą jaźń" in line          # UTF-8 bez sekwencji \u
    assert '": ' not in line and '", "' not in line       # zwarty zapis: separatory bez spacji


def test_numbering_relative_time_and_explicit_timestamp(tmp_path):
    log = make_log(tmp_path)
    a = log.event("start", "start")
    b = log.event("znacznik", "przed")
    c = log.event("awaria", "panic", ts=T0 + 100.25, wynik="awaria")
    assert [a["nr"], b["nr"], c["nr"]] == [1, 2, 3]
    assert a["t_s"] == 0.0 and b["t_s"] == 0.5
    assert c["czas"] == "2026-12-08T21:31:40.250Z" and c["t_s"] == 100.25


def test_non_finite_numbers_become_null(tmp_path):
    log = make_log(tmp_path)
    ev = log.event("start", "start", parametry={"a": float("nan"), "b": [float("inf"), 1.5], "c": (1, 2)})
    assert ev["parametry"] == {"a": None, "b": [None, 1.5], "c": [1, 2]}
    json.loads((tmp_path / "w.jsonl").read_text())   # poprawny JSON (bez NaN)


@pytest.mark.parametrize("kwargs", [
    {"zdarzenie": "wybuch", "krok": "x"},
    {"zdarzenie": "start", "krok": "Zły krok"},
    {"zdarzenie": "start", "krok": "x", "wynik": "sukces"},
    {"zdarzenie": "start", "krok": "x", "cele": [""]},
])
def test_invalid_event_is_rejected_and_not_written(tmp_path, kwargs):
    log = make_log(tmp_path)
    zdarzenie, krok = kwargs.pop("zdarzenie"), kwargs.pop("krok")
    with pytest.raises(ValueError, match="niezgodne ze schematem"):
        log.event(zdarzenie, krok, **kwargs)
    assert not (tmp_path / "w.jsonl").exists()
    assert log.event("start", "start")["nr"] == 1     # numeracja bez luki


def test_each_event_is_fsynced(tmp_path, monkeypatch):
    calls = []
    real = injlog.os.fsync
    monkeypatch.setattr(injlog.os, "fsync", lambda fd: (calls.append(fd), real(fd)))
    log = make_log(tmp_path)
    log.event("start", "start")
    log.event("koniec", "koniec")
    assert len(calls) == 2


def test_concurrent_writers_keep_numbering_and_lines_intact(tmp_path):
    log = make_log(tmp_path, clock=lambda: T0)
    log.event("start", "start")

    def writer(k):
        for i in range(50):
            log.event("znacznik", f"w{k}_{i}", parametry={"k": k, "i": i, "tekst": "x" * 200})

    threads = [threading.Thread(target=writer, args=(k,)) for k in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    log.event("koniec", "koniec")
    events, errors = validate_file(tmp_path / "w.jsonl")
    assert errors == []
    assert [e["nr"] for e in events] == list(range(1, 403))


def test_rejects_malformed_run_id(tmp_path):
    with pytest.raises(ValueError):
        InjectionLog(tmp_path / "w.jsonl", "przebieg-1", "S1", 1)


# ------------------------------------------------------------------ walidacja

def test_validate_event_accepts_good_event():
    assert validate_event(good_event()) == []


@pytest.mark.parametrize("over, fragment", [
    ({"czas": "2026-12-08T21:30:00Z"}, "milisekundami"),
    ({"czas": "2026-12-08 21:30:00.000Z"}, "milisekundami"),
    ({"scenariusz": "S5"}, "niezgodny z identyfikatorem"),
    ({"scenariusz": "S3"}, "nieznany scenariusz"),
    ({"nr": 0}, "nr"),
    ({"nr": True}, "nr"),
    ({"ziarno": -1}, "ziarno"),
    ({"ziarno": 2**63}, "ziarno"),
    ({"t_s": "1"}, "t_s"),
    ({"parametry": []}, "parametry"),
    ({"parametry": {"x": float("nan")}}, "NaN"),
    ({"schemat": "feniks-chaos/0"}, "schemat"),
])
def test_validate_event_reports_problems(over, fragment):
    errors = validate_event(good_event(**over))
    assert any(fragment in e for e in errors), errors


def test_validate_event_reports_missing_and_unknown_fields():
    ev = good_event()
    del ev["opis"]
    ev["dodatkowe"] = 1
    assert set(validate_event(ev)) == {"brak pola opis", "nieznane pole dodatkowe"}


def test_validate_file_whole_log(tmp_path):
    log = make_log(tmp_path)
    log.event("start", "start")
    log.event("wstrzykniecie", "odciecie_lacza_wan", cele=["vpn-link/dr-s3"])
    log.event("koniec", "koniec", wynik="awaria")
    events, errors = validate_file(tmp_path / "w.jsonl")
    assert errors == [] and len(events) == 3


def test_validate_file_detects_unfinished_and_broken_logs(tmp_path):
    path = tmp_path / "w.jsonl"
    log = InjectionLog(path, RUN, "S1", 7, clock=lambda: T0)
    log.event("znacznik", "bez_startu")
    other = InjectionLog(path, "2026-12-08T21-30-00Z-S1-2", "S1", 7, clock=lambda: T0)
    other.event("znacznik", "inny_przebieg")
    with path.open("a") as f:
        f.write("{nie json\n")
    _, errors = validate_file(path)
    text = " | ".join(errors)
    assert "niepoprawny JSON" in text
    assert "nr 1 zamiast 2" in text
    assert "pole przebieg różni się" in text
    assert "pierwsze zdarzenie nie jest typu start" in text
    assert "ostatnie zdarzenie nie jest typu koniec" in text


def test_validate_file_empty(tmp_path):
    (tmp_path / "w.jsonl").write_text("")
    assert validate_file(tmp_path / "w.jsonl")[1] == ["log jest pusty"]
