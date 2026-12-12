"""Ewaluacja (dok. 08, §8): epizody alertów, metryki okien i zdarzeń, bootstrap po przebiegach."""

from __future__ import annotations

import numpy as np
from scipy.stats import beta, chi2
from sklearn.metrics import average_precision_score

from . import config as C


def exact_proportion_ci(k: int, n: int, level: float = 0.95) -> list[float]:
    """Dokładny przedział Cloppera–Pearsona dla odsetka k/n (np. czułości zdarzeniowej)."""
    if n == 0:
        return [float("nan"), float("nan")]
    a = (1.0 - level) / 2.0
    lo = 0.0 if k == 0 else float(beta.ppf(a, k, n - k + 1))
    hi = 1.0 if k == n else float(beta.ppf(1.0 - a, k + 1, n - k))
    return [lo, hi]


def exact_rate_ci_per_24h(k: int, hours: float, level: float = 0.95) -> list[float]:
    """Dokładny przedział Poissona (Garwood) dla k zdarzeń w czasie `hours`, w przeliczeniu na 24 h."""
    a = (1.0 - level) / 2.0
    lo = 0.0 if k == 0 else 0.5 * float(chi2.ppf(a, 2 * k))
    hi = 0.5 * float(chi2.ppf(1.0 - a, 2 * k + 2))
    return [lo * 24.0 / hours, hi * 24.0 / hours]


def hours_to_confirm_rate(limit_per_24h: float, level: float = 0.95) -> float:
    """Ile godzin bez ani jednego alarmu potrzeba, by górna granica przedziału spadła do limitu."""
    return 0.5 * float(chi2.ppf(1.0 - (1.0 - level) / 2.0, 2)) * 24.0 / limit_per_24h


def episodes(t: np.ndarray, firing: np.ndarray,
             merge_gap_s: float = C.EPISODE_MERGE_GAP_S) -> list[tuple[float, float]]:
    """Epizody = ciągi kroków z aktywnym alertem; łączone, gdy przerwa < 2 min (dok. 08, §8).
    Zwraca (czas pierwszego, czas ostatniego kroku z alertem)."""
    idx = np.flatnonzero(firing)
    if len(idx) == 0:
        return []
    cut = np.flatnonzero(np.diff(idx) > 1)
    starts = np.r_[idx[0], idx[cut + 1]]
    ends = np.r_[idx[cut], idx[-1]]
    merged: list[list[float]] = []
    for s, e in zip(t[starts], t[ends], strict=True):
        if merged and (s - merged[-1][1] - C.STEP_S) < merge_gap_s:
            merged[-1][1] = float(e)
        else:
            merged.append([float(s), float(e)])
    return [(s, e) for s, e in merged]


def summarize_run(t: np.ndarray, firing: np.ndarray, y: np.ndarray, t_fail: float | None) -> dict:
    """Podsumowanie zdarzeniowe jednego przebiegu.

    - Epizod trafny: awaria nastąpiła w ciągu H od końca epizodu (epizod zachodzi na okno
      [T_fail − H, T_fail)). Pozostałe epizody to fałszywe alarmy („epizody alertu, po których
      w ciągu H nie nastąpiła awaria”).
    - Awaria wykryta: istnieje epizod trafny (alert w oknie H przed awarią).
    - Wyprzedzenie: T_fail − początek pierwszego trafnego epizodu (chwila odpalenia alertu).
    - y0_s: czas okien bez zbliżającej się awarii (y = 0) — mianownik fałszywych alarmów.
    """
    eps = episodes(t, firing)
    true_eps, false_eps = [], []
    for s, e in eps:
        if t_fail is not None and s < t_fail and e >= t_fail - C.HORIZON_S:
            true_eps.append((s, e))
        else:
            false_eps.append((s, e))
    detected = bool(true_eps) if t_fail is not None else None
    return {
        "episodes": eps,
        "true_episodes": true_eps,
        "false_episodes": false_eps,
        "n_false": len(false_eps),
        "detected": detected,
        "first_alert_s": true_eps[0][0] if true_eps else None,
        "lead_s": (t_fail - true_eps[0][0]) if true_eps else None,
        "y0_s": float((y == 0).sum() * C.STEP_S),
    }


def window_counts(pred: np.ndarray, y: np.ndarray) -> dict:
    pred = np.asarray(pred, dtype=bool)
    yb = np.asarray(y, dtype=bool)
    return {"tp": int((pred & yb).sum()), "fp": int((pred & ~yb).sum()),
            "fn": int((~pred & yb).sum()), "tn": int((~pred & ~yb).sum())}


