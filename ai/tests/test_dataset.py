"""Eksport przebiegu z Prometheusa i odczyt zbioru danych (US-39)."""

import json

import numpy as np
from feniks_ai import config as C
from feniks_ai.dataset import export_run, find_runs, load_run, read_injection_log
from feniks_ai.signals import METRIC_IDS

LOG = [
    {"zdarzenie": "start", "czas": "2026-12-11T12:00:00Z", "t_s": 0, "przebieg": "p1", "scenariusz": "S1", "ziarno": 7},
    {"zdarzenie": "wstrzykniecie", "czas": "2026-12-11T12:05:00Z", "t_s": 300, "krok": "odciecie_lacza_wan"},
    {"zdarzenie": "awaria", "czas": "2026-12-11T12:15:00Z", "t_s": 900, "krok": "panic_wal_pelny"},
    {"zdarzenie": "koniec", "czas": "2026-12-11T12:20:00Z", "t_s": 1200, "wynik": "awaria"},
]


class FakeProm:
    def range_on_grid(self, expr, start, end, step):
        n = int((end - start) // step) + 1
        v = np.arange(n, dtype=float)
        v[3] = np.nan
        return v


def _write_log(d):
    d.mkdir(parents=True)
    (d / "wstrzykniecia.jsonl").write_text("\n".join(json.dumps(e) for e in LOG) + "\n")


def test_injection_log(tmp_path):
    _write_log(tmp_path / "p1")
    info = read_injection_log(tmp_path / "p1")
    assert info["scenariusz"] == "S1" and info["start_scenariusza_s"] == 300 and info["awaria_z_logu_s"] == 900
    assert info["koniec_unix"] - info["start_unix"] == 1200


def test_export_and_load_roundtrip(tmp_path):
    _write_log(tmp_path / "runs" / "p1")
    export_run(tmp_path / "runs" / "p1", FakeProm())
    [d] = find_runs(tmp_path / "runs")
    run = load_run(d)
    assert run.run_id == "p1" and run.scenario == "S1"
    assert len(run.t_step) == 1200 // C.STEP_S + 1 and len(run.t_tick) == 1200 // C.TICK_S + 1
    assert set(run.metrics) == set(METRIC_IDS)
    assert np.isnan(run.metrics["p95"][3]) and run.metrics["p95"][4] == 4.0
    assert np.isnan(run.live_risk[3]) and run.live_risk[4] == 4.0       # ryzyko z działającego predyktora
