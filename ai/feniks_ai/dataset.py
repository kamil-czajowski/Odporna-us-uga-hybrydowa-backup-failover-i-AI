"""Zbiór danych z przebiegów laboratoryjnych (US-39; dok. 08, §3–4).

Przebieg = katalog z logiem wstrzyknięć chaos/chaos.py (`wstrzykniecia.jsonl`, schemat feniks-chaos/1).
Eksport pobiera z Prometheusa (query_range) sygnały modelu z krokiem 15 s i sondę Edge z krokiem 5 s
dla okna od zdarzenia `start` do `koniec` przebiegu i zapisuje je do `dane.json` obok logu.
Czas 0 przebiegu = zdarzenie `start`; t_scen = pierwsze wstrzyknięcie (S1: odcięcie łącza WAN).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from . import config as C
from .prom import Prometheus
from .signals import METRIC_IDS, METRICS, PROBE_QUERY

DATA_FILE = "dane.json"
ALERT_IDS = ("AL-11", "AL-12", "AL-13")   # predykcyjny i metoda bazowa — do oceny na żywo (AI-02)
SCHEMA = "feniks-ai-dane/1"


@dataclass
class Run:
    run_id: str
    scenario: str                       # "S1" | "S5" | "S7"
    t_tick: np.ndarray                  # czasy sond [s] od startu przebiegu
    probe_ok: np.ndarray                # wynik sondy Edge co 5 s (1/0; NaN = brak próbki)
    t_step: np.ndarray                  # czasy kroków 15 s [s]
    metrics: dict[str, np.ndarray]      # sygnały modelu (signals.METRIC_IDS) na krokach 15 s
    log: dict = field(default_factory=dict)
    alerts: dict[str, np.ndarray] = field(default_factory=dict)   # alerty z Prometheusa co 5 s (1 = firing)
    live_risk: np.ndarray | None = None  # ryzyko podane przez działający predyktor co 15 s (NaN = nie działał)


def _ts(iso: str) -> float:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()


def read_injection_log(run_dir: Path) -> dict:
    events = [json.loads(line) for line in (run_dir / "wstrzykniecia.jsonl").read_text().splitlines() if line]
    start = next(e for e in events if e["zdarzenie"] == "start")
    end = next((e for e in events if e["zdarzenie"] == "koniec"), None)
    inj = [e for e in events if e["zdarzenie"] == "wstrzykniecie"]
    fail = next((e for e in events if e["zdarzenie"] == "awaria"), None)
    return {
        "przebieg": start["przebieg"], "scenariusz": start["scenariusz"], "ziarno": start.get("ziarno"),
        "start_unix": _ts(start["czas"]),
        "koniec_unix": _ts(end["czas"]) if end else None,
        "wynik": end["wynik"] if end else "brak_konca",
        "start_scenariusza_s": inj[0]["t_s"] if inj else None,
        "awaria_z_logu_s": fail["t_s"] if fail else None,
        "wstrzykniecia": [{"t_s": e["t_s"], "krok": e["krok"]} for e in inj],
    }


def export_run(run_dir: Path, prom: Prometheus, pad_after_s: float = 0.0) -> Path:
    """Eksport jednego przebiegu do run_dir/dane.json (nadpisuje)."""
    info = read_injection_log(run_dir)
    if info["koniec_unix"] is None:
        raise RuntimeError(f"{run_dir}: brak zdarzenia `koniec` — przebieg niezakończony")
    t0 = info["start_unix"]
    t1 = info["koniec_unix"] + pad_after_s
    probe = prom.range_on_grid(PROBE_QUERY, t0, t1, C.TICK_S)
    series = {m: prom.range_on_grid(METRICS[m][0], t0, t1, C.STEP_S) for m in METRIC_IDS}

    live = prom.range_on_grid('max(feniks_failure_risk{site="edge"})', t0, t1, C.STEP_S)
    alerts = {a: prom.range_on_grid(f'max(ALERTS{{alert_id="{a}",alertstate="firing"}})', t0, t1, C.TICK_S)
              for a in ALERT_IDS}

    def enc(a: np.ndarray) -> list:
        return [None if np.isnan(v) else round(float(v), 6) for v in a]

    doc = {"schemat": SCHEMA, "log": info, "krok_s": C.STEP_S, "krok_sond_s": C.TICK_S,
           "zapytania": {m: METRICS[m][0] for m in METRIC_IDS},
           "sonda": enc(probe), "sygnaly": {m: enc(series[m]) for m in METRIC_IDS},
           "alerty": {a: enc(v) for a, v in alerts.items()}, "ryzyko_na_zywo": enc(live)}
    out = run_dir / DATA_FILE
    out.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    return out


def load_run(run_dir: Path) -> Run:
    doc = json.loads((run_dir / DATA_FILE).read_text())
    if doc.get("schemat") != SCHEMA:
        raise ValueError(f"{run_dir}: nieznany schemat {doc.get('schemat')}")

    def dec(a):
        return np.array([np.nan if v is None else v for v in a], dtype=float)

    probe = dec(doc["sonda"])
    metrics = {m: dec(doc["sygnaly"][m]) for m in METRIC_IDS}
    n = len(next(iter(metrics.values())))
    return Run(run_id=doc["log"]["przebieg"], scenario=doc["log"]["scenariusz"],
               t_tick=np.arange(len(probe)) * float(doc["krok_sond_s"]), probe_ok=probe,
               t_step=np.arange(n) * float(doc["krok_s"]), metrics=metrics, log=doc["log"],
               alerts={a: dec(v) for a, v in doc.get("alerty", {}).items()},
               live_risk=dec(doc["ryzyko_na_zywo"]) if "ryzyko_na_zywo" in doc else None)


def find_runs(root: Path) -> list[Path]:
    return sorted(p.parent for p in root.rglob("wstrzykniecia.jsonl"))


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
