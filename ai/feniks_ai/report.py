"""Wykresy do dowodów US-41 i prezentacji M4: ryzyko M1 na tle etykiet, alertów B0 i T_fail.

Wejście: katalog dowodów z treningu (ryzyko-<przebieg>.csv, metrics.json).
Wyjście: ryzyko-<przebieg>.png w tym samym katalogu.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def plot_runs(evidence: Path) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    metrics = json.loads((evidence / "metrics.json").read_text())
    theta = metrics["karta"]["theta"]
    m1_runs = [r for r in metrics["przebiegi_testowe"] if r["metoda"] == "M1"]
    t_fail = {r["przebieg"]: r["t_fail_s"] for r in m1_runs}
    t_scen = {r["przebieg"]: r.get("start_scenariusza_s") for r in m1_runs}
    out = []
    for csv in sorted(evidence.glob("ryzyko-*.csv")):
        run_id = csv.stem.removeprefix("ryzyko-")
        d = np.genfromtxt(csv, delimiter=",", names=True)
        t = (d["t_s"] - d["t_s"][0]) / 60.0
        fig, ax = plt.subplots(figsize=(9, 3.2), dpi=120)
        y = d["y"] > 0.5
        ax.fill_between(t, 0, 1, where=y, step="post", color="#f4c7a1", alpha=0.6, label="okno przed awarią (y = 1)")
        ax.step(t, d["ryzyko_M1"], where="post", color="#1f5fa8", lw=1.6, label="ryzyko M1")
        ax.axhline(theta, color="#1f5fa8", ls="--", lw=1, label=f"θ = {theta:.2f}")
        for col, color, yy, lab in (("alert_M1", "#1f5fa8", 1.04, "AL-11 (M1)"), ("alert_B0", "#b23b3b", 1.09, "B0")):
            on = d[col] > 0.5
            if on.any():
                ax.scatter(t[on], np.full(on.sum(), yy), s=6, color=color, marker="s", label=f"alert {lab}")
        ts = t_scen.get(run_id)
        if ts is not None and run_id.endswith("S1"):
            ax.axvline((ts - d["t_s"][0]) / 60.0, color="#e08a1e", lw=1.2, ls=":", label="odcięcie łącza WAN")
        tf = t_fail.get(run_id)
        if tf is not None:
            ax.axvline((tf - d["t_s"][0]) / 60.0, color="black", lw=1.2, label="T_fail (sondy)")
        ax.set_ylim(-0.02, 1.13)
        ax.set_xlabel("czas od początku przebiegu [min]")
        ax.set_ylabel("ryzyko")
        ax.set_title(run_id, fontsize=9)
        ax.legend(loc="center left", fontsize=7, frameon=False, bbox_to_anchor=(1.0, 0.5))
        fig.tight_layout()
        png = csv.with_suffix(".png")
        fig.savefig(png)
        plt.close(fig)
        out.append(png)
    return out
