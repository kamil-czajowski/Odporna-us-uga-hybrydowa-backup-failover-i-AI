"""Trening i ewaluacja B0 oraz M1 na przebiegach laboratoryjnych (US-40, US-41; dok. 08, §6–8).

Przebieg pracy (jak w PoC-3, dok. 13, §5):
1. etykiety z sond (T_fail, H = 10 min) i cechy okien 1/5/15 min dla każdego przebiegu;
2. podział WEDŁUG PRZEBIEGÓW przed treningiem: ok. 30% przebiegów do testu (warstwowo po scenariuszu);
3. M1: siatka hiperparametrów × GroupKFold na przebiegach dev, kalibracja izotoniczna na OOF,
   próg θ = maks. F1 okien przy <= 2 fałszywych alarmach / 24 h (tylko walidacja);
4. model końcowy na dev (early stopping na osobnych przebiegach);
5. jednorazowa ewaluacja B0 i M1 na odłożonych przebiegach; artefakty: model, karta modelu, metryki.
"""

from __future__ import annotations

import json
import logging
import platform
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
from sklearn.metrics import average_precision_score

from . import config as C
from .dataset import Run, file_sha256, find_runs, load_run
from .evaluation import aggregate, exact_proportion_ci, exact_rate_ci_per_24h, summarize_run, window_counts
from .features import compute_features, feature_names, label_run
from .methods import b0_firing, calibrate, cross_validate, fit_hgb, m1_firing, select_theta, stratified_pick
from .signals import METRIC_IDS, METRICS

log = logging.getLogger("feniks_ai")
MODEL_FILE = "feniks-failure-risk.joblib"
CARD_FILE = "model-card.json"


def training_weights(t: np.ndarray, y: np.ndarray, t_scen: float | None) -> np.ndarray:
    """Wagi okien w UCZENIU (ewaluacja ich nie używa): 0 dla okien z etykietą 1 sprzed pierwszego
    wstrzyknięcia. Przy degradacji krótszej niż H część okien [T_fail − H, T_fail) wypada przed odcięciem
    łącza, gdy w metrykach nie ma jeszcze śladu awarii — to szum etykiet, którego model nie może się
    nauczyć inaczej niż przez przypadkowe cechy. Etykiety i maska oceny zostają bez zmian (dok. 08, §4)."""
    w = np.ones(len(y))
    if t_scen is not None:
        w[(y == 1) & (t < t_scen)] = 0.0
    return w


def prepare(runs: list[Run]) -> dict[str, dict]:
    data = {}
    for r in runs:
        t_fail, y, mask = label_run(r)
        X = compute_features(r.metrics)
        b0, rules = b0_firing({m: r.metrics[m][mask] for m in METRIC_IDS})
        t = r.t_step[mask]
        data[r.run_id] = {"run": r, "t_fail": t_fail, "t": t, "y": y[mask], "X": X[mask],
                          "w": training_weights(t, y[mask], r.log.get("start_scenariusza_s")),
                          "b0": b0, "b0_rules": rules, "mask": mask}
    return data


def _scen_counts(ids, scen_of):
    out: dict[str, int] = {}
    for r in ids:
        out[scen_of[r]] = out.get(scen_of[r], 0) + 1
    return dict(sorted(out.items()))


