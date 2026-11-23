#!/usr/bin/env python3
"""PoC-3 (FENIKS, temat 07): wczesne ostrzeganie na danych syntetycznych — B0 kontra M1.

Uruchomienie z katalogu poc/poc3-ai:
    .venv/bin/python run_poc3.py           # pełny przebieg (ziarno 42) -> evidence/poc/PoC-3/
    .venv/bin/python run_poc3.py --quick   # szybki test kodu (20 przebiegów, ziarno 7) -> _quick/
"""

from __future__ import annotations

import argparse
import logging
import platform
import sys
import time
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score

from poc3 import config as C
from poc3.evaluation import (aggregate, attribute_false_episode, bootstrap, exact_proportion_ci,
                             exact_rate_ci_per_24h, hours_to_confirm_rate, summarize_run, window_counts)
from poc3.features import compute_features, feature_group, feature_names, label_run
from poc3.generator import METRIC_IDS, METRICS, generate_dataset
from poc3.methods import (b0_firing, calibrate, cross_validate, fit_hgb, m1_firing, param_grid,
                          select_theta, stratified_pick)
from poc3.plot import plot_s1_run
from poc3.report import f, fmin, write_json, write_sha256sums, write_wyniki

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PLOT_FILE = "wykres-s1.png"
log = logging.getLogger("poc3")

# Jawny zapis tego, jak powstał wynik (trafia do wyniki.md i metrics.json).
WORK_LOG = [
    "Parametry generatora, cech, metod i ewaluacji ustalono przed treningiem jakiegokolwiek modelu, "
    "na podstawie dok. 07, 08 i 13.",
    "Przed pierwszym uruchomieniem sprawdzono wyłącznie dane (zakresy sygnałów, czasy degradacji, odsetek "
    "etykiet, brak awarii w przebiegach normalnych) i poprawiono jedną niespójność generatora: wiek archiwizacji "
    "zerował się mimo nieudanych prób archiwizacji przy drganiach WAN. Wyników B0 i M1 wtedy nie oglądano.",
    "Kod testowano trybem `--quick` (20 przebiegów, inne ziarno: 7), który nie używa danych z ziarna 42.",
    "Hiperparametry i próg θ wybrano wyłącznie na walidacji (dev); zbiór testowy posłużył tylko do końcowej "
    "ewaluacji i diagnostyki.",
    "Pierwsze pełne uruchomienie z ziarnem 42 dało wynik z tego raportu. Po nim zmieniono wyłącznie raportowanie: "
    "dodano dokładne przedziały ufności dla czułości zdarzeniowej i fałszywych alarmów (bootstrap dawał przedziały "
    "zerowej szerokości przy 18/18 wykryciach i 0 alarmach), przyczyny fałszywych alarmów na walidacji, uwagę "
    "o identycznych parach kombinacji siatki i poprawki tekstu. Generator, cechy, model, próg θ i wartości metryk "
    "się nie zmieniły.",
    "Pliki w tym katalogu pochodzą z uruchomienia w świeżym środowisku (nowy `.venv` z `requirements.txt`). "
    "Metryki są identyczne jak w pierwszym uruchomieniu, a kolejne uruchomienia dały identyczną sekcję `wyniki` "
    "w `metrics.json` (poza tą listą) i identyczny bajtowo wykres.",
]


def setup_logging(path: Path) -> list[logging.Handler]:
    log.setLevel(logging.INFO)
    log.propagate = False
    fmt = logging.Formatter("%(asctime)s  %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout),
                                       logging.FileHandler(path, mode="w", encoding="utf-8")]
    for h in handlers:
        h.setFormatter(fmt)
        log.addHandler(h)
    return handlers


def _count(ids: list[str], scen_of: dict[str, str]) -> dict[str, int]:
    return {s: sum(scen_of[r] == s for r in ids) for s in ("S1", "S2", "NORMAL")}


