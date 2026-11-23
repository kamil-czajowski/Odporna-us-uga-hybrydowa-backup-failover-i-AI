"""Wykres na slajd: jeden testowy przebieg S1 — sygnały surowe, ryzyko M1, progi,
pierwsze alerty B0 i M1 oraz moment awarii. Małe wielokrotności ze wspólną osią czasu
(bez drugiej osi Y). Kolory: M1 = niebieski, B0 = pomarańczowy (paleta zweryfikowana
walidatorem CVD), sygnały surowe i awaria w odcieniach tuszu."""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from matplotlib.ticker import FuncFormatter, MultipleLocator  # noqa: E402

from . import config as C  # noqa: E402

SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
M1_COLOR = "#2a78d6"     # slot 1
B0_COLOR = "#eb6834"     # slot 2
H_WASH = "#e1e0d9"


def _pl(x: float, nd: int = 1) -> str:
    """Liczba z przecinkiem dziesiętnym."""
    return f"{x:.{nd}f}".replace(".", ",")


def _style(ax):
    ax.set_facecolor(SURFACE)
    ax.grid(True, axis="y", color=GRID, lw=0.8, ls="-")
    ax.grid(False, axis="x")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
        ax.spines[side].set_linewidth(0.8)
    ax.tick_params(colors=MUTED, labelcolor=INK_2, labelsize=10, length=3)