def evaluate(ids, data, scen_of, model, iso, theta) -> tuple[dict, dict]:
    records: dict[str, list[dict]] = {"B0": [], "M1": []}
    ys, ps = [], []
    for r in ids:
        d = data[r]
        d["p"] = iso.predict(model.predict_proba(d["X"])[:, 1])
        d["m1"] = m1_firing(d["p"], theta)
        for meth, firing, pred in (("B0", d["b0"], d["b0"]), ("M1", d["m1"], d["p"] > theta)):
            records[meth].append({"run_id": r, "scenario": scen_of[r], "t_fail": d["t_fail"],
                                  "summary": summarize_run(d["t"], firing, d["y"], d["t_fail"]),
                                  "counts": window_counts(pred, d["y"])})
        ys.append(d["y"])
        ps.append(d["p"])
    agg = {}
    for meth, recs in records.items():
        a = aggregate(recs)
        a["czulosc_zdarzeniowa_ci95"] = exact_proportion_ci(a["wykryte_awarie"], a["liczba_awarii"])
        hours = a["godziny_bez_zblizajacej_sie_awarii"]
        a["fa_24h_ci95"] = exact_rate_ci_per_24h(a["fa"], hours) if hours > 0 else None
        agg[meth] = a
    y_all = np.concatenate(ys)
    agg["M1"]["pr_auc"] = float(average_precision_score(y_all, np.concatenate(ps))) if y_all.any() else None
    return agg, records


def nfr06_criteria(agg: dict) -> dict:
    """Kryteria NFR-06 dla M1 (dok. 08, §8): wartość, cel, czy spełnione."""
    nfr, m1, b0 = C.NFR06, agg["M1"], agg["B0"]
    gain_s = m1["mediana_wyprzedzenia_s"] - b0["mediana_wyprzedzenia_s"]
    crit = {
        "czulosc_zdarzeniowa": (m1["czulosc_zdarzeniowa"], f">= {nfr['czulosc_zdarzeniowa_min']}",
                                m1["czulosc_zdarzeniowa"] >= nfr["czulosc_zdarzeniowa_min"]),
        "mediana_wyprzedzenia_s": (m1["mediana_wyprzedzenia_s"], f">= {nfr['mediana_wyprzedzenia_min_s']}",
                                   m1["mediana_wyprzedzenia_s"] >= nfr["mediana_wyprzedzenia_min_s"]),
        "przewaga_nad_B0_s": (gain_s, f">= {nfr['przewaga_nad_B0_min_s']}", gain_s >= nfr["przewaga_nad_B0_min_s"]),
        "fa_24h": (m1["fa_24h"], f"<= {nfr['fa_24h_max']}", m1["fa_24h"] <= nfr["fa_24h_max"]),
        "precyzja_okien": (m1["precyzja_okien"], f">= {nfr['precyzja_okien_min']}",
                           m1["precyzja_okien"] >= nfr["precyzja_okien_min"]),
    }
    return {k: {"wartosc": v[0], "cel": v[1], "spelnione": bool(v[2])} for k, v in crit.items()}


def run_rows(records: dict[str, list[dict]], data: dict) -> list[dict]:
    """Wyniki poszczególnych przebiegów testowych (wejście także dla wykresów z report.py)."""
    return [{"metoda": meth, "przebieg": rec["run_id"], "scenariusz": rec["scenario"], "t_fail_s": rec["t_fail"],
             "start_scenariusza_s": data[rec["run_id"]]["run"].log.get("start_scenariusza_s"),
             "wykryta": rec["summary"]["detected"], "wyprzedzenie_s": rec["summary"]["lead_s"],
             "pierwszy_alert_s": rec["summary"]["first_alert_s"], "falszywe_alarmy": rec["summary"]["n_false"]}
            for meth, recs in records.items() for rec in recs]


def save_risk_csv(out: Path, run_id: str, d: dict) -> None:
    with (out / f"ryzyko-{run_id}.csv").open("w", newline="\n") as f:
        np.savetxt(f, np.column_stack([d["t"], d["y"], d["p"], d["m1"], d["b0"]]),
                   delimiter=",", header="t_s,y,ryzyko_M1,alert_M1,alert_B0", comments="", fmt="%.4f")


