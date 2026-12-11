"""Metody: B0 (reguły progowe) i M1 (HistGradientBoostingClassifier) — dok. 08, §6–7.
Przeniesione z PoC-3; podział i fałdy warstwowane po scenariuszu przebiegu."""

from __future__ import annotations

import itertools
import logging

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score
from sklearn.utils.class_weight import compute_sample_weight

from . import config as C
from .evaluation import summarize_run, window_counts

log = logging.getLogger("feniks_ai")


# --------------------------------------------------------------------------------------
# Reguły alertów
# --------------------------------------------------------------------------------------
def fire_for(cond: np.ndarray, for_s: float) -> np.ndarray:
    """Stan „firing” reguły z czasem trwania `for` (jak w Prometheusie): alert odpala,
    gdy warunek jest prawdziwy w każdej ocenie przez `for_s`. Brak danych (NaN -> False)
    zeruje oczekiwanie, tak jak brak serii w Prometheusie."""
    need = int(round(for_s / C.STEP_S)) + 1
    out = np.zeros(len(cond), dtype=bool)
    streak = 0
    for i, c in enumerate(cond):
        streak = streak + 1 if c else 0
        out[i] = streak >= need
    return out


def b0_firing(metrics: dict[str, np.ndarray]) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """B0 (dok. 08, §6): p95 > 0,8 s (2 min) lub 5xx > 5% (2 min) lub wolne miejsce WAL < 10%
    lub pamięć > 90% limitu. Zwraca stan alertu i stany poszczególnych reguł."""
    with np.errstate(invalid="ignore"):
        rules = {
            "p95": fire_for(np.nan_to_num(metrics["p95"], nan=0.0) > C.B0_P95_S, C.B0_P95_FOR_S),
            "5xx": fire_for(np.nan_to_num(metrics["err_5xx"], nan=0.0) > C.B0_5XX_RATIO, C.B0_5XX_FOR_S),
            "wal": fire_for(np.nan_to_num(metrics["wal_free"], nan=np.inf) / C.WAL_VOLUME_BYTES
                            < C.B0_WAL_FREE_FRAC, 0),
            "mem": fire_for(np.nan_to_num(metrics["mem"], nan=0.0) / C.MEM_LIMIT_BYTES > C.B0_MEM_FRAC, 0),
        }
    firing = np.logical_or.reduce(list(rules.values()))
    return firing, rules


def m1_firing(p: np.ndarray, theta: float) -> np.ndarray:
    """AL-11: ryzyko > θ przez co najmniej 1 min (for: 1m)."""
    return fire_for(p > theta, C.M1_FOR_S)


# --------------------------------------------------------------------------------------
# Podział według przebiegów
# --------------------------------------------------------------------------------------
def stratified_pick(run_ids: list[str], scen_of: dict[str, str], frac: float,
                    rng: np.random.Generator) -> list[str]:
    """Wybór ok. `frac` przebiegów z każdego scenariusza (co najmniej 1, gdy są >= 2)."""
    picked = []
    for scen in sorted({scen_of[r] for r in run_ids}):
        ids = sorted(r for r in run_ids if scen_of[r] == scen)
        n = int(round(frac * len(ids)))
        if n == 0 and len(ids) >= 2:
            n = 1
        picked += [ids[i] for i in sorted(rng.permutation(len(ids))[:n])]
    return sorted(picked)


def assign_folds(run_ids: list[str], scen_of: dict[str, str], k: int,
                 rng: np.random.Generator) -> dict[str, int]:
    """GroupKFold według przebiegów, warstwowany po scenariuszu."""
    folds, offset = {}, 0
    for scen in sorted({scen_of[r] for r in run_ids}):
        ids = sorted(r for r in run_ids if scen_of[r] == scen)
        for i, p in enumerate(rng.permutation(len(ids))):
            folds[ids[p]] = (i + offset) % k
        offset += len(ids)
    return folds


# --------------------------------------------------------------------------------------
# M1
# --------------------------------------------------------------------------------------
def param_grid() -> list[dict]:
    keys = list(C.HGB_GRID)
    return [dict(zip(keys, vals, strict=True)) for vals in itertools.product(*(C.HGB_GRID[k] for k in keys))]


def fit_hgb(params: dict, X_fit, y_fit, X_es, y_es, seed: int, w_fit=None, w_es=None
            ) -> HistGradientBoostingClassifier:
    """Trening z early stopping na odłożonych PRZEBIEGACH (X_val), nie na losowych wierszach.
    w_fit, w_es — wagi treningowe okien (0 = okno pominięte w uczeniu, patrz train.training_weights)."""
    model = HistGradientBoostingClassifier(**C.HGB_FIXED, **params, random_state=seed)
    w_val = compute_sample_weight("balanced", y_es)
    if w_es is not None:
        w_val = w_val * w_es
    model.fit(X_fit, y_fit, sample_weight=w_fit, X_val=X_es, y_val=y_es, sample_weight_val=w_val)
    return model


