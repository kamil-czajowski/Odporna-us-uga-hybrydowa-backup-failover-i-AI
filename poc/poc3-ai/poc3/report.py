"""Zapis dowodów: metrics.json, wyniki.md (generowany z liczb — bez ręcznego przepisywania)
i SHA256SUMS (dok. 09, §8; dok. 12, §7)."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np

from . import config as C

SCEN_PL = {"S1": "S1 — zapełnienie wolumenu WAL", "S2": "S2 — wyciek pamięci", "NORMAL": "normalne (S7)"}
S7_PL = {"pik_ruchu": "pik ruchu", "kopia_pelna": "kopia pełna (I/O)", "drgania_lacza_wan": "drgania łącza WAN",
         "drgania_lacza_internet": "drgania łącza Internet", "degradacja przed oknem H": "degradacja przed oknem H",
         "brak zdarzenia S7": "brak zdarzenia S7 (szum)"}
GROUP_PL = {
    "probe_ok": "odsetek udanych sond", "probe_dur": "czas sondy", "req_rate": "liczba żądań", "p95": "p95",
    "err_5xx": "odsetek 5xx", "mem": "pamięć procesu", "cpu": "CPU", "pg_conn": "połączenia z bazą",
    "repl_lag": "opóźnienie replikacji", "arch_age": "wiek archiwizacji WAL", "arch_fail": "błędy archiwizacji",
    "wal_size": "rozmiar WAL", "wal_free": "wolne miejsce WAL", "braki_danych": "braki danych",
}
RULE_PL = {"wal": "wolne miejsce WAL < 10%", "mem": "pamięć > 90% limitu", "p95": "p95 > 0,8 s (2 min)",
           "5xx": "5xx > 5% (2 min)"}


# --------------------------------------------------------------------------------------
# JSON
# --------------------------------------------------------------------------------------
def clean(o):
    """Typy numpy -> Python, NaN/inf -> null, zaokrąglenie do 6 miejsc (stabilne porównania)."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, np.ndarray):
        return clean(o.tolist())
    if isinstance(o, np.bool_):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (float, np.floating)):
        f = float(o)
        return None if math.isnan(f) or math.isinf(f) else round(f, 6)
    return o


