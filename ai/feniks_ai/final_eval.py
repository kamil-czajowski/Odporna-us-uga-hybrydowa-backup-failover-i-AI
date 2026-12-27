"""Końcowa ocena gotowego modelu na nowych przebiegach (US-52; testy AI-01, AI-02, AI-03).

Różnica względem `train`: nic tu nie jest uczone ani dobierane. Model, kalibracja i próg θ pochodzą
z ai/model (sprawdzona suma SHA-256), a przebiegi użyte przy treningu lub teście z M4 są odrzucane —
wynik mówi więc, jak zachowuje się wdrożony model na danych, których nikt wcześniej nie widział.

AI-01: B0 i M1 policzone na wyeksportowanych sygnałach. AI-02: alert AL-11, który naprawdę odpalił
w Prometheusie w czasie przebiegu (seria ALERTS w dane.json). AI-03: fałszywe alarmy w ruchu bez awarii.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np

from . import config as C
from .dataset import Run, file_sha256, find_runs, load_run
from .evaluation import bootstrap, episodes, hours_to_confirm_rate
from .features import feature_names
from .signals import METRIC_IDS, METRICS
from .train import CARD_FILE, evaluate, nfr06_criteria, prepare, run_rows, save_risk_csv

log = logging.getLogger("feniks_ai")


def load_frozen(model_dir: Path) -> tuple[dict, dict]:
    """Model i karta; suma kontrolna sprawdzana przed wczytaniem pliku (T-19)."""
    card = json.loads((model_dir / CARD_FILE).read_text())
    path = model_dir / card["integralnosc"]["plik"]
    if file_sha256(path) != card["integralnosc"]["sha256"]:
        raise RuntimeError("SHA-256 modelu różni się od karty modelu — odmowa oceny (T-19)")
    bundle = joblib.load(path)
    if bundle["features"] != feature_names() or bundle["signals"] != {m: METRICS[m][0] for m in METRIC_IDS}:
        raise RuntimeError("model uczony na innych cechach lub zapytaniach niż ten kod")
    return bundle, card


def live_leads(d: dict) -> dict:
    """AI-02: kiedy alerty naprawdę odpaliły w Prometheusie i ile przed awarią (None = nie odpalił)."""
    run, out = d["run"], {}
    for alert_id, firing in run.alerts.items():
        t = np.arange(len(firing)) * float(C.TICK_S)
        eps = episodes(t, np.nan_to_num(firing, nan=0.0) > 0.5)
        if d["t_fail"] is None:
            out[alert_id] = {"epizody": len(eps), "wyprzedzenie_s": None}
            continue
        przed = [s for s, e in eps if s < d["t_fail"] and e >= d["t_fail"] - C.HORIZON_S]
        out[alert_id] = {"epizody": len(eps), "wyprzedzenie_s": d["t_fail"] - przed[0] if przed else None}
    return out


def live_share(run: Run) -> float | None:
    """Jaka część przebiegu ma ocenę ryzyka z działającego predyktora (None = eksport bez tej informacji).
    Bez predyktora brak alertu AL-11 nic nie znaczy."""
    return None if run.live_risk is None else float(np.mean(~np.isnan(run.live_risk)))


def run_final_evaluation(roots: list[Path], model_dir: Path, out: Path, seed: int = C.SEED,
                         odtworzenie: bool = False) -> dict:
    """odtworzenie=True: podczas przebiegów w laboratorium działała inna wersja modelu, więc alerty na żywo
    nie dotyczą ocenianej — zostają tylko wyniki policzone na wyeksportowanych sygnałach."""
    bundle, card = load_frozen(model_dir)
    znane = {*card["dane"]["dev"], *card["dane"]["test"]}
    katalogi = [d for root in roots for d in find_runs(root)]
    bez_danych = sorted(d.name for d in katalogi if not (d / "dane.json").exists())
    runs = [load_run(d) for d in katalogi if (d / "dane.json").exists()]
    pominiete = sorted(r.run_id for r in runs if r.run_id in znane or r.scenario not in ("S1", "S7")
                       or (r.scenario == "S1" and (r.log.get("start_scenariusza_s") or 0) < C.LOOKBACK_S))
    runs = sorted((r for r in runs if r.run_id not in set(pominiete)), key=lambda r: r.run_id)
    if not runs:
        raise RuntimeError("brak nowych przebiegów S1/S7 do oceny (przebiegi z treningu i testu M4 są odrzucane)")
    data, ids = prepare(runs), [r.run_id for r in runs]
    scen_of = {r.run_id: r.scenario for r in runs}
    agg, records = evaluate(ids, data, scen_of, bundle["model"], bundle["calibrator"], bundle["theta"])
    ci = bootstrap(records, [scen_of[i] for i in ids], C.BOOTSTRAP_N, np.random.default_rng([seed, 52]),
                   [(data[i]["y"], data[i]["p"]) for i in ids])
    # Przebieg sprzed treningu nie jest niezależnym sprawdzeniem modelu, a alerty na żywo dał w nim poprzedni model.
    trening = datetime.fromisoformat(card["data_treningu"]).timestamp()
    sprzed = [i for i in ids if data[i]["run"].log["start_unix"] < trening]
    na_zywo = None if odtworzenie else {i: live_leads(data[i]) for i in ids if i not in sprzed} or None
    out.mkdir(parents=True, exist_ok=True)
    wynik = {
        "test": "AI-01, AI-02, AI-03 (US-52)", "czas": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "karta": {k: card[k] for k in ("nazwa", "wersja", "data_treningu", "theta", "horyzont_s", "integralnosc")},
        "przebiegi": {i: {"scenariusz": scen_of[i], "wynik": data[i]["run"].log["wynik"],
                          "ziarno": data[i]["run"].log["ziarno"], "t_fail_s": data[i]["t_fail"],
                          "start_scenariusza_s": data[i]["run"].log["start_scenariusza_s"],
                          "przed_treningiem": i in sprzed,
                          "predyktor_dzialal": live_share(data[i]["run"])} for i in ids},
        "pominiete": pominiete, "bez_danych": bez_danych, "wyniki": agg, "przedzialy_bootstrap_95": ci,
        "kryteria_nfr06": nfr06_criteria(agg), "alerty_na_zywo": na_zywo,
        "godziny_do_potwierdzenia_limitu_fa": hours_to_confirm_rate(C.NFR06["fa_24h_max"]),
        "przebiegi_testowe": run_rows(records, data),
    }
    (out / "metrics.json").write_text(json.dumps(wynik, ensure_ascii=False, indent=2, default=float) + "\n")
    for i in ids:
        save_risk_csv(out, i, data[i])
    (out / "wyniki.md").write_text(markdown(wynik))
    return wynik


def _min(s: float | None) -> str:
    if s is None or np.isnan(s):
        return "—"
    return f"{int(s) // 60} min {int(s) % 60:02d} s"


def _l(x: float, n: int = 2) -> str:
    return "—" if x is None or np.isnan(x) else f"{x:.{n}f}".replace(".", ",")


def _proc(x: float | None) -> str:
    return "brak danych" if x is None else f"{100 * x:.0f}% czasu"


def markdown(w: dict) -> str:
    s1 = [i for i, p in w["przebiegi"].items() if p["scenariusz"] == "S1"]
    out = [f"# Końcowa ocena modelu {w['karta']['wersja']} na nowych przebiegach", "",
           f"Wygenerowano {w['czas']} (`python -m feniks_ai final`, `make ai-eval`). Model, kalibracja i próg "
           f"θ = {_l(w['karta']['theta'])} bez zmian od treningu ({w['karta']['data_treningu'][:10]}); żaden z "
           f"{len(w['przebiegi'])} przebiegów nie był użyty przy treningu ani w teście z M4.", ""]
    if sprzed := [i for i, p in w["przebiegi"].items() if p["przed_treningiem"]]:
        out += ["**Sprzed treningu tego modelu** (nie są dla niego niezależnym sprawdzeniem, alertów na żywo "
                f"z nich nie liczymy): {', '.join(sprzed)}.", ""]
    if w["bez_danych"]:
        out += [f"**Bez eksportu danych, nieocenione:** {', '.join(w['bez_danych'])}.", ""]
    out += ["## AI-01: B0 i M1 na tych samych przebiegach", "",
            "| Miara | B0 — progi | M1 — model |", "|---|---|---|"]
    b0, m1 = w["wyniki"]["B0"], w["wyniki"]["M1"]
    bi = w["przedzialy_bootstrap_95"]

    def para(a: list, f=_l) -> str:
        return "" if a[0] is None else f" ({f(a[0])}–{f(a[1])})"
    out += [f"| Awarie wykryte przed czasem | {b0['wykryte_awarie']}/{b0['liczba_awarii']} "
            f"| {m1['wykryte_awarie']}/{m1['liczba_awarii']} |",
            f"| Mediana wyprzedzenia (95% CI) | {_min(b0['mediana_wyprzedzenia_s'])}"
            f"{para(bi['B0']['mediana_wyprzedzenia_s'], _min)} | {_min(m1['mediana_wyprzedzenia_s'])}"
            f"{para(bi['M1']['mediana_wyprzedzenia_s'], _min)} |",
            f"| Precyzja okien | {_l(b0['precyzja_okien'])} | {_l(m1['precyzja_okien'])} |",
            f"| Czułość okien | {_l(b0['czulosc_okien'])} | {_l(m1['czulosc_okien'])} |",
            f"| PR-AUC | — | {_l(m1['pr_auc'], 3)} |",
            f"| Fałszywe alarmy | {b0['fa']} w {_l(b0['godziny_bez_zblizajacej_sie_awarii'])} h "
            f"| {m1['fa']} w {_l(m1['godziny_bez_zblizajacej_sie_awarii'])} h |"]
    if m1.get("fa_24h_ci95"):
        out.append(f"| … na 24 h (95% CI) | {_l(b0['fa_24h'], 1)} ({_l(b0['fa_24h_ci95'][0], 1)}–"
                   f"{_l(b0['fa_24h_ci95'][1], 1)}) | {_l(m1['fa_24h'], 1)} ({_l(m1['fa_24h_ci95'][0], 1)}–"
                   f"{_l(m1['fa_24h_ci95'][1], 1)}) |")
    out += ["", "## Kryteria NFR-06 (M1)", "", "| Kryterium | Wartość | Cel | Spełnione |", "|---|---|---|---|"]
    out += [f"| {k} | {_l(v['wartosc'])} | {v['cel']} | {'tak' if v['spelnione'] else '**nie**'} |"
            for k, v in w["kryteria_nfr06"].items()]
    out += ["", "Potwierdzenie limitu fałszywych alarmów wymagałoby "
            f"{w['godziny_do_potwierdzenia_limitu_fa']:.0f} h ruchu bez ani jednego alarmu."]
    if w["alerty_na_zywo"] is None:
        out += ["", "Alerty na żywo (AI-02) pominięte: podczas przebiegów w laboratorium działała inna wersja modelu."]
        return "\n".join(out) + "\n"
    out += ["", "## AI-02: alerty, które odpaliły w Prometheusie w czasie awarii", "",
            "| Przebieg | Awaria po odcięciu łącza | AL-11 przed awarią | AL-12 przed awarią | AL-13 przed awarią "
            "| Predyktor działał |",
            "|---|---|---|---|---|---|"]
    for i in (i for i in s1 if i in w["alerty_na_zywo"]):
        p, z = w["przebiegi"][i], w["alerty_na_zywo"][i]
        po = None if p["t_fail_s"] is None else p["t_fail_s"] - p["start_scenariusza_s"]
        out.append(f"| {i} | {_min(po)} | " + " | ".join(
            _min(z[a]["wyprzedzenie_s"]) if a in z else "brak danych" for a in ("AL-11", "AL-12", "AL-13"))
            + f" | {_proc(p['predyktor_dzialal'])} |")
    spokojne = [i for i, p in w["przebiegi"].items() if p["scenariusz"] == "S7" and i in w["alerty_na_zywo"]]
    if spokojne:
        fa = sum(w["alerty_na_zywo"][i].get("AL-11", {}).get("epizody", 0) for i in spokojne)
        out += ["", "## AI-03: ruch bez awarii (S7)", "",
                "Przebiegi (predyktor działał): " + ", ".join(
                    f"{i} ({_proc(w['przebiegi'][i]['predyktor_dzialal'])})" for i in spokojne)
                + f". Epizody AL-11 odpalone na żywo: **{fa}**."]
    return "\n".join(out) + "\n"