class RunTable:
    """Wiersze (oceniane okna) wielu przebiegów z mapowaniem przebieg -> zakres wierszy."""

    def __init__(self, data: dict, run_ids: list[str]):
        self.run_ids = list(run_ids)
        self.slices, start = {}, 0
        for r in self.run_ids:
            n = len(data[r]["y"])
            self.slices[r] = slice(start, start + n)
            start += n
        self.X = np.vstack([data[r]["X"] for r in self.run_ids])
        self.y = np.concatenate([data[r]["y"] for r in self.run_ids])
        self.w = np.concatenate([data[r].get("w", np.ones(len(data[r]["y"]))) for r in self.run_ids])

    def rows(self, ids: list[str]) -> np.ndarray:
        return np.concatenate([np.arange(self.slices[r].start, self.slices[r].stop) for r in ids])


def cross_validate(data: dict, dev_ids: list[str], scen_of: dict[str, str], seed: int):
    """Przeszukiwanie siatki hiperparametrów z GroupKFold (k = 5) według przebiegów.
    Kryterium: PR-AUC (average precision) przewidywań out-of-fold."""
    table = RunTable(data, dev_ids)
    folds = assign_folds(dev_ids, scen_of, C.N_FOLDS, np.random.default_rng([seed, 1]))
    # stały podział early stopping w każdym fałdzie (ten sam dla wszystkich kombinacji)
    plan = []
    for f in range(C.N_FOLDS):
        train_ids = [r for r in dev_ids if folds[r] != f]
        val_ids = [r for r in dev_ids if folds[r] == f]
        es_ids = stratified_pick(train_ids, scen_of, C.ES_FRACTION, np.random.default_rng([seed, 100 + f]))
        fit_ids = [r for r in train_ids if r not in set(es_ids)]
        plan.append((table.rows(fit_ids), table.rows(es_ids), table.rows(val_ids)))

    results = []
    for i, params in enumerate(param_grid()):
        oof = np.full(len(table.y), np.nan)
        iters = []
        for fit_rows, es_rows, val_rows in plan:
            model = fit_hgb(params, table.X[fit_rows], table.y[fit_rows],
                            table.X[es_rows], table.y[es_rows], seed, table.w[fit_rows], table.w[es_rows])
            oof[val_rows] = model.predict_proba(table.X[val_rows])[:, 1]
            iters.append(int(model.n_iter_))
        ap = float(average_precision_score(table.y, oof, sample_weight=table.w))
        results.append({"params": params, "pr_auc_oof": ap, "iteracje": iters, "oof": oof})
        log.info("  siatka %2d/%d %s -> PR-AUC (OOF) = %.4f, iteracje %s",
                 i + 1, len(param_grid()), params, ap, iters)
    best = max(results, key=lambda r: r["pr_auc_oof"])   # przy remisie: pierwsza w kolejności siatki
    return table, folds, results, best


def calibrate(oof: np.ndarray, y: np.ndarray, w: np.ndarray | None = None) -> IsotonicRegression:
    """Kalibracja izotoniczna na przewidywaniach out-of-fold (dok. 08, §6)."""
    return IsotonicRegression(y_min=0.0, y_max=1.0, out_of_bounds="clip").fit(oof, y, sample_weight=w)


def select_theta(p_by_run: dict[str, np.ndarray], data: dict) -> tuple[dict, list[dict]]:
    """θ maksymalizuje F1 okien na walidacji przy ≤ 2 fałszywych alarmach / 24 h (dok. 08, §7).
    Remis: mniej fałszywych alarmów, potem środkowy z progów o tym samym wyniku — największy margines
    w obie strony, gdy ryzyko po kalibracji ma mało poziomów (np. 0 i 1 przy rozdzielnych danych)."""
    rows = []
    for th in C.THETA_GRID:
        tp = fp = fn = n_fa = 0
        y0_s = 0.0
        detected, leads = 0, []
        n_fail = 0
        for r, p in p_by_run.items():
            d = data[r]
            cnt = window_counts(p > th, d["y"])
            tp, fp, fn = tp + cnt["tp"], fp + cnt["fp"], fn + cnt["fn"]
            s = summarize_run(d["t"], m1_firing(p, th), d["y"], d["t_fail"])
            n_fa += s["n_false"]
            y0_s += s["y0_s"]
            if d["t_fail"] is not None:
                n_fail += 1
                if s["detected"]:
                    detected += 1
                    leads.append(s["lead_s"])
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        rows.append({
            "theta": th, "f1": f1, "precyzja": prec, "czulosc": rec,
            "fa": n_fa, "fa_24h": n_fa / (y0_s / 86400.0), "godziny_y0": y0_s / 3600.0,
            "czulosc_zdarzeniowa": detected / n_fail if n_fail else None,
            "mediana_wyprzedzenia_s": float(np.median(leads)) if leads else None,
        })
    feasible = [r for r in rows if r["fa_24h"] <= C.FA_LIMIT_PER_24H]
    if feasible:
        top = max((r["f1"], -r["fa_24h"]) for r in feasible)
        ties = [r for r in feasible if (r["f1"], -r["fa_24h"]) == top]
    else:   # ograniczenia nie da się spełnić — najmniej fałszywych alarmów, potem F1
        top = min((r["fa_24h"], -r["f1"]) for r in rows)
        ties = [r for r in rows if (r["fa_24h"], -r["f1"]) == top]
    best = ties[(len(ties) - 1) // 2]
    best = {**best, "ograniczenie_fa_spelnione": bool(feasible)}
    return best, rows