def write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(clean(obj), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_sha256sums(out: Path, names: list[str]) -> None:
    lines = []
    for n in sorted(names):
        h = hashlib.sha256((out / n).read_bytes()).hexdigest()
        lines.append(f"{h}  {n}")
    (out / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------------------
# Formatowanie (polskie liczby)
# --------------------------------------------------------------------------------------
def _nan(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def f(x, nd: int = 2) -> str:
    return "—" if _nan(x) else f"{x:.{nd}f}".replace(".", ",")


def fmin(s, nd: int = 1) -> str:
    return "—" if _nan(s) else f"{s / 60.0:.{nd}f} min".replace(".", ",")


def ci(pair, conv=lambda v: v, nd: int = 2, unit: str = "") -> str:
    if pair is None or _nan(pair[0]) or _nan(pair[1]):
        return ""
    return f" [{f(conv(pair[0]), nd)}; {f(conv(pair[1]), nd)}{unit}]"


def tak(b) -> str:
    return "**tak**" if b else "**nie**"


def epizod(n: int) -> str:
    """Polska odmiana: 1 epizod, 2–4 epizody, 5+ epizodów (12–14 epizodów)."""
    if n == 1:
        return "epizod"
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return "epizody"
    return "epizodów"


def causes(d: dict) -> str:
    def pl(key: str) -> str:
        return " + ".join(S7_PL.get(part, part) for part in key.split("+"))
    return ", ".join(f"{pl(k)}: {v}" for k, v in d.items()) if d else "brak"


def ci_dash(pair, nd: int = 2) -> str:
    return f"{f(pair[0], nd)}–{f(pair[1], nd)}"


# --------------------------------------------------------------------------------------
# wyniki.md
# --------------------------------------------------------------------------------------
def write_wyniki(path: Path, res: dict, meta: dict) -> None:
    d, w, t = res["dane"], res["walidacja"], res["test"]
    b0, m1 = t["B0"]["ogolem"], t["M1"]["ogolem"]
    bs, ex = t["bootstrap_95"], t["przedzialy_dokladne_95"]
    dfa = res["diagnostyka"]["fa_walidacja"]
    h_need = t["godziny_bez_alarmu_do_potwierdzenia_limitu_fa"]
    kr, nfr = res["kryterium_dok13"], res["nfr06"]
    to_min = lambda v: v / 60.0  # noqa: E731
    n_test = d["podzial"]["test_liczby"]
    L = []
    a = L.append

    a("# PoC-3 — wczesne ostrzeganie na danych syntetycznych: wyniki")
    a("")
    a(f"> **Projekt:** FENIKS — temat 07 · **Uruchomienie:** {meta['data_uruchomienia']} · "
      f"**Właściciel:** AI/Monitoring · **Kod:** `poc/poc3-ai/` · **Plan:** dok. 13 (PoC-3), dok. 08")
    a(">")
    a("> Plik wygenerowany automatycznie przez `run_poc3.py` z tych samych liczb co `metrics.json`.")
    a("")
    a("## Wynik w skrócie")
    a("")
    a(f"- **Potok działa od danych do metryk:** generacja {d['liczba_przebiegow']} przebiegów → etykiety "
      f"(H = 10 min) → {d['liczba_cech']} cech okien → B0 i M1 → ewaluacja na odłożonych przebiegach; "
      f"całość w {f(meta['czas_wykonania_s'], 0)} s na CPU laptopa.")
    a(f"- **Kryterium sukcesu z dok. 13: {'SPEŁNIONE' if kr['spelnione'] else 'NIESPEŁNIONE'}.** "
      f"Mediana wyprzedzenia: M1 {fmin(m1['mediana_wyprzedzenia_s'])}, B0 {fmin(b0['mediana_wyprzedzenia_s'])} "
      f"(różnica {fmin(kr['roznica_median_s'])}, 95% CI"
      f"{ci(bs.get('roznica_median_wyprzedzenia_M1_minus_B0_s'), to_min, 1, ' min')}); fałszywe alarmy: "
      f"M1 {f(m1['fa_24h'], 1)}, B0 {f(b0['fa_24h'], 1)} na 24 h (M1 {m1['fa']}, B0 {b0['fa']} w "
      f"{f(m1['godziny_bez_zblizajacej_sie_awarii'], 1)} h; 95% CI dla M1 do {f(ex['M1']['fa_24h'][1], 1)} na 24 h"
      + (" — próba testowa jest za mała, by potwierdzić limit ≤ 2 na 24 h)."
         if ex["M1"]["fa_24h"][1] > C.FA_LIMIT_PER_24H else ")."))
    a("- **To dowód wykonalności, nie dowód jakości.** Dane są syntetyczne, a generator sam zawiera prekursory "
      "(trend wolnego miejsca WAL, archiwizacji i pamięci), których uczy się M1. O jakości rozstrzygnie dopiero "
      "AI-01 na przebiegach laboratoryjnych (M4/M5).")
    a("")

    # --- tabela główna -------------------------------------------------------------------------------
    a("## Wyniki na zbiorze testowym: B0 kontra M1")
    a("")
    a(f"Zbiór testowy: {sum(n_test.values())} przebiegów ({n_test['S1']} × S1, {n_test['S2']} × S2, "
      f"{n_test['NORMAL']} normalnych), odłożony przed treningiem i użyty jeden raz. W nawiasach 95% przedziały "
      f"ufności: bootstrap po przebiegach ({C.BOOTSTRAP_N} losowań), a dla czułości zdarzeniowej i fałszywych "
      "alarmów — przedziały dokładne (¹).")
    a("")
    a("| Metryka | B0 — progi | M1 — HistGradientBoosting | Cel (NFR-06) |")
    a("|---|---|---|---|")
    a(f"| Czułość zdarzeniowa (S1 + S2) | {f(b0['czulosc_zdarzeniowa'])} ({b0['wykryte_awarie']}/{b0['liczba_awarii']})"
      f"{ci(ex['B0']['czulosc_zdarzeniowa'])}¹ | {f(m1['czulosc_zdarzeniowa'])} "
      f"({m1['wykryte_awarie']}/{m1['liczba_awarii']}){ci(ex['M1']['czulosc_zdarzeniowa'])}¹ | ≥ 0,8 |")
    a(f"| Mediana wyprzedzenia | {fmin(b0['mediana_wyprzedzenia_s'])}{ci(bs['B0']['mediana_wyprzedzenia_s'], to_min, 1)} "
      f"| {fmin(m1['mediana_wyprzedzenia_s'])}{ci(bs['M1']['mediana_wyprzedzenia_s'], to_min, 1)} "
      f"| ≥ 5 min i ≥ 2 min lepiej niż B0 |")
    a(f"| 25. percentyl wyprzedzenia | {fmin(b0['p25_wyprzedzenia_s'])} | {fmin(m1['p25_wyprzedzenia_s'])} | — |")
    a(f"| Fałszywe alarmy / 24 h | {f(b0['fa_24h'], 1)} ({b0['fa']} {epizod(b0['fa'])}){ci(ex['B0']['fa_24h'], nd=1)}¹ "
      f"| {f(m1['fa_24h'], 1)} ({m1['fa']} {epizod(m1['fa'])}){ci(ex['M1']['fa_24h'], nd=1)}¹ | ≤ 2 |")
    a(f"| Precyzja (okna) | {f(b0['precyzja_okien'])}{ci(bs['B0']['precyzja_okien'])} "
      f"| {f(m1['precyzja_okien'])}{ci(bs['M1']['precyzja_okien'])} | ≥ 0,7 |")
    a(f"| Czułość (okna) | {f(b0['czulosc_okien'])} | {f(m1['czulosc_okien'])} | — |")
    a(f"| F1 (okna) | {f(b0['f1_okien'])} | {f(m1['f1_okien'])} | — |")
    a(f"| PR-AUC (okna) | n/d | {f(t['pr_auc_M1'])}{ci(bs['M1'].get('pr_auc'))} | — |")
    a("")
    a("¹ Przedział dokładny: Clopper–Pearson dla czułości zdarzeniowej, Poisson (Garwood) dla fałszywych alarmów. "
      "Bootstrap przy wyniku na brzegu (wszystkie awarie wykryte, zero alarmów) daje przedział zerowej szerokości, "
      "który nie oddaje niepewności; wartości bootstrap są w `metrics.json`.")
    a("")
    nb0, nm1 = t["B0"]["NORMAL"], t["M1"]["NORMAL"]
    a(f"Fałszywy alarm to epizod alertu, po którym w ciągu H nie nastąpiła awaria. Mianownik: czas okien z y = 0 "
      f"we wszystkich przebiegach testowych ({f(b0['godziny_bez_zblizajacej_sie_awarii'], 1)} h, w tym "
      f"{f(nb0['godziny_bez_zblizajacej_sie_awarii'], 1)} h przebiegów normalnych). Tylko przebiegi normalne: "
      f"B0 {f(nb0['fa_24h'], 1)}, M1 {f(nm1['fa_24h'], 1)} na 24 h. Przy tej próbie jeden fałszywy alarm to "
      f"{f(24.0 / b0['godziny_bez_zblizajacej_sie_awarii'], 1)} na 24 h.")
    a("")
    a(f"Wyprzedzenie liczymy od chwili odpalenia alertu (dok. 08: „czas od pierwszego alertu do awarii”). Alert, "
      f"który odpalił przed oknem H i trwał do awarii, daje wyprzedzenie > H — tak było w "
      f"{b0['wykryte_z_wyprzedzeniem_ponad_H']}/{b0['wykryte_awarie']} wykryciach B0 i "
      f"{m1['wykryte_z_wyprzedzeniem_ponad_H']}/{m1['wykryte_awarie']} wykryciach M1. Analiza wrażliwości — "
      f"mediana wyprzedzenia obcięta do H: B0 {fmin(b0['mediana_wyprzedzenia_obcieta_do_H_s'])}, "
      f"M1 {fmin(m1['mediana_wyprzedzenia_obcieta_do_H_s'])}.")
    a("")
    a("| Scenariusz | Metoda | Wykryte awarie | Mediana wyprzedzenia | 25. percentyl |")
    a("|---|---|---|---|---|")
    for scen in ("S1", "S2"):
        for meth in ("B0", "M1"):
            g = t[meth][scen]
            a(f"| {SCEN_PL[scen]} | {meth} | {g['wykryte_awarie']}/{g['liczba_awarii']} "
              f"| {fmin(g['mediana_wyprzedzenia_s'])} | {fmin(g['p25_wyprzedzenia_s'])} |")
    a("")

    # --- kryteria ------------------------------------------------------------------------------------
    a("## Ocena względem kryteriów")
    a("")
    a("| Kryterium | Wartość (M1 na teście) | Spełnione |")
    a("|---|---|---|")
    a("| dok. 13: potok działa od danych do metryk | uruchomienie bez błędów, wszystkie metryki policzone "
      f"| {tak(kr['potok_dziala'])} |")
    a(f"| dok. 13: M1 daje większe wyprzedzenie niż B0 | mediana {fmin(m1['mediana_wyprzedzenia_s'])} vs "
      f"{fmin(b0['mediana_wyprzedzenia_s'])} | {tak(kr['m1_wieksze_wyprzedzenie'])} |")
    a(f"| dok. 13: porównywalna liczba fałszywych alarmów (M1 ≤ max(B0; 2 na 24 h)) | {f(m1['fa_24h'], 1)} vs "
      f"{f(b0['fa_24h'], 1)} na 24 h | {tak(kr['porownywalne_fa'])} |")
    for row in nfr:
        a(f"| NFR-06: {row['kryterium']} | {row['wartosc']} | {tak(row['spelnione'])} |")
    a("")
    a("Cele NFR-06 sprawdzamy tu tylko informacyjnie — ich właściwa weryfikacja to AI-01…AI-03 na danych "
      "laboratoryjnych. „Porównywalną liczbę fałszywych alarmów” z dok. 13 operacjonalizujemy jako: M1 nie gorszy "
      "niż B0 albo w limicie NFR-06 (≤ 2 na 24 h).")
    a("")
    confirmed = ex["M1"]["fa_24h"][1] <= C.FA_LIMIT_PER_24H
    a(f"**Fałszywe alarmy — ostrożnie.** Punktowo M1 {'mieści się w limicie' if m1['fa_24h'] <= 2 else 'przekracza limit'}, "
      f"ale wynik {m1['fa']} {epizod(m1['fa'])} w {f(m1['godziny_bez_zblizajacej_sie_awarii'], 1)} h daje 95% CI "
      f"{ci_dash(ex['M1']['fa_24h'], 1)} na 24 h — ta próba limitu ≤ 2 na 24 h "
      f"{'potwierdza' if confirmed else 'nie potwierdza'}. Przy zerze alarmów potwierdzenie wymaga ≥ {f(h_need, 0)} h "
      "ruchu bez zbliżającej się awarii — wskazówka dla testu AI-03, który zakłada 2 h. Na walidacji "
      f"(dev, {f(dfa['godziny_y0'], 1)} h) M1 miał {dfa['M1']['liczba']} {epizod(dfa['M1']['liczba'])} "
      f"({f(dfa['M1']['na_24h'], 1)} na 24 h; próg θ dobrano na tych danych z tym limitem), B0 — "
      f"{dfa['B0']['liczba']} ({f(dfa['B0']['na_24h'], 1)} na 24 h).")
    a("")

    # --- wykres --------------------------------------------------------------------------------------
    wy = res["wykres"]
    a("## Wykres na slajd")
    a("")
    a(f"![Przebieg {wy['przebieg']}: wolne miejsce WAL, wiek archiwizacji i ryzyko M1 na tle alertów B0 i M1]"
      f"({wy['plik']})")
    a("")
    a(f"Przebieg `{wy['przebieg']}` — {wy['regula_wyboru']} Wyprzedzenie w tym przebiegu: "
      f"M1 {fmin(wy['wyprzedzenie_M1_s'])}, B0 {fmin(wy['wyprzedzenie_B0_s'])}.")
    a("")

    # --- dane ----------------------------------------------------------------------------------------
    a("## Dane i podział")
    a("")
    pr = d["przebiegi"]
    a(f"- **Przebiegi:** {d['liczba_przebiegow']} syntetycznych (ziarno {res['ziarno']}): {pr['S1']} × S1 "
      f"(przerwa tunelu WAN → zapełnienie wolumenu WAL), {pr['S2']} × S2 (wyciek pamięci → zabicie procesu), "
      f"{pr['NORMAL']} × normalne. We wszystkich losowe zdarzenia S7: "
      + ", ".join(f"{S7_PL.get(k, k)} {v}" for k, v in d["zdarzenia_s7"].items()) + ".")
    a("- **Protokół (dok. 08, §3.3):** start scenariusza w losowej chwili między 10. a 25. minutą, degradacja "
      "5–20 min do awarii, 3 min po awarii koniec przebiegu; przebiegi normalne 40 min. Przed każdym przebiegiem "
      "15 min historii (rozgrzewka, nieoceniana).")
    deg = d["degradacja_min"]
    a(f"- **Czas degradacji do T_fail:** S1 {f(deg['S1']['min'], 1)}–{f(deg['S1']['max'], 1)} min (mediana "
      f"{f(deg['S1']['mediana'], 1)}), S2 {f(deg['S2']['min'], 1)}–{f(deg['S2']['max'], 1)} min (mediana "
      f"{f(deg['S2']['mediana'], 1)}).")
    a(f"- **Etykiety (dok. 08, §4):** T_fail z sond co 5 s (≥ 3 kolejne nieudane); zgodność z logiem wstrzyknięć "
      f"{f(d['zgodnosc_T_fail_z_logiem_s'][0], 0)}…{f(d['zgodnosc_T_fail_z_logiem_s'][1], 0)} s; przebiegi "
      f"normalne z awarią wg sond: {d['przebiegi_normalne_z_awaria_wg_sond']}. Okna oceniane: "
      f"{d['okna_oceniane']}, z etykietą 1: {d['okna_pozytywne']} ({f(100 * d['odsetek_pozytywnych'], 1)}%; "
      "dok. 08 zakłada 10–20%). Okna od T_fail do końca przebiegu są maskowane.")
    a(f"- **Podział według przebiegów:** test = {sum(n_test.values())} przebiegów (30% każdego scenariusza, "
      f"wylosowane przed treningiem): {', '.join(d['podzial']['test'])}. Dev = {len(d['podzial']['dev'])} "
      "przebiegów: GroupKFold (k = 5) według przebiegów, warstwowany po scenariuszu; w każdym treningu 20% "
      "przebiegów uczących służy do early stopping. Okna jednego przebiegu nigdy nie trafiają do dwóch zbiorów.")
    a("")

    # --- parametry -----------------------------------------------------------------------------------
    a("## Parametry")
    a("")
    a("| Parametr | Wartość |")
    a("|---|---|")
    a("| Horyzont H | 10 min; ryzyko i cechy co 15 s |")
    a("| Okna cech | 1, 5 i 15 min; 13 metryk × 7 statystyk (ostatnia wartość, średnia 1 min, maksimum i "
      "odchylenie 5 min, nachylenie 5 i 15 min, zmiana względem średniej 15 min) + 4 cechy pochodne (p95 do "
      "wartości bazowej, czas do zapełnienia WAL, czas do limitu pamięci — obcięte do 2 h, odsetek braków) |")
    a("| B0 | p95 > 0,8 s (2 min) lub 5xx > 5% (2 min) lub wolne miejsce WAL < 10% lub pamięć > 90% limitu |")
    a("| Epizod alertu | M1: ryzyko > θ przez ≥ 1 min (`for: 1m`); B0: czasy trwania reguł; łączenie przy przerwie "
      "< 2 min |")
    a(f"| M1 | `HistGradientBoostingClassifier`, `class_weight=\"balanced\"`, early stopping (maks. "
      f"{C.HGB_FIXED['max_iter']} iteracji, {C.HGB_FIXED['n_iter_no_change']} bez poprawy), kalibracja izotoniczna |")
    grid = ", ".join(f"`{k}` ∈ {{{', '.join(str(v) for v in vs)}}}" for k, vs in C.HGB_GRID.items())
    a(f"| Siatka M1 ({len(w['siatka'])} kombinacji) | {grid}; przy `max_depth=3` drzewo ma najwyżej 8 liści, "
      "więc `max_leaf_nodes` 15 i 31 dają ten sam model (pary kombinacji identyczne) |")
    a(f"| Wybrane hiperparametry | {', '.join(f'`{k}={v}`' for k, v in w['najlepsze_parametry'].items())}; "
      f"model końcowy: {w['model_koncowy']['iteracje']} iteracji |")
    a(f"| Próg θ | **{f(w['theta'])}** — maks. F1 okien na walidacji przy ≤ 2 fałszywych alarmach / 24 h |")
    a(f"| Ziarno | {res['ziarno']} (generator, podziały, model, bootstrap) |")
    a("")

    # --- walidacja -----------------------------------------------------------------------------------
    tr = w["theta_wiersz"]
    a("## Walidacja (zbiór dev, przewidywania out-of-fold)")
    a("")
    a(f"PR-AUC out-of-fold najlepszej kombinacji: {f(w['pr_auc_oof'], 3)} (po kalibracji {f(w['pr_auc_oof_po_kalibracji'], 3)}). "
      f"Przy θ = {f(w['theta'])}: F1 okien {f(tr['f1'])}, precyzja {f(tr['precyzja'])}, czułość "
      f"{f(tr['czulosc'])}, fałszywe alarmy {f(tr['fa_24h'], 1)} na 24 h ({tr['fa']} {epizod(tr['fa'])} w "
      f"{f(tr['godziny_y0'], 1)} h), czułość zdarzeniowa "
      f"{f(tr['czulosc_zdarzeniowa'])}, mediana wyprzedzenia {fmin(tr['mediana_wyprzedzenia_s'])}. "
      f"Ograniczenie ≤ 2 / 24 h {'spełnione' if w['ograniczenie_fa_spelnione'] else 'NIESPEŁNIONE dla żadnego progu'}. "
      "Próg ustalono przed testem i potem go nie zmieniano.")
    a("")

    # --- diagnostyka -------------------------------------------------------------------------------
    dg = res["diagnostyka"]
    a("## Diagnostyka")
    a("")
    a(f"- **Przyczyny fałszywych alarmów** (dopasowane do logu wstrzyknięć): test — B0: {causes(dg['zrodla_fa']['B0'])}; "
      f"M1: {causes(dg['zrodla_fa']['M1'])}. Walidacja (dev) — B0: {causes(dfa['B0']['przyczyny'])}; "
      f"M1: {causes(dfa['M1']['przyczyny'])}.")
    for scen in ("S1", "S2"):
        rules = dg["reguly_B0_pierwszy_alert"][scen]
        txt = ", ".join(f"{RULE_PL.get(k, k)}: {v}" for k, v in rules.items()) if rules else "brak alertów"
        a(f"- **B0 w {scen} — reguła aktywna przy pierwszym trafnym alercie:** {txt}.")
    top = dg["waznosc_grup_cech"][:6]
    trend_groups = {"mem", "wal_free", "wal_size"}
    remark = (" Model opiera się głównie na trendach pamięci i zajętości WAL — tych samych sygnałach, które "
              "ekstrapoluje B1 (`predict_linear`); dlatego porównanie z B1 w AI-01 jest konieczne."
              if top and top[0]["grupa"] in trend_groups else "")
    a("- **Ważność grup cech M1** (spadek PR-AUC na teście po permutacji wszystkich cech danej metryki, "
      f"{C.PERMUTATION_REPEATS} powtórzeń): " + "; ".join(
          f"{GROUP_PL.get(g['grupa'], g['grupa'])} {f(g['spadek_pr_auc'], 3)}" for g in top) + "." + remark)
    inf = meta["czas_inferencji_ms"]
    a(f"- **Czas jednej oceny ryzyka** (cechy z 15 min historii + `predict_proba` + kalibracja, CPU): mediana "
      f"{f(inf['mediana'], 1)} ms, 95. percentyl {f(inf['p95'], 1)} ms (cel dok. 08: < 1 s). Cechy z samej "
      f"15-minutowej historii są identyczne jak w potoku: {tak(dg['cechy_przyczynowe_zgodne'])}.")
    a("")

    # --- odchylenia ----------------------------------------------------------------------------------
    a("## Odchylenia od dokumentu 08 i uzasadnienie")
    a("")
    a("| # | Dok. 08 | PoC-3 | Dlaczego |")
    a("|---|---|---|---|")
    for i, (doc, poc, why) in enumerate(DEVIATIONS, 1):
        a(f"| {i} | {doc} | {poc} | {why} |")
    a("")

    # --- ograniczenia --------------------------------------------------------------------------------
    a("## Ograniczenia — czego PoC-3 nie dowodzi")
    a("")
    for item in LIMITATIONS:
        a(f"- {item}")
    a(f"- **Mała próba testowa:** {b0['liczba_awarii']} awarii i "
      f"{f(b0['godziny_bez_zblizajacej_sie_awarii'], 1)} h bez zbliżającej się awarii — jeden fałszywy alarm "
      f"zmienia wynik o {f(24.0 / b0['godziny_bez_zblizajacej_sie_awarii'], 1)} na 24 h, a czułość "
      f"{m1['wykryte_awarie']}/{m1['liczba_awarii']} ma dolną granicę 95% CI {f(ex['M1']['czulosc_zdarzeniowa'][0])}.")
    b0_fa_all = b0["fa"] + dfa["B0"]["liczba"]
    h_all = b0["godziny_bez_zblizajacej_sie_awarii"] + dfa["godziny_y0"]
    a(f"- **Fałszywe alarmy B0 zależą od generatora:** B0 miał {b0_fa_all} {epizod(b0_fa_all)} fałszywych alarmów "
      f"w {f(h_all, 1)} h (test + walidacja), bo piki ruchu w generatorze rzadko utrzymują p95 > 0,8 s przez 2 min. "
      "W laboratorium ta liczba może być inna — porównanie fałszywych alarmów B0 i M1 jest tu mało rozstrzygające.")
    a("")

    # --- przebieg prac -------------------------------------------------------------------------------
    a("## Przebieg prac")
    a("")
    for item in res["przebieg_prac"]:
        a(f"- {item}")
    a("")

    # --- środowisko ----------------------------------------------------------------------------------
    a("## Środowisko i odtworzenie")
    a("")
    libs = ", ".join(f"{k} {v}" for k, v in meta["biblioteki"].items())
    a(f"- Python {meta['python']} ({meta['system']}); {libs}.")
    a(f"- Czas wykonania: {f(meta['czas_wykonania_s'], 0)} s. Wyniki są deterministyczne (ziarno "
      f"{res['ziarno']}): ponowne uruchomienie daje identyczną sekcję `wyniki` w `metrics.json`.")
    a("- Odtworzenie (z katalogu `poc/poc3-ai/`):")
    a("")
    a("```bash")
    a("python3 -m venv .venv && .venv/bin/pip install -r requirements.txt")
    a("```")
    a("")
    a("```bash")
    a(".venv/bin/python run_poc3.py")
    a("```")
    a("")
    a("## Pliki dowodowe")
    a("")
    a("| Plik | Zawartość |")
    a("|---|---|")
    a("| `metrics.json` | wszystkie metryki, przedziały ufności, parametry, podział, wyniki per przebieg "
      "(sekcja `wyniki` deterministyczna; `meta` — data, wersje, czasy) |")
    a("| `wyniki.md` | ten raport |")
    a(f"| `{wy['plik']}` | wykres na slajd |")
    a("| `run.log` | log konsoli z uruchomienia |")
    a("| `SHA256SUMS` | sumy kontrolne powyższych plików (`shasum -a 256 -c SHA256SUMS`) |")
    a("")
    path.write_text("\n".join(L), encoding="utf-8")


DEVIATIONS = [
    ("Dane laboratoryjne + syntetyczne (≥ 500 przebiegów); test na przebiegach laboratoryjnych",
     "100 przebiegów syntetycznych; test na odłożonych przebiegach syntetycznych",
     "zakres PoC z dok. 13; laboratorium powstaje od Sprintu 1"),
    ("Scenariusze S1–S7", "S1, S2 i zdarzenia S7", "zakres PoC z dok. 13"),
    ("Metody B0, B1, M1, M2", "B0 i M1", "zakres PoC z dok. 13; B1 i M2 w AI-01 (M4)"),
    ("Test leave-one-scenario-out i test różnicy symulacja–rzeczywistość", "nie wykonano",
     "wymagają więcej scenariuszy i danych laboratoryjnych"),
    ("Eksport z Prometheusa (sondy i metryki co 5 s, `query_range` z krokiem 15 s)",
     "metryki generowane od razu w krokach 15 s; sondy co 5 s tylko do wyznaczenia T_fail; nazwy metryk "
     "exporterów robocze", "brak środowiska; dok. 07 potwierdza nazwy przy przypinaniu wersji (M4)"),
    ("—", "15 min historii przed startem przebiegu, nieoceniane",
     "okna 15 min pełne od t = 0 — predyktor w działaniu zawsze ma historię"),
    ("ok. 70 cech", "95 cech: 13 metryk × 7 statystyk + 4 pochodne; wartość bazowa p95 = mediana z 15 min",
     "pełny zestaw statystyk z dok. 08 dla każdej metryki; w przebiegu brak dłuższej historii na bazę"),
    ("GroupKFold (k = 5)", "GroupKFold (k = 5) według przebiegów, warstwowany po scenariuszu",
     "każdy fałd ma S1, S2 i przebiegi normalne"),
    ("Early stopping (domyślnie: losowe 10% wierszy)", "early stopping na 20% przebiegów uczących (`X_val`)",
     "losowe wiersze z tych samych przebiegów to wyciek informacji (dok. 08, §7)"),
    ("Kalibracja izotoniczna na walidacji; kryterium doboru hiperparametrów nieokreślone",
     "izotoniczna na przewidywaniach out-of-fold, potem trening na całym dev; wybór hiperparametrów wg PR-AUC OOF",
     "jak `CalibratedClassifierCV(ensemble=False)`; PR-AUC właściwe przy niezrównoważonych klasach"),
    ("Fałszywe alarmy na 24 h ruchu normalnego",
     "mianownik: czas okien z y = 0 we wszystkich przebiegach testowych; dodatkowo wariant tylko normalnych",
     "fałszywy alarm może też paść przed oknem H w przebiegu z awarią — liczymy go uczciwie"),
    ("Wyprzedzenie od pierwszego alertu", "od chwili odpalenia alertu (po `for`), tylko z wykrytych awarii",
     "tak działa AL-11; nie wykryta awaria obniża czułość, nie medianę"),
    ("Metryki okien przy progu θ", "M1: p > θ (bez `for`); B0: stan alertu B0 z czasami trwania reguł",
     "B0 nie ma progu ciągłego; zdarzeniowo obie metody przez te same epizody"),
    ("Bootstrap po przebiegach", "losowanie przebiegów w obrębie scenariusza, sparowane dla B0 i M1; dla czułości "
     "zdarzeniowej i fałszywych alarmów dodatkowo przedziały dokładne (Clopper–Pearson, Poisson)",
     "stała liczba S1/S2/normalnych w próbie; bootstrap przy 18/18 wykryciach i 0 alarmach daje przedział zerowej "
     "szerokości"),
]

LIMITATIONS = [
    "**Dane syntetyczne:** generator sam koduje prekursory, których uczy się M1 (zapełnianie WAL w S1 jest "
    "prawie liniowe, wyciek pamięci w S2 monotoniczny). Wynik M1 jest więc raczej górnym oszacowaniem — "
    "w laboratorium sygnały będą mniej regularne.",
    "**Brak porównania z B1:** dla S1 i S2 prosta ekstrapolacja trendu (`predict_linear`, AL-10) może dać "
    "wyprzedzenie zbliżone do M1. Przewagę ML nad B1 trzeba wykazać w AI-01 — PoC-3 tego nie robi.",
    "**Parametry generatora dobrane z góry** (zakresy z dok. 08 i rozsądne założenia), a nie dopasowane do "
    "przebiegów laboratoryjnych, jak przewiduje dok. 08, §3.1.",
    "**Tylko dwa typy awarii.** S3/S4 (łącze, przeciążenie bazy) nie mają jednego „licznika” jak wolne "
    "miejsce czy pamięć i mogą być trudniejsze; awarie nagłe (S5) są z definicji nieprzewidywalne.",
    "**Wynik zależy od definicji etykiety** (3 nieudane sondy, H = 10 min) i od reguły epizodów — parametry "
    "są jawne i stałe.",
    "**Czas inferencji** zmierzono w jednym procesie, bez pobierania szeregów z Prometheusa.",
]