def run_training(runs_root: list[Path], out_model: Path, out_evidence: Path, seed: int = C.SEED) -> dict:
    t_start = time.perf_counter()
    run_dirs = [d for root in runs_root for d in find_runs(root) if (d / "dane.json").exists()]
    runs = [load_run(d) for d in run_dirs]
    runs = [r for r in runs if r.scenario in ("S1", "S7")]
    # S1 z fazą normalną krótszą niż najdłuższe okno cech (15 min): okna przed awarią miałyby niepełną
    # historię, a model uczyłby się „początek przebiegu = awaria” (pierwszy przebieg kampanii 11.12.2026)
    short = [r.run_id for r in runs if r.scenario == "S1" and (r.log.get("start_scenariusza_s") or 0) < C.LOOKBACK_S]
    if short:
        log.info("Pominięte (faza normalna S1 < %d s): %s", C.LOOKBACK_S, short)
        runs = [r for r in runs if r.run_id not in set(short)]
    if len({r.scenario for r in runs}) < 2 or sum(r.scenario == "S1" for r in runs) < 4:
        counts = _scen_counts([r.run_id for r in runs], {r.run_id: r.scenario for r in runs})
        raise RuntimeError(f"za mało przebiegów do treningu (potrzeba >= 4 × S1 i S7): {counts}")
    scen_of = {r.run_id: r.scenario for r in runs}
    ids = sorted(scen_of)
    data = prepare(runs)
    s1_no_fail = [r for r in ids if scen_of[r] == "S1" and data[r]["t_fail"] is None]
    s7_fail = [r for r in ids if scen_of[r] == "S7" and data[r]["t_fail"] is not None]
    log.info("Przebiegi: %s; S1 bez awarii wg sond: %s; S7 z awarią wg sond: %s",
             _scen_counts(ids, scen_of), s1_no_fail, s7_fail)
    n_win = sum(len(d["y"]) for d in data.values())
    n_pos = int(sum(d["y"].sum() for d in data.values()))
    n_w0 = int(sum((d["w"] == 0).sum() for d in data.values()))
    log.info("Okna oceniane: %d, z etykietą 1: %d (%.1f%%), w tym sprzed wstrzyknięcia (waga 0 w uczeniu): %d; "
             "cechy: %d", n_win, n_pos, 100 * n_pos / n_win, n_w0, len(feature_names()))

    test_ids = stratified_pick(ids, scen_of, C.TEST_FRACTION, np.random.default_rng([seed, 0]))
    dev_ids = [r for r in ids if r not in set(test_ids)]
    log.info("Podział według przebiegów: test %s %s; dev %s", _scen_counts(test_ids, scen_of), test_ids,
             _scen_counts(dev_ids, scen_of))

    table, _folds, grid, best = cross_validate(data, dev_ids, scen_of, seed)
    iso = calibrate(best["oof"], table.y, table.w)
    p_dev = iso.predict(best["oof"])
    theta_row, _ = select_theta({r: p_dev[table.slices[r]] for r in dev_ids}, data)
    theta = float(theta_row["theta"])
    log.info("M1: najlepsze %s, PR-AUC OOF %.3f; θ = %.2f (F1 walidacji %.3f, FA/24 h %.2f)",
             best["params"], best["pr_auc_oof"], theta, theta_row["f1"], theta_row["fa_24h"])

    es_ids = stratified_pick(dev_ids, scen_of, C.ES_FRACTION, np.random.default_rng([seed, 200]))
    fit_ids = [r for r in dev_ids if r not in set(es_ids)]
    model = fit_hgb(best["params"], table.X[table.rows(fit_ids)], table.y[table.rows(fit_ids)],
                    table.X[table.rows(es_ids)], table.y[table.rows(es_ids)], seed,
                    table.w[table.rows(fit_ids)], table.w[table.rows(es_ids)])

    agg, records = evaluate(test_ids, data, scen_of, model, iso, theta)
    for meth in ("B0", "M1"):
        a = agg[meth]
        log.info("TEST %s: czułość zdarzeniowa %d/%d, mediana wyprzedzenia %.1f min, FA %d (%.2f h bez awarii), "
                 "precyzja okien %.3f", meth, a["wykryte_awarie"], a["liczba_awarii"],
                 a["mediana_wyprzedzenia_s"] / 60 if a["wykryte_awarie"] else float("nan"), a["fa"],
                 a["godziny_bez_zblizajacej_sie_awarii"], a["precyzja_okien"])

    # czas jednej oceny (cechy z 15 min historii + predict_proba), CPU
    one = data[test_ids[0]]["run"].metrics
    tail = {m: v[-61:] for m, v in one.items()}
    t0 = time.perf_counter()
    for _ in range(C.INFERENCE_REPEATS):
        iso.predict(model.predict_proba(compute_features(tail)[-1:])[:, 1])
    infer_ms = (time.perf_counter() - t0) / C.INFERENCE_REPEATS * 1000

    # ---------------------------------------------------------------- artefakty
    trained_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    model_version = "lab-" + trained_at[:10].replace("-", "") + "." + trained_at[11:16].replace(":", "")
    out_model.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "calibrator": iso, "theta": theta, "features": feature_names(),
                 "signals": {m: METRICS[m][0] for m in METRIC_IDS}, "version": model_version},
                out_model / MODEL_FILE)
    sha = file_sha256(out_model / MODEL_FILE)
    card = {
        "nazwa": "feniks-failure-risk", "wersja": model_version, "data_treningu": trained_at,
        "przeznaczenie": "wczesne ostrzeganie o niedostępności ośrodka Edge w horyzoncie 10 min "
                         "w laboratoryjnym środowisku FENIKS (alert doradczy AL-11)",
        "poza_zakresem": "automatyczne decyzje bez człowieka; inne systemy i produkcja bez ponownego treningu; "
                         "awarie nagłe (S5) i logiczne (S6)",
        "algorytm": "HistGradientBoostingClassifier (scikit-learn) + kalibracja izotoniczna",
        "hiperparametry": best["params"], "iteracje": int(model.n_iter_),
        "theta": theta, "horyzont_s": C.HORIZON_S, "krok_s": C.STEP_S,
        "dane": {"zrodlo": "przebiegi laboratoryjne (chaos/chaos.py S1, S7) — eksport z Prometheusa",
                 "przebiegi": _scen_counts(ids, scen_of), "dev": dev_ids, "test": test_ids,
                 "okna": n_win, "okna_y1": n_pos},
        "sygnaly": {m: METRICS[m][0] for m in METRIC_IDS}, "liczba_cech": len(feature_names()),
        "wyniki_test": {"B0": agg["B0"], "M1": agg["M1"]},
        "walidacja": {"pr_auc_oof": best["pr_auc_oof"], "prog": theta_row},
        "kryteria_nfr06": nfr06_criteria(agg),
        "czas_oceny_ms": infer_ms,
        "integralnosc": {"plik": MODEL_FILE, "sha256": sha},
        "srodowisko": {"python": platform.python_version(), "scikit-learn": version("scikit-learn"),
                       "numpy": version("numpy")},
        "ograniczenia": [
            "mała liczba przebiegów laboratoryjnych (M4) — szerokie przedziały ufności",
            "jeden typ awarii narastającej (S1); S2–S4 poza zakresem (ADR-012)",
            "czas degradacji skrócony do 5–12 min (kampania w jednym dniu)",
            "mało godzin ruchu bez awarii w teście — ocena końcowa fałszywych alarmów (AI-03): docs/08, rozdział 10.1",
        ],
        "wlasciciel": "AI/Monitoring",
    }
    (out_model / CARD_FILE).write_text(json.dumps(card, ensure_ascii=False, indent=2, default=float) + "\n")

    out_evidence.mkdir(parents=True, exist_ok=True)
    metrics = {"karta": card, "przebiegi_testowe": run_rows(records, data), "siatka": [
        {"params": g["params"], "pr_auc_oof": g["pr_auc_oof"]} for g in grid],
        "czas_s": time.perf_counter() - t_start}
    (out_evidence / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2, default=float) + "\n")
    for d in test_ids:
        save_risk_csv(out_evidence, d, data[d])
    return {"card": card, "data": data, "test_ids": test_ids, "records": records}