def aggregate(records: list[dict]) -> dict:
    """Metryki zbiorcze z rekordów przebiegów (rekord: t_fail, summary, counts)."""
    fail = [r for r in records if r["t_fail"] is not None]
    det = [r for r in fail if r["summary"]["detected"]]
    leads = np.array([r["summary"]["lead_s"] for r in det], dtype=float)
    n_fa = int(sum(r["summary"]["n_false"] for r in records))
    y0_h = sum(r["summary"]["y0_s"] for r in records) / 3600.0
    tp = sum(r["counts"]["tp"] for r in records)
    fp = sum(r["counts"]["fp"] for r in records)
    fn = sum(r["counts"]["fn"] for r in records)
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if tp else 0.0
    return {
        "liczba_awarii": len(fail),
        "wykryte_awarie": len(det),
        "czulosc_zdarzeniowa": len(det) / len(fail) if fail else float("nan"),
        "mediana_wyprzedzenia_s": float(np.median(leads)) if len(leads) else float("nan"),
        "p25_wyprzedzenia_s": float(np.percentile(leads, 25)) if len(leads) else float("nan"),
        # analiza wrażliwości: alert odpalony przed oknem H i trwający do awarii daje wyprzedzenie > H
        "wykryte_z_wyprzedzeniem_ponad_H": int((leads > C.HORIZON_S).sum()),
        "mediana_wyprzedzenia_obcieta_do_H_s": (float(np.median(np.minimum(leads, C.HORIZON_S)))
                                                if len(leads) else float("nan")),
        "fa": n_fa,
        "godziny_bez_zblizajacej_sie_awarii": y0_h,
        "fa_24h": n_fa / y0_h * 24.0 if y0_h > 0 else float("nan"),
        "precyzja_okien": prec,
        "czulosc_okien": rec,
        "f1_okien": f1,
        "tp": tp, "fp": fp, "fn": fn,
    }


def bootstrap(records: dict[str, list[dict]], scenarios: list[str], n_boot: int,
              rng: np.random.Generator, pr_arrays: list[tuple[np.ndarray, np.ndarray]] | None = None,
              keys=("czulosc_zdarzeniowa", "mediana_wyprzedzenia_s", "p25_wyprzedzenia_s",
                    "fa_24h", "precyzja_okien", "czulosc_okien")) -> dict:
    """Przedziały ufności 95% metodą bootstrap po przebiegach (losowanie ze zwracaniem
    w obrębie scenariusza). Losowania są wspólne dla metod — porównanie sparowane.
    `pr_arrays` (y, p) na przebieg -> dodatkowo PR-AUC dla M1."""
    strata = [np.array([i for i, s in enumerate(scenarios) if s == sc]) for sc in sorted(set(scenarios))]
    samples = {m: {k: [] for k in keys} for m in records}
    diff, pr = [], []
    for _ in range(n_boot):
        idx = np.concatenate([rng.choice(ix, size=len(ix), replace=True) for ix in strata])
        agg = {m: aggregate([recs[i] for i in idx]) for m, recs in records.items()}
        for m in records:
            for k in keys:
                samples[m][k].append(agg[m][k])
        if "M1" in agg and "B0" in agg:
            diff.append(agg["M1"]["mediana_wyprzedzenia_s"] - agg["B0"]["mediana_wyprzedzenia_s"])
        if pr_arrays is not None:
            yy = np.concatenate([pr_arrays[i][0] for i in idx])
            pp = np.concatenate([pr_arrays[i][1] for i in idx])
            pr.append(average_precision_score(yy, pp) if yy.any() else np.nan)

    def ci(v):
        v = np.asarray(v, dtype=float)
        v = v[~np.isnan(v)]
        return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] if len(v) else [None, None]

    out = {m: {k: ci(samples[m][k]) for k in keys} for m in records}
    if diff:
        out["roznica_median_wyprzedzenia_M1_minus_B0_s"] = ci(diff)
    if pr:
        out["M1"]["pr_auc"] = ci(pr)
    return out


def attribute_false_episode(s: float, e: float, run_log: dict) -> str:
    """Przypisanie fałszywego alarmu do przyczyny z logu wstrzyknięć (diagnostyka)."""
    t_sc = run_log.get("start_scenariusza_s")
    if t_sc is not None and s >= t_sc:
        return "degradacja przed oknem H"
    kinds = set()
    for ev in run_log["zdarzenia_s7"]:
        # skutki zdarzenia trwają jeszcze ok. 5 min (opadanie pamięci, nadrabianie archiwizacji)
        if ev["start_s"] <= e and ev["koniec_s"] + 300 >= s - 60:
            kinds.add(ev["typ"] if ev["typ"] != "drgania_lacza" else f"drgania_lacza_{ev['lacze']}")
    return "+".join(sorted(kinds)) if kinds else "brak zdarzenia S7"
