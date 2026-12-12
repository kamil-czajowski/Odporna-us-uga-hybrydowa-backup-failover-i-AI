"""Etykietowanie (dok. 08, §4) i cechy okien (dok. 08, §5) — przeniesione z PoC-3 bez zmian logiki."""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from . import config as C
from .signals import METRIC_IDS

if TYPE_CHECKING:
    from .dataset import Run

W1, W5, W15 = (60 // C.STEP_S, 300 // C.STEP_S, 900 // C.STEP_S)   # 4, 20, 60 kroków
STATS = ("last", "mean_1m", "max_5m", "std_5m", "slope_5m", "slope_15m", "delta_15m")
DERIVED = ("p95__ratio_baseline", "wal_free__time_to_full_min", "mem__time_to_limit_min", "missing_frac_5m")
TTF_CAP_MIN = 120.0     # obcięcie szacowanego czasu do 2 h (dok. 08, §5)
EPS_PER_MIN = 1.0       # ε w mianowniku czasu do zapełnienia [jednostka metryki / min]


# --------------------------------------------------------------------------------------
# Etykietowanie
# --------------------------------------------------------------------------------------
def failure_time_from_probes(t_tick: np.ndarray, probe_ok: np.ndarray,
                             n_consecutive: int = C.FAIL_CONSECUTIVE_PROBES) -> float | None:
    """T_fail = czas pierwszej nieudanej sondy w pierwszej serii >= n kolejnych nieudanych
    sond Edge (dok. 07, §5). Brak takiej serii -> None (przebieg bez awarii)."""
    streak = 0
    for i, ok in enumerate(probe_ok):
        streak = 0 if ok else streak + 1
        if streak >= n_consecutive:
            return float(t_tick[i - n_consecutive + 1])
    return None


def label_run(run: Run) -> tuple[float | None, np.ndarray, np.ndarray]:
    """Zwraca (T_fail, y, maska_oceny) dla kroków 15 s.

    y = 1 dla t ∈ [T_fail − H, T_fail); 0 w pozostałych chwilach.
    Maskowane (pomijane w treningu i ewaluacji): rozgrzewka (t < 0) oraz okna od T_fail
    do końca przebiegu — awaria i powrót do normy (dok. 08, §4). Krok o czasie t zawiera
    próbki z chwil <= t, więc żaden nie-maskowany krok nie widzi danych z awarii.
    """
    t_fail = failure_time_from_probes(run.t_tick, run.probe_ok)
    t = run.t_step
    mask = t >= 0
    y = np.zeros(len(t), dtype=int)
    if t_fail is not None:
        mask &= t < t_fail
        y[(t >= t_fail - C.HORIZON_S) & (t < t_fail)] = 1
    return t_fail, y, mask


# --------------------------------------------------------------------------------------
# Cechy
# --------------------------------------------------------------------------------------
def feature_names() -> list[str]:
    return [f"{m}__{s}" for m in METRIC_IDS for s in STATS] + list(DERIVED)


def feature_group(name: str) -> str:
    """Grupa cechy = metryka źródłowa (do ważności permutacyjnej)."""
    return "braki_danych" if name == "missing_frac_5m" else name.split("__")[0]


def _win(x: np.ndarray, w: int) -> np.ndarray:
    pad = np.full(w - 1, np.nan)
    return sliding_window_view(np.concatenate([pad, x]), w)


def _slope_per_min(win: np.ndarray) -> np.ndarray:
    """Nachylenie regresji liniowej w oknie [jednostka/min], z pominięciem braków."""
    x = np.arange(win.shape[1]) * (C.STEP_S / 60.0)
    valid = ~np.isnan(win)
    n = valid.sum(axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mx = (valid * x).sum(axis=1) / n
        my = np.where(valid, win, 0.0).sum(axis=1) / n
        dx = np.where(valid, x[None, :] - mx[:, None], 0.0)
        dy = np.where(valid, win - my[:, None], 0.0)
        s = (dx * dy).sum(axis=1) / (dx * dx).sum(axis=1)
    s[n < 3] = np.nan
    return s


def compute_features(metrics: dict[str, np.ndarray]) -> np.ndarray:
    """Macierz cech (liczba kroków × liczba cech) z serii metryk 15 s.
    Cecha w kroku t używa wyłącznie próbek z okna kończącego się w t (przyczynowo)."""
    cols = []
    stats_cache = {}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)
        for m in METRIC_IDS:
            x = metrics[m].astype(float)
            w5, w15 = _win(x, W5), _win(x, W15)
            st = {
                "last": x,
                "mean_1m": np.nanmean(_win(x, W1), axis=1),
                "max_5m": np.nanmax(w5, axis=1),
                "std_5m": np.nanstd(w5, axis=1),
                "slope_5m": _slope_per_min(w5),
                "slope_15m": _slope_per_min(w15),
                "delta_15m": x - np.nanmean(w15, axis=1),
            }
            stats_cache[m] = st
            cols += [st[s] for s in STATS]

        # stosunek p95 do wartości bazowej (mediana kroczącego okna 15 min)
        p95_base = np.nanmedian(_win(metrics["p95"].astype(float), W15), axis=1)
        cols.append(stats_cache["p95"]["mean_1m"] / p95_base)
        # szacowany czas do zapełnienia wolumenu WAL = wolne / max(−nachylenie, ε), obcięty do 2 h
        free = metrics["wal_free"].astype(float)
        ttf = free / np.maximum(-stats_cache["wal_free"]["slope_5m"], EPS_PER_MIN)
        cols.append(np.clip(ttf, 0.0, TTF_CAP_MIN))
        # szacowany czas do przekroczenia limitu pamięci kontenera
        mem = metrics["mem"].astype(float)
        ttl = (C.MEM_LIMIT_BYTES - mem) / np.maximum(stats_cache["mem"]["slope_5m"], EPS_PER_MIN)
        cols.append(np.clip(ttl, 0.0, TTF_CAP_MIN))
        # odsetek brakujących próbek w oknie 5 min (wszystkie metryki)
        miss = np.mean([np.isnan(_win(metrics[m].astype(float), W5)).mean(axis=1) for m in METRIC_IDS], axis=0)
        cols.append(miss)
    return np.column_stack(cols)
