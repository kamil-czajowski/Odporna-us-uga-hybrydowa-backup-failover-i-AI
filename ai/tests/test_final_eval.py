"""Końcowa ocena gotowego modelu na nowych przebiegach (US-52)."""

import json
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest
from feniks_ai import config as C

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "ai" / "model"
RUNS = ROOT / "evidence" / "US-39" / "2026-12-11-kampania" / "przebiegi"
M4 = ROOT / "evidence" / "US-41" / "2026-12-11T15-58Z" / "metrics.json"
S1_TEST = "2026-12-11T14-03-49Z-S1"      # przebieg testowy z M4 — znany wynik do porównania

pytest.importorskip("joblib")
pytestmark = pytest.mark.skipif(not (RUNS / S1_TEST / "dane.json").exists(), reason="brak danych z kampanii M4")


TRENING = datetime.fromisoformat(json.loads((MODEL / "model-card.json").read_text())["data_treningu"]).timestamp()


def _as_new(tmp_path: Path, src: str, name: str, alerts: dict | None = None, start: float = TRENING + 3600) -> Path:
    """Kopia przebiegu pod nową nazwą i z datą po treningu — dla oceny to przebieg, którego model nie zna."""
    d = tmp_path / "runs" / name
    shutil.copytree(RUNS / src, d)
    doc = json.loads((d / "dane.json").read_text())
    doc["log"] |= {"przebieg": name, "start_unix": start}
    if alerts:
        doc["alerty"] = {a: [1 if od <= i * C.TICK_S <= do else None for i in range(len(doc["sonda"]))]
                         for a, (od, do) in alerts.items()}
    (d / "dane.json").write_text(json.dumps(doc))
    return tmp_path / "runs"


def test_runs_used_in_m4_are_rejected(tmp_path):
    from feniks_ai.final_eval import run_final_evaluation
    with pytest.raises(RuntimeError, match="brak nowych przebiegów"):
        run_final_evaluation([RUNS], MODEL, tmp_path / "out")


def test_same_result_as_m4_for_the_same_data(tmp_path):
    from feniks_ai.final_eval import run_final_evaluation
    m4 = {r["metoda"]: r for r in json.loads(M4.read_text())["przebiegi_testowe"] if r["przebieg"] == S1_TEST}
    t_fail = m4["M1"]["t_fail_s"]
    root = _as_new(tmp_path, S1_TEST, "nowy-S1", {"AL-11": (t_fail - 200, t_fail + 60)})
    w = run_final_evaluation([root, RUNS], MODEL, tmp_path / "out")
    assert set(w["przebiegi"]) == {"nowy-S1"} and S1_TEST in w["pominiete"]
    got = {r["metoda"]: r for r in w["przebiegi_testowe"]}
    for m in ("B0", "M1"):
        assert got[m]["wyprzedzenie_s"] == pytest.approx(m4[m]["wyprzedzenie_s"])
    assert w["alerty_na_zywo"]["nowy-S1"]["AL-11"]["wyprzedzenie_s"] == pytest.approx(200, abs=C.TICK_S)
    md = (tmp_path / "out" / "wyniki.md").read_text()
    assert "nowy-S1" in md and "nan" not in md.lower()
    assert b"\r" not in (tmp_path / "out" / "ryzyko-nowy-S1.csv").read_bytes()


def test_replay_of_another_model_version_skips_live_alerts(tmp_path):
    from feniks_ai.final_eval import run_final_evaluation
    root = _as_new(tmp_path, S1_TEST, "nowy-S1", {"AL-11": (1000, 1300)})
    w = run_final_evaluation([root], MODEL, tmp_path / "out", odtworzenie=True)
    assert w["alerty_na_zywo"] is None and w["wyniki"]["M1"]["wykryte_awarie"] == 1
    assert "działała inna wersja modelu" in (tmp_path / "out" / "wyniki.md").read_text()


def test_runs_before_training_are_marked_and_give_no_live_alerts(tmp_path):
    from feniks_ai.final_eval import run_final_evaluation
    root = _as_new(tmp_path, S1_TEST, "stary-S1", {"AL-11": (1000, 1300)}, start=TRENING - 3600)
    _as_new(tmp_path, S1_TEST, "nowy-S1", {"AL-11": (1000, 1300)})
    (root / "bez-eksportu").mkdir()
    shutil.copy(root / "nowy-S1" / "wstrzykniecia.jsonl", root / "bez-eksportu")
    doc = json.loads((root / "nowy-S1" / "dane.json").read_text())
    n = len(next(iter(doc["sygnaly"].values())))
    doc["ryzyko_na_zywo"] = [None] * (n - n // 2) + [0.3] * (n // 2)      # predyktor działał przez pół przebiegu
    (root / "nowy-S1" / "dane.json").write_text(json.dumps(doc))
    w = run_final_evaluation([root], MODEL, tmp_path / "out")
    assert w["przebiegi"]["stary-S1"]["przed_treningiem"] and not w["przebiegi"]["nowy-S1"]["przed_treningiem"]
    assert set(w["alerty_na_zywo"]) == {"nowy-S1"} and w["bez_danych"] == ["bez-eksportu"]
    assert w["przebiegi"]["nowy-S1"]["predyktor_dzialal"] == pytest.approx(0.5, abs=0.02)
    assert w["przebiegi"]["stary-S1"]["predyktor_dzialal"] is None
    md = (tmp_path / "out" / "wyniki.md").read_text()
    assert "Sprzed treningu tego modelu" in md and "nieocenione:** bez-eksportu" in md and "50% czasu" in md


def test_tampered_model_is_refused(tmp_path):
    from feniks_ai.final_eval import load_frozen
    shutil.copytree(MODEL, tmp_path / "model")
    with (tmp_path / "model" / "feniks-failure-risk.joblib").open("ab") as f:
        f.write(b"\0")
    with pytest.raises(RuntimeError, match="SHA-256"):
        load_frozen(tmp_path / "model")


def test_alert_that_ended_long_before_failure_is_not_counted():
    from types import SimpleNamespace

    from feniks_ai.final_eval import live_leads
    t = np.arange(0, 2000, C.TICK_S)
    run = SimpleNamespace(alerts={"AL-11": np.where((t >= 100) & (t <= 200), 1.0, np.nan),
                                  "AL-12": np.where(t >= 1700, 1.0, np.nan)})
    z = live_leads({"run": run, "t_fail": 1800.0})
    assert z["AL-11"] == {"epizody": 1, "wyprzedzenie_s": None}     # skończył się ponad 10 min przed awarią
    assert z["AL-12"]["wyprzedzenie_s"] == pytest.approx(100, abs=C.TICK_S)