def main() -> int:
    ap = argparse.ArgumentParser(description="PoC-3 FENIKS: B0 kontra M1 na danych syntetycznych")
    ap.add_argument("--quick", action="store_true",
                    help="szybki test kodu: 20 przebiegów, mała siatka, ziarno 7; wyniki do _quick/")
    ap.add_argument("--seed", type=int, default=None, help="ziarno (domyślnie 42; w --quick 7)")
    ap.add_argument("--out", type=Path, default=None, help="katalog wyników (domyślnie evidence/poc/PoC-3)")
    args = ap.parse_args()

    if args.quick:
        C.N_RUNS = {"S1": 6, "S2": 6, "NORMAL": 8}
        C.HGB_GRID = {"learning_rate": [0.1], "max_depth": [3], "max_leaf_nodes": [15],
                      "l2_regularization": [0.0, 1.0]}
        C.BOOTSTRAP_N = 200
        C.INFERENCE_REPEATS = 20
    seed = args.seed if args.seed is not None else (7 if args.quick else C.SEED)
    out = (args.out or (HERE / "_quick" if args.quick else ROOT / "evidence" / "poc" / "PoC-3")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    handlers = setup_logging(out / "run.log")
    out_rel = out.relative_to(ROOT) if out.is_relative_to(ROOT) else out.name
    started = datetime.now(timezone.utc).astimezone()
    t_all = time.perf_counter()
    stage_s: dict[str, float] = {}

    log.info("PoC-3 FENIKS — wczesne ostrzeganie na danych syntetycznych: B0 (progi) kontra M1 (HistGradientBoosting)")
    log.info("Ziarno %d; przebiegi %s; H = %d min; krok %d s; wyniki -> %s",
             seed, C.N_RUNS, C.HORIZON_S // 60, C.STEP_S, out_rel)

    # ---------------------------------------------------------------- 1. generacja
    t0 = time.perf_counter()
    runs = generate_dataset(seed)
    scen_of = {r.run_id: r.scenario for r in runs}
    ids = [r.run_id for r in runs]
    s7: dict[str, int] = {}
    for r in runs:
        for e in r.log["zdarzenia_s7"]:
            k = e["typ"] if e["typ"] != "drgania_lacza" else f"drgania_lacza_{e['lacze']}"
            s7[k] = s7.get(k, 0) + 1
    s7 = dict(sorted(s7.items()))
    stage_s["generacja"] = time.perf_counter() - t0
    log.info("[1/8] Generacja: %d przebiegów %s, %d zdarzeń S7 (%.1f s)",
             len(runs), _count(ids, scen_of), sum(s7.values()), stage_s["generacja"])

    # ---------------------------------------------------------------- 2. etykiety, cechy, B0
    t0 = time.perf_counter()
    names = feature_names()
    data: dict[str, dict] = {}
    for r in runs:
        t_fail, y, mask = label_run(r)
        X = compute_features(r.metrics)
        b0, rules = b0_firing({m: r.metrics[m][mask] for m in METRIC_IDS})
        data[r.run_id] = {"run": r, "t_fail": t_fail, "t": r.t_step[mask], "y": y[mask], "X": X[mask],
                          "b0": b0, "b0_rules": rules}
    no_fail = [r for r in ids if scen_of[r] != "NORMAL" and data[r]["t_fail"] is None]
    if no_fail:
        raise RuntimeError(f"Przebiegi z awarią bez T_fail wyznaczonego z sond: {no_fail}")
    normal_fail = [r for r in ids if scen_of[r] == "NORMAL" and data[r]["t_fail"] is not None]
    n_win = sum(len(d["y"]) for d in data.values())
    n_pos = int(sum(int(d["y"].sum()) for d in data.values()))
    deg = {s: np.array([(data[r]["t_fail"] - data[r]["run"].log["start_scenariusza_s"]) / 60.0
                        for r in ids if scen_of[r] == s]) for s in ("S1", "S2")}
    tdiff = [data[r]["t_fail"] - data[r]["run"].log["awaria_fizyczna_s"] for r in ids if scen_of[r] != "NORMAL"]
    stage_s["etykiety_cechy"] = time.perf_counter() - t0
    log.info("[2/8] Etykiety (T_fail z sond, H = 10 min) i cechy: %d okien ocenianych, %d z etykietą 1 (%.1f%%), "
             "%d cech (%.1f s)", n_win, n_pos, 100.0 * n_pos / n_win, len(names), stage_s["etykiety_cechy"])
    log.info("      degradacja do T_fail: S1 %.1f–%.1f min, S2 %.1f–%.1f min; T_fail z sond vs log wstrzyknięć: "
             "%+.0f…%+.0f s; przebiegi normalne z awarią wg sond: %d", deg["S1"].min(), deg["S1"].max(),
             deg["S2"].min(), deg["S2"].max(), min(tdiff), max(tdiff), len(normal_fail))

    # ---------------------------------------------------------------- 3. podział według przebiegów
    test_ids = stratified_pick(ids, scen_of, C.TEST_FRACTION, np.random.default_rng([seed, 0]))
    test_set = set(test_ids)
    dev_ids = [r for r in ids if r not in test_set]
    log.info("[3/8] Podział według przebiegów (przed treningiem): test %d %s, dev %d %s",
             len(test_ids), _count(test_ids, scen_of), len(dev_ids), _count(dev_ids, scen_of))
    log.info("      test: %s", ", ".join(test_ids))

    # ---------------------------------------------------------------- 4. walidacja M1
    t0 = time.perf_counter()
    log.info("[4/8] M1: siatka %d kombinacji × GroupKFold (k = %d) według przebiegów na zbiorze dev",
             len(param_grid()), C.N_FOLDS)
    table, folds, grid, best = cross_validate(data, dev_ids, scen_of, seed)
    iso = calibrate(best["oof"], table.y)
    p_dev = iso.predict(best["oof"])
    theta_row, theta_rows = select_theta({r: p_dev[table.slices[r]] for r in dev_ids}, data)
    theta = theta_row["theta"]
    stage_s["walidacja"] = time.perf_counter() - t0
    log.info("      najlepsze: %s, PR-AUC (OOF) = %.4f; po kalibracji izotonicznej %.4f",
             best["params"], best["pr_auc_oof"], average_precision_score(table.y, p_dev))
    log.info("      próg θ = %.2f (maks. F1 przy ≤ %.0f FA/24 h): F1 = %.3f, precyzja = %.3f, czułość = %.3f, "
             "FA = %.2f/24 h (%d epiz.), czułość zdarzeniowa = %s, mediana wyprzedzenia = %s (%.1f s)",
             theta, C.FA_LIMIT_PER_24H, theta_row["f1"], theta_row["precyzja"], theta_row["czulosc"],
             theta_row["fa_24h"], theta_row["fa"], f(theta_row["czulosc_zdarzeniowa"]),
             fmin(theta_row["mediana_wyprzedzenia_s"]), stage_s["walidacja"])

    # ---------------------------------------------------------------- 5. model końcowy
    es_ids = stratified_pick(dev_ids, scen_of, C.ES_FRACTION, np.random.default_rng([seed, 200]))
    es_set = set(es_ids)
    fit_ids = [r for r in dev_ids if r not in es_set]
    fr, er = table.rows(fit_ids), table.rows(es_ids)
    model = fit_hgb(best["params"], table.X[fr], table.y[fr], table.X[er], table.y[er], seed)
    log.info("[5/8] Model końcowy: trening na %d przebiegach dev, early stopping na %d przebiegach -> %d iteracji",
             len(fit_ids), len(es_ids), model.n_iter_)

    # ---------------------------------------------------------------- 6. test (jedno użycie)
    t0 = time.perf_counter()
    records: dict[str, list[dict]] = {"B0": [], "M1": []}
    pr_arrays = []
    for r in test_ids:
        d = data[r]
        d["raw"] = model.predict_proba(d["X"])[:, 1]
        d["p"] = iso.predict(d["raw"])
        d["m1"] = m1_firing(d["p"], theta)
        for meth, firing, pred in (("B0", d["b0"], d["b0"]), ("M1", d["m1"], d["p"] > theta)):
            records[meth].append({"run_id": r, "scenario": scen_of[r], "t_fail": d["t_fail"],
                                  "summary": summarize_run(d["t"], firing, d["y"], d["t_fail"]),
                                  "counts": window_counts(pred, d["y"])})
        pr_arrays.append((d["y"], d["p"]))
    agg = {}
    for meth, recs in records.items():
        agg[meth] = {"ogolem": aggregate(recs)}
        for s in ("S1", "S2", "NORMAL"):
            agg[meth][s] = aggregate([x for x in recs if x["scenario"] == s])
    y_te = np.concatenate([data[r]["y"] for r in test_ids])
    pr_auc = float(average_precision_score(y_te, np.concatenate([data[r]["p"] for r in test_ids])))
    pr_auc_raw = float(average_precision_score(y_te, np.concatenate([data[r]["raw"] for r in test_ids])))
    bs = bootstrap(records, [scen_of[r] for r in test_ids], C.BOOTSTRAP_N, np.random.default_rng([seed, 3]),
                   pr_arrays)
    stage_s["test_bootstrap"] = time.perf_counter() - t0
    b0o, m1o = agg["B0"]["ogolem"], agg["M1"]["ogolem"]
    # przedziały dokładne tam, gdzie bootstrap degeneruje się na brzegu (np. 18/18, 0 alarmów)
    exact = {meth: {"czulosc_zdarzeniowa": exact_proportion_ci(o["wykryte_awarie"], o["liczba_awarii"]),
                    "fa_24h": exact_rate_ci_per_24h(o["fa"], o["godziny_bez_zblizajacej_sie_awarii"])}
             for meth, o in (("B0", b0o), ("M1", m1o))}
    hours_needed = hours_to_confirm_rate(C.FA_LIMIT_PER_24H)
    log.info("[6/8] Test (%d przebiegów, bootstrap %d losowań, %.1f s):", len(test_ids), C.BOOTSTRAP_N,
             stage_s["test_bootstrap"])
    log.info("      %-34s %-16s %-16s", "metryka", "B0", "M1")
    log.info("      %-34s %-16s %-16s", "czułość zdarzeniowa (S1+S2)",
             f"{f(b0o['czulosc_zdarzeniowa'])} ({b0o['wykryte_awarie']}/{b0o['liczba_awarii']})",
             f"{f(m1o['czulosc_zdarzeniowa'])} ({m1o['wykryte_awarie']}/{m1o['liczba_awarii']})")
    for label, key in (("mediana wyprzedzenia", "mediana_wyprzedzenia_s"),
                       ("25. percentyl wyprzedzenia", "p25_wyprzedzenia_s"),
                       ("mediana obcięta do H (wrażliwość)", "mediana_wyprzedzenia_obcieta_do_H_s")):
        log.info("      %-34s %-16s %-16s", label, fmin(b0o[key]), fmin(m1o[key]))
    log.info("      %-34s %-16s %-16s", "wykrycia z wyprzedzeniem > H",
             f"{b0o['wykryte_z_wyprzedzeniem_ponad_H']}/{b0o['wykryte_awarie']}",
             f"{m1o['wykryte_z_wyprzedzeniem_ponad_H']}/{m1o['wykryte_awarie']}")
    log.info("      %-34s %-16s %-16s", "fałszywe alarmy / 24 h",
             f"{f(b0o['fa_24h'], 2)} ({b0o['fa']} epiz.)", f"{f(m1o['fa_24h'], 2)} ({m1o['fa']} epiz.)")
    for label, key in (("precyzja okien", "precyzja_okien"), ("czułość okien", "czulosc_okien"),
                       ("F1 okien", "f1_okien")):
        log.info("      %-34s %-16s %-16s", label, f(b0o[key], 3), f(m1o[key], 3))
    log.info("      %-34s %-16s %-16s", "PR-AUC okien", "n/d", f(pr_auc, 3))
    for label, key, nd in (("czułość zdarz. — 95% CI dokładny", "czulosc_zdarzeniowa", 2),
                           ("FA/24 h — 95% CI dokładny", "fa_24h", 1)):
        log.info("      %-34s %-16s %-16s", label, "–".join(f(v, nd) for v in exact["B0"][key]),
                 "–".join(f(v, nd) for v in exact["M1"][key]))
    log.info("      czas bez zbliżającej się awarii: %.1f h (w tym przebiegi normalne %.1f h)",
             b0o["godziny_bez_zblizajacej_sie_awarii"], agg["B0"]["NORMAL"]["godziny_bez_zblizajacej_sie_awarii"])
    for s in ("S1", "S2"):
        log.info("      %s: B0 %d/%d, mediana %s | M1 %d/%d, mediana %s", s, agg["B0"][s]["wykryte_awarie"],
                 agg["B0"][s]["liczba_awarii"], fmin(agg["B0"][s]["mediana_wyprzedzenia_s"]),
                 agg["M1"][s]["wykryte_awarie"], agg["M1"][s]["liczba_awarii"],
                 fmin(agg["M1"][s]["mediana_wyprzedzenia_s"]))

    # ---------------------------------------------------------------- 7. diagnostyka
    t0 = time.perf_counter()
    fa_src: dict[str, dict[str, int]] = {}
    per_run: dict[str, list[dict]] = {}
    for meth, recs in records.items():
        cnt: dict[str, int] = {}
        per_run[meth] = []
        for x in recs:
            fa_list = []
            for s, e in x["summary"]["false_episodes"]:
                cause = attribute_false_episode(s, e, data[x["run_id"]]["run"].log)
                cnt[cause] = cnt.get(cause, 0) + 1
                fa_list.append({"start_s": s, "koniec_s": e, "przyczyna": cause})
            per_run[meth].append({"przebieg": x["run_id"], "scenariusz": x["scenario"], "T_fail_s": x["t_fail"],
                                  "wykryta": x["summary"]["detected"],
                                  "pierwszy_trafny_alert_s": x["summary"]["first_alert_s"],
                                  "wyprzedzenie_s": x["summary"]["lead_s"], "falszywe_alarmy": fa_list})
        fa_src[meth] = dict(sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])))
    # fałszywe alarmy na walidacji (dev): B0 nie ma nic do strojenia; M1 — przewidywania out-of-fold przy θ
    # (θ dobrano na tych danych z limitem FA, więc liczba dla M1 jest z założenia ≤ limitu)
    dev_fa: dict[str, dict[str, int]] = {"B0": {}, "M1": {}}
    dev_y0_h = 0.0
    for r in dev_ids:
        d = data[r]
        for meth, firing in (("B0", d["b0"]), ("M1", m1_firing(p_dev[table.slices[r]], theta))):
            for s0, e0 in summarize_run(d["t"], firing, d["y"], d["t_fail"])["false_episodes"]:
                cause = attribute_false_episode(s0, e0, d["run"].log)
                dev_fa[meth][cause] = dev_fa[meth].get(cause, 0) + 1
        dev_y0_h += float((d["y"] == 0).sum()) * C.STEP_S / 3600.0
    dev_fa_summary: dict = {meth: {"liczba": sum(c.values()), "na_24h": sum(c.values()) / dev_y0_h * 24.0,
                                   "przyczyny": dict(sorted(c.items(), key=lambda kv: (-kv[1], kv[0])))}
                            for meth, c in dev_fa.items()}
    dev_fa_summary["godziny_y0"] = dev_y0_h
    rules_first: dict[str, dict[str, int]] = {}
    for s in ("S1", "S2"):
        cnt = {}
        for x in records["B0"]:
            if x["scenario"] != s or not x["summary"]["detected"]:
                continue
            d = data[x["run_id"]]
            j = int(np.searchsorted(d["t"], x["summary"]["first_alert_s"]))
            for rule, arr in d["b0_rules"].items():
                if arr[j]:
                    cnt[rule] = cnt.get(rule, 0) + 1
        rules_first[s] = dict(sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])))
    # ważność grup cech (permutacja wszystkich cech jednej metryki naraz), na teście, bez wpływu na model
    X_te = np.vstack([data[r]["X"] for r in test_ids])
    base_ap = average_precision_score(y_te, model.predict_proba(X_te)[:, 1])
    groups: dict[str, list[int]] = {}
    for j, n in enumerate(names):
        groups.setdefault(feature_group(n), []).append(j)
    rng_imp = np.random.default_rng([seed, 4])
    importance = []
    for g, cols in groups.items():
        drops = []
        for _ in range(C.PERMUTATION_REPEATS):
            perm = rng_imp.permutation(len(y_te))
            Xp = X_te.copy()
            Xp[:, cols] = X_te[perm][:, cols]
            drops.append(base_ap - average_precision_score(y_te, model.predict_proba(Xp)[:, 1]))
        importance.append({"grupa": g, "spadek_pr_auc": float(np.mean(drops)), "odchylenie": float(np.std(drops))})
    importance.sort(key=lambda r: -r["spadek_pr_auc"])

    # wybór przebiegu do wykresu: typowy (mediana wyprzedzenia M1), nie najlepszy
    rec_by = {meth: {x["run_id"]: x["summary"] for x in recs} for meth, recs in records.items()}
    s1_test = [r for r in test_ids if scen_of[r] == "S1"]
    both = [r for r in s1_test if rec_by["B0"][r]["detected"] and rec_by["M1"][r]["detected"]]
    cands = both or s1_test
    leads = [rec_by["M1"][r]["lead_s"] for r in cands if rec_by["M1"][r]["lead_s"] is not None]
    med = float(np.median(leads)) if leads else 0.0
    chosen = min(cands, key=lambda r: (abs((rec_by["M1"][r]["lead_s"] or -1e9) - med), r))
    rule_txt = ("wybrany regułą: spośród testowych przebiegów S1, w których alarmowały obie metody, ten "
                "o wyprzedzeniu M1 najbliższym medianie w tej grupie (przebieg typowy, nie najlepszy)." if both else
                "wybrany regułą: testowy przebieg S1 o wyprzedzeniu M1 najbliższym medianie (żaden przebieg S1 "
                "nie miał alertów obu metod).")
    dch = data[chosen]
    plot_s1_run(out / PLOT_FILE, dch["run"], dch["t_fail"], dch["t"], dch["p"], theta,
                rec_by["B0"][chosen]["first_alert_s"], rec_by["M1"][chosen]["first_alert_s"], seed)

    # czas inferencji jednej oceny + kontrola, że cechy liczą się z samej 15-minutowej historii
    run_c = dch["run"]
    j_last = int(np.searchsorted(run_c.t_step, dch["t"][-1]))
    hist = {m: run_c.metrics[m][j_last - 59: j_last + 1] for m in METRIC_IDS}
    causal_ok = bool(np.allclose(compute_features(hist)[-1], dch["X"][-1], rtol=1e-9, atol=1e-12, equal_nan=True))
    times = []
    for _ in range(C.INFERENCE_REPEATS):
        t1 = time.perf_counter()
        iso.predict(model.predict_proba(compute_features(hist)[-1:])[:, 1])
        times.append((time.perf_counter() - t1) * 1000.0)
    inf_ms = {"mediana": float(np.median(times)), "p95": float(np.percentile(times, 95)),
              "powtorzenia": C.INFERENCE_REPEATS}
    stage_s["diagnostyka_wykres"] = time.perf_counter() - t0
    log.info("[7/8] Diagnostyka: źródła FA na teście — B0 %s; M1 %s", fa_src["B0"] or "brak", fa_src["M1"] or "brak")
    log.info("      FA na walidacji (dev, %.1f h): B0 %d %s; M1 (OOF, θ) %d %s", dev_y0_h,
             dev_fa_summary["B0"]["liczba"], dev_fa_summary["B0"]["przyczyny"] or "",
             dev_fa_summary["M1"]["liczba"], dev_fa_summary["M1"]["przyczyny"] or "")
    log.info("      B0 — reguła przy pierwszym trafnym alercie: S1 %s; S2 %s", rules_first["S1"], rules_first["S2"])
    log.info("      ważność grup cech (spadek PR-AUC): %s",
             ", ".join(f"{g['grupa']} {g['spadek_pr_auc']:.3f}" for g in importance[:6]))
    log.info("      czas jednej oceny ryzyka: mediana %.1f ms, p95 %.1f ms; cechy z 15 min historii zgodne: %s",
             inf_ms["mediana"], inf_ms["p95"], "tak" if causal_ok else "NIE")
    log.info("      wykres: %s (przebieg %s)", PLOT_FILE, chosen)

    # ---------------------------------------------------------------- 8. kryteria i raport
    mb, mm = b0o["mediana_wyprzedzenia_s"], m1o["mediana_wyprzedzenia_s"]
    diff = mm - mb
    lead_better = bool(not np.isnan(mm) and (np.isnan(mb) or mm > mb))
    fa_ok = bool(m1o["fa_24h"] <= max(b0o["fa_24h"], C.FA_LIMIT_PER_24H))
    crit = {"potok_dziala": True, "m1_wieksze_wyprzedzenie": lead_better, "porownywalne_fa": fa_ok,
            "roznica_median_s": diff, "spelnione": bool(lead_better and fa_ok),
            "operacjonalizacja": "M1: mediana wyprzedzenia > B0 oraz FA/24 h M1 <= max(FA/24 h B0; 2)"}
    ci_rec, ci_fa = exact["M1"]["czulosc_zdarzeniowa"], exact["M1"]["fa_24h"]
    nfr = [
        {"kryterium": "czułość zdarzeniowa ≥ 0,8",
         "wartosc": f"{f(m1o['czulosc_zdarzeniowa'])} (95% CI {f(ci_rec[0])}–{f(ci_rec[1])})",
         "spelnione": bool(m1o["czulosc_zdarzeniowa"] >= C.NFR06["czulosc_zdarzeniowa_min"])},
        {"kryterium": "mediana wyprzedzenia ≥ 5 min", "wartosc": fmin(mm),
         "spelnione": bool(mm >= C.NFR06["mediana_wyprzedzenia_min_s"])},
        {"kryterium": "mediana wyprzedzenia o ≥ 2 min lepsza niż B0", "wartosc": f"różnica {fmin(diff)}",
         "spelnione": bool(diff >= C.NFR06["przewaga_nad_B0_min_s"])},
        {"kryterium": "≤ 2 fałszywe alarmy na 24 h",
         "wartosc": f"{f(m1o['fa_24h'], 1)} (95% CI {f(ci_fa[0], 1)}–{f(ci_fa[1], 1)})",
         "spelnione": bool(m1o["fa_24h"] <= C.NFR06["fa_24h_max"])},
        {"kryterium": "precyzja okien ≥ 0,7", "wartosc": f(m1o["precyzja_okien"]),
         "spelnione": bool(m1o["precyzja_okien"] >= C.NFR06["precyzja_okien_min"])},
    ]
    res = {
        "poc": "PoC-3",
        "opis": "Wczesne ostrzeganie na danych syntetycznych: B0 (reguły progowe) kontra M1 (HistGradientBoosting)",
        "ziarno": seed,
        "parametry": {k: getattr(C, k) for k in (
            "TICK_S", "STEP_S", "WARMUP_S", "HORIZON_S", "N_RUNS", "TEST_FRACTION", "N_FOLDS", "ES_FRACTION",
            "NORMAL_RUN_S", "SCENARIO_START_S", "DEGRADATION_S", "POST_FAILURE_S", "FAIL_CONSECUTIVE_PROBES",
            "WAL_VOLUME_BYTES", "MEM_LIMIT_BYTES", "S7_EVENTS_PER_40MIN", "B0_P95_S", "B0_P95_FOR_S",
            "B0_5XX_RATIO", "B0_5XX_FOR_S", "B0_WAL_FREE_FRAC", "B0_MEM_FRAC", "M1_FOR_S",
            "EPISODE_MERGE_GAP_S", "FA_LIMIT_PER_24H", "HGB_FIXED", "HGB_GRID", "BOOTSTRAP_N",
            "PERMUTATION_REPEATS")},
        "metryki_zrodlowe": {mid: {"wyrazenie": q, "jednostka": u, "opis": dsc}
                             for mid, (q, u, dsc) in METRICS.items()},
        "dane": {
            "liczba_przebiegow": len(runs), "przebiegi": _count(ids, scen_of), "zdarzenia_s7": s7,
            "okna_oceniane": n_win, "okna_pozytywne": n_pos, "odsetek_pozytywnych": n_pos / n_win,
            "liczba_cech": len(names), "cechy": names,
            "degradacja_min": {s: {"min": v.min(), "mediana": float(np.median(v)), "max": v.max()}
                               for s, v in deg.items()},
            "zgodnosc_T_fail_z_logiem_s": [min(tdiff), max(tdiff)],
            "przebiegi_normalne_z_awaria_wg_sond": len(normal_fail),
            "podzial": {"test": test_ids, "dev": dev_ids, "test_liczby": _count(test_ids, scen_of),
                        "dev_liczby": _count(dev_ids, scen_of), "foldy_dev": folds,
                        "early_stopping_modelu_koncowego": es_ids},
        },
        "walidacja": {
            "siatka": [{"params": g["params"], "pr_auc_oof": g["pr_auc_oof"], "iteracje": g["iteracje"]}
                       for g in grid],
            "najlepsze_parametry": best["params"], "pr_auc_oof": best["pr_auc_oof"],
            "pr_auc_oof_po_kalibracji": float(average_precision_score(table.y, p_dev)),
            "theta": theta, "theta_wiersz": theta_row,
            "ograniczenie_fa_spelnione": theta_row["ograniczenie_fa_spelnione"],
            "krzywa_theta": theta_rows,
            "model_koncowy": {"iteracje": int(model.n_iter_), "przebiegi_treningowe": len(fit_ids),
                              "przebiegi_early_stopping": len(es_ids)},
        },
        "test": {
            "B0": agg["B0"], "M1": agg["M1"], "pr_auc_M1": pr_auc, "pr_auc_M1_przed_kalibracja": pr_auc_raw,
            "bootstrap_95": bs, "przedzialy_dokladne_95": exact,
            "godziny_bez_alarmu_do_potwierdzenia_limitu_fa": hours_needed, "przebiegi": per_run,
        },
        "kryterium_dok13": crit,
        "nfr06": nfr,
        "diagnostyka": {"zrodla_fa": fa_src, "fa_walidacja": dev_fa_summary, "reguly_B0_pierwszy_alert": rules_first,
                        "waznosc_grup_cech": importance, "cechy_przyczynowe_zgodne": causal_ok},
        "wykres": {"plik": PLOT_FILE, "przebieg": chosen, "regula_wyboru": rule_txt,
                   "wyprzedzenie_M1_s": rec_by["M1"][chosen]["lead_s"],
                   "wyprzedzenie_B0_s": rec_by["B0"][chosen]["lead_s"]},
        "przebieg_prac": WORK_LOG,
    }
    meta = {
        "data_uruchomienia": started.strftime("%Y-%m-%d %H:%M %Z"),
        "python": platform.python_version(),
        "system": f"{platform.system()} {platform.release()} {platform.machine()}",
        "biblioteki": {p: version(p) for p in ("numpy", "scipy", "scikit-learn", "matplotlib")},
        "polecenie": "run_poc3.py " + " ".join(sys.argv[1:]),
        "czasy_etapow_s": stage_s,
        "czas_inferencji_ms": inf_ms,
        "czas_wykonania_s": time.perf_counter() - t_all,
    }
    write_json(out / "metrics.json", {"meta": meta, "wyniki": res})
    write_wyniki(out / "wyniki.md", res, meta)
    log.info("[8/8] Kryterium dok. 13: %s (M1 większe wyprzedzenie: %s, porównywalne FA: %s); "
             "NFR-06 (informacyjnie): %d/%d celów",
             "SPEŁNIONE" if crit["spelnione"] else "NIESPEŁNIONE", "tak" if lead_better else "nie",
             "tak" if fa_ok else "nie", sum(r["spelnione"] for r in nfr), len(nfr))
    log.info("      zapisano: metrics.json, wyniki.md, %s, run.log, SHA256SUMS -> %s; czas całkowity %.1f s",
             PLOT_FILE, out_rel, meta["czas_wykonania_s"])
    for h in handlers:
        h.flush()
        if isinstance(h, logging.FileHandler):
            h.close()
            log.removeHandler(h)
    write_sha256sums(out, ["metrics.json", "wyniki.md", PLOT_FILE, "run.log"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
