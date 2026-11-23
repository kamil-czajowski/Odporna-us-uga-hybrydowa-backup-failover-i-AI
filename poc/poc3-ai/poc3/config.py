"""Parametry PoC-3 — wszystkie w jednym miejscu, jawne i stałe.

Odwołania w komentarzach: dok. 07 = docs/07-monitoring.md, dok. 08 = docs/08-ai-ml.md,
dok. 13 = docs/13-dowod-wykonalnosci.md.
"""

SEED = 42

# --- Czas -----------------------------------------------------------------
TICK_S = 5             # interwał sond blackbox i metryk dostępności (dok. 07, §9)
STEP_S = 15            # krok eksportu query_range i oceny ryzyka co 15 s (dok. 08, §2, §3.1)
WARMUP_S = 15 * 60     # historia przed startem przebiegu — okna 15 min są pełne od t = 0
HORIZON_S = 10 * 60    # horyzont H (dok. 08, §2)

# --- Zbiór przebiegów (dok. 13: ok. 100 przebiegów) -------------------------
N_RUNS = {"S1": 30, "S2": 30, "NORMAL": 40}
TEST_FRACTION = 0.30   # dok. 08, §7: ok. 30% przebiegów odłożone jako test
N_FOLDS = 5            # dok. 08, §7: GroupKFold (k = 5) według przebiegów
ES_FRACTION = 0.20     # część przebiegów uczących na early stopping (też według przebiegów)

# --- Protokół przebiegu (dok. 08, §3.3) --------------------------------------
NORMAL_RUN_S = 40 * 60                 # przebieg normalny: 40 min
SCENARIO_START_S = (10 * 60, 25 * 60)  # start scenariusza między 10. a 25. minutą
DEGRADATION_S = (5 * 60, 20 * 60)      # degradacja 5–20 min aż do awarii
POST_FAILURE_S = 3 * 60                # 3 min po awarii — koniec przebiegu

# --- Definicja awarii (dok. 07, §5) -----------------------------------------
FAIL_CONSECUTIVE_PROBES = 3            # >= 3 kolejne nieudane sondy Edge (co 5 s)

# --- Zasoby ośrodka Edge -----------------------------------------------------
MIB = 1024 ** 2
WAL_VOLUME_BYTES = 1024 * MIB          # wolumen WAL z twardym limitem (dok. 07, §10)
MEM_LIMIT_BYTES = 512 * MIB            # limit pamięci kontenera aplikacji

# --- Zdarzenia niegroźne S7 (dok. 08, §3.2) ----------------------------------
S7_EVENTS_PER_40MIN = 2.0              # średnio 2 zdarzenia na 40 min ruchu
S7_KINDS = ("pik_ruchu", "kopia_pelna", "drgania_lacza")

# --- B0: reguły progowe (dok. 08, §6; AL-12/AL-13 w dok. 07) -----------------
B0_P95_S = 0.8
B0_P95_FOR_S = 120
B0_5XX_RATIO = 0.05
B0_5XX_FOR_S = 120
B0_WAL_FREE_FRAC = 0.10                # bez czasu trwania — jak w dok. 08
B0_MEM_FRAC = 0.90                     # bez czasu trwania — jak w dok. 08

# --- Epizody alertów (dok. 08, §8) -------------------------------------------
M1_FOR_S = 60                          # „co najmniej 1 min” (jak for: 1m w AL-11)
EPISODE_MERGE_GAP_S = 120              # łączenie epizodów, gdy przerwa < 2 min

# --- M1: HistGradientBoosting (dok. 08, §6) ----------------------------------
FA_LIMIT_PER_24H = 2.0                 # ograniczenie przy doborze progu θ (dok. 08, §7)
THETA_GRID = [round(0.01 * i, 2) for i in range(1, 100)]
HGB_FIXED = {
    "loss": "log_loss",
    "max_iter": 500,
    "early_stopping": True,
    "n_iter_no_change": 20,
    "scoring": "loss",
    "class_weight": "balanced",
}
HGB_GRID = {
    "learning_rate": [0.05, 0.1],
    "max_depth": [3, 6],
    "max_leaf_nodes": [15, 31],
    "l2_regularization": [0.0, 1.0],
}

# --- Ewaluacja ------------------------------------------------------------
BOOTSTRAP_N = 2000                     # przedziały ufności 95% — bootstrap po przebiegach
PERMUTATION_REPEATS = 5                # ważność grup cech (diagnostyka)
INFERENCE_REPEATS = 300                # pomiar czasu jednej oceny ryzyka

# --- Kryteria (dok. 08, §8 / NFR-06; dok. 13) --------------------------------
NFR06 = {
    "czulosc_zdarzeniowa_min": 0.8,
    "mediana_wyprzedzenia_min_s": 5 * 60,
    "przewaga_nad_B0_min_s": 2 * 60,
    "fa_24h_max": 2.0,
    "precyzja_okien_min": 0.7,
}
