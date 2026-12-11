"""Parametry części AI (US-39…US-42) — jawne i stałe, w jednym miejscu.

Przeniesione z PoC-3 (poc/poc3-ai/poc3/config.py) i dopasowane do laboratorium FENIKS:
wolumen WAL z nakładki S1 (chaos/compose.s1.yml), limit pamięci aplikacji z docker-compose.yml,
zakres scenariuszy według ADR-012 (S1, S5, S7; S2–S4 — Won't).
Odwołania: dok. 07 = docs/07-monitoring.md, dok. 08 = docs/08-ai-ml.md.
"""

SEED = 42

# --- Czas -----------------------------------------------------------------
TICK_S = 5             # interwał sond blackbox (dok. 07, §9)
STEP_S = 15            # krok eksportu query_range i oceny ryzyka co 15 s (dok. 08, §2, §3.1)
HORIZON_S = 10 * 60    # horyzont H (dok. 08, §2)
LOOKBACK_S = 15 * 60   # historia potrzebna do cech (najdłuższe okno 15 min)

# --- Definicja awarii (dok. 07, §5) -----------------------------------------
FAIL_CONSECUTIVE_PROBES = 3            # >= 3 kolejne nieudane sondy Edge (co 5 s)

# --- Zasoby ośrodka Edge (laboratorium) --------------------------------------
MIB = 1024 ** 2
WAL_VOLUME_BYTES = 192 * MIB           # tmpfs WAL z chaos/compose.s1.yml (size=192m)
MEM_LIMIT_BYTES = 256 * MIB            # limit pamięci app-primary (x-limits m: 256M)

# --- Podział danych (dok. 08, §7) -------------------------------------------
TEST_FRACTION = 0.30   # ok. 30% przebiegów laboratoryjnych odłożone jako test
N_FOLDS = 4            # GroupKFold według przebiegów (dok. 08: k = 5; mniej przebiegów w M4 — k = 4)
ES_FRACTION = 0.20     # część przebiegów uczących na early stopping (też według przebiegów)

# --- B0: reguły progowe (dok. 08, §6; AL-12/AL-13 w dok. 07) -----------------
B0_P95_S = 0.8
B0_P95_FOR_S = 120
B0_5XX_RATIO = 0.05
B0_5XX_FOR_S = 120
B0_WAL_FREE_FRAC = 0.10
B0_MEM_FRAC = 0.90

# --- Epizody alertów (dok. 08, §8) -------------------------------------------
M1_FOR_S = 60                          # „co najmniej 1 min” (for: 1m w AL-11)
EPISODE_MERGE_GAP_S = 120              # łączenie epizodów, gdy przerwa < 2 min

# --- M1: HistGradientBoosting (dok. 08, §6) ----------------------------------
FA_LIMIT_PER_24H = 2.0                 # ograniczenie przy doborze progu θ (dok. 08, §7)
THETA_GRID = [round(0.01 * i, 2) for i in range(5, 96)]
HGB_FIXED = {
    "loss": "log_loss",
    "max_iter": 300,
    "early_stopping": True,
    "n_iter_no_change": 20,
    "scoring": "loss",
    "class_weight": "balanced",
}
HGB_GRID = {
    "learning_rate": [0.05, 0.1],
    "max_depth": [3, 6],
    "max_leaf_nodes": [15],
    "l2_regularization": [0.0, 1.0],
}

# --- Ewaluacja ------------------------------------------------------------
BOOTSTRAP_N = 1000
INFERENCE_REPEATS = 200

# --- Kryteria (dok. 08, §8 / NFR-06) ----------------------------------------
NFR06 = {
    "czulosc_zdarzeniowa_min": 0.8,
    "mediana_wyprzedzenia_min_s": 5 * 60,
    "przewaga_nad_B0_min_s": 2 * 60,
    "fa_24h_max": 2.0,
    "precyzja_okien_min": 0.7,
}