def plot_s1_run(path, run, t_fail: float, t_eval: np.ndarray, p_m1: np.ndarray, theta: float,
                b0_alert_s: float | None, m1_alert_s: float | None, seed: int) -> None:
    plt.rcParams.update({"font.family": "DejaVu Sans", "axes.unicode_minus": False})
    t_sc = run.log["start_scenariusza_s"]
    x_lo = (t_sc - 5 * 60 - t_fail) / 60.0
    x_hi = 0.75
    rel = (run.t_step - t_fail) / 60.0
    before = run.t_step < t_fail
    sel = before & (rel >= x_lo - 0.5)
    free_pct = run.metrics["wal_free"] / C.WAL_VOLUME_BYTES * 100.0
    age_min = run.metrics["arch_age"] / 60.0
    rel_p = (t_eval - t_fail) / 60.0

    fig, axes = plt.subplots(3, 1, figsize=(13.33, 7.5), dpi=150, sharex=True,
                             gridspec_kw={"height_ratios": [1.0, 0.8, 1.1], "hspace": 0.16})
    fig.patch.set_facecolor(SURFACE)
    fig.subplots_adjust(left=0.085, right=0.975, top=0.825, bottom=0.085)

    for ax in axes:
        _style(ax)
        ax.axvspan(-C.HORIZON_S / 60.0, 0.0, color=H_WASH, alpha=0.45, lw=0, zorder=0)
        ax.axvline((t_sc - t_fail) / 60.0, color=MUTED, lw=1.0, zorder=1)
        ax.axvline(0.0, color=INK, lw=1.4, zorder=3)
        if b0_alert_s is not None:
            ax.axvline((b0_alert_s - t_fail) / 60.0, color=B0_COLOR, lw=1.6, zorder=3)
        if m1_alert_s is not None:
            ax.axvline((m1_alert_s - t_fail) / 60.0, color=M1_COLOR, lw=1.6, zorder=3)

    # --- panel 1: wolne miejsce WAL + próg B0 ------------------------------------------
    ax = axes[0]
    ax.plot(rel[sel], free_pct[sel], color=INK_2, lw=1.6, solid_capstyle="round", zorder=2)
    ax.axhline(C.B0_WAL_FREE_FRAC * 100, color=B0_COLOR, lw=1.1, ls=(0, (4, 3)), zorder=2)
    ax.set_ylim(0, max(100.0, float(np.nanmax(free_pct[sel])) * 1.08))
    ax.yaxis.set_major_locator(MultipleLocator(25))
    ax.set_ylabel("Wolne miejsce\nna wolumenie WAL [%]", color=INK, fontsize=10.5)
    ax.text(x_lo + 0.15, C.B0_WAL_FREE_FRAC * 100 + 3, "próg B0: 10% wolnego miejsca",
            color=INK_2, fontsize=9.5, va="bottom")
    ax.text((t_sc - t_fail) / 60.0 + 0.15, 96, "przerwa tunelu WAN\n(start scenariusza S1)",
            color=INK_2, fontsize=9.5, va="top")
    ax.text(0.12, 96, "awaria", color=INK, fontsize=10, va="top", fontweight="bold")

    # --- panel 2: wiek archiwizacji WAL ---------------------------------------------------
    ax = axes[1]
    ax.plot(rel[sel], age_min[sel], color=INK_2, lw=1.6, solid_capstyle="round", zorder=2)
    top = float(np.nanmax(age_min[sel]))
    ax.set_ylim(0, top * 1.12 if top > 0 else 1)
    ax.set_ylabel("Wiek ostatniej\narchiwizacji WAL [min]", color=INK, fontsize=10.5)

    # --- panel 3: ryzyko M1 + próg θ --------------------------------------------------------
    ax = axes[2]
    psel = rel_p >= x_lo - 0.5
    ax.plot(rel_p[psel], p_m1[psel], color=M1_COLOR, lw=1.8, solid_capstyle="round", zorder=2)
    ax.axhline(theta, color=M1_COLOR, lw=1.1, ls=(0, (4, 3)), zorder=2)
    ax.set_ylim(-0.02, 1.05)
    ax.yaxis.set_major_locator(MultipleLocator(0.25))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: _pl(v, 2)))
    ax.set_ylabel("Ryzyko awarii\nw ciągu 10 min (M1)", color=INK, fontsize=10.5)
    ax.text(x_lo + 0.15, theta + 0.04, f"próg θ = {_pl(theta, 2)} (dobrany na walidacji)",
            color=INK_2, fontsize=9.5, va="bottom")

    # --- wyprzedzenie: strzałki od pierwszego alertu do awarii ---------------------------------
    def lead_arrow(ax, t_alert, y, label):
        x0 = (t_alert - t_fail) / 60.0
        ax.annotate("", xy=(0.0, y), xytext=(x0, y),
                    arrowprops={"arrowstyle": "<->", "color": INK, "lw": 1.0, "shrinkA": 0, "shrinkB": 0})
        ax.text(x0 / 2.0, y + 0.035 * (ax.get_ylim()[1] - ax.get_ylim()[0]), label,
                color=INK, fontsize=10, ha="center", va="bottom", fontweight="bold")

    if m1_alert_s is not None:
        lead_arrow(axes[2], m1_alert_s, 0.12,
                   f"M1: alert {_pl((t_fail - m1_alert_s) / 60.0)} min przed awarią")
    if b0_alert_s is not None:
        lead = (t_fail - b0_alert_s) / 60.0
        y_b0 = 45.0
        if lead >= 2.5:
            lead_arrow(axes[0], b0_alert_s, y_b0, f"B0: alert {_pl(lead)} min przed awarią")
        else:   # krótka strzałka — etykieta obok, po lewej stronie linii alertu
            lead_arrow(axes[0], b0_alert_s, y_b0, "")
            axes[0].text((b0_alert_s - t_fail) / 60.0 - 0.2, y_b0, f"B0: alert {_pl(lead)} min\nprzed awarią",
                         color=INK, fontsize=10, ha="right", va="center", fontweight="bold")

    axes[-1].set_xlim(x_lo, x_hi)
    axes[-1].xaxis.set_major_locator(MultipleLocator(2))
    axes[-1].xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}".replace("-", "−")))
    axes[-1].set_xlabel("Czas względem awarii [min]   (0 = awaria: ≥ 3 kolejne nieudane sondy Edge)",
                        color=INK, fontsize=10.5)

    fig.text(0.085, 0.958, f"PoC-3: kiedy ostrzegają B0 i M1 — testowy przebieg {run.run_id} (scenariusz S1)",
             color=INK, fontsize=15, fontweight="bold", ha="left")
    fig.text(0.085, 0.922, "Przerwa tunelu WAN → WAL nie trafia do archiwum ani do repliki → wolumen WAL "
             "się zapełnia → awaria bazy.", color=INK_2, fontsize=10.5, ha="left")
    fig.text(0.085, 0.895, f"Dane syntetyczne (ziarno {seed}) — dowód wykonalności, nie dowód jakości.",
             color=INK_2, fontsize=10.5, ha="left")
    handles = [
        Line2D([], [], color=M1_COLOR, lw=2.0, label="M1: ryzyko, próg θ, 1. alert"),
        Line2D([], [], color=B0_COLOR, lw=2.0, label="B0: próg, 1. alert"),
        Line2D([], [], color=INK_2, lw=2.0, label="sygnał surowy"),
        Line2D([], [], color=INK, lw=1.4, label="awaria"),
        Line2D([], [], color=MUTED, lw=1.0, label="przerwa tunelu WAN"),
        Patch(facecolor=H_WASH, alpha=0.8, label="okno H: 10 min przed awarią"),
    ]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.079, 0.888), ncol=6, frameon=False,
               fontsize=9.5, handlelength=1.6, columnspacing=1.3, labelcolor=INK_2)
    fig.savefig(path, facecolor=SURFACE)
    plt.close(fig)
