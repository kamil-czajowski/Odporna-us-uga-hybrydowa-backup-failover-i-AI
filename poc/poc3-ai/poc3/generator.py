"""Generator syntetycznych przebiegów telemetrii ośrodka Edge (PoC-3).

Każdy przebieg zawiera:
- sondy blackbox Edge co 5 s (`probe_success`) — z nich etykietowanie wyznacza T_fail,
- 13 metryk w krokach 15 s (jak eksport `query_range` z krokiem 15 s, dok. 08, §3.1),
- log wstrzyknięć (scenariusz, zdarzenia S7, fizyczny moment awarii). Log służy wyłącznie
  do raportu i wykresu — etykiety go NIE używają (dok. 08, §4: T_fail z sond).

Scenariusze (dok. 08, §3.2):
- S1: przerwa tunelu WAN -> archiwizacja WAL zawodzi, slot trzyma WAL -> zapełnienie
  wolumenu WAL -> awaria bazy -> nieudane sondy.
- S2: wyciek pamięci w aplikacji (losowe tempo) -> presja GC, rosnące p95 i 5xx ->
  zabicie procesu przez limit pamięci -> restart (20–60 s) -> nieudane sondy.
- NORMAL: 40 min ruchu normalnego.
We wszystkich przebiegach losowe zdarzenia niegroźne S7: piki ruchu, kopia pełna (I/O),
drgania łącza WAN lub Internet, które same ustępują.

Model jest celowo prosty: odtwarza kierunek i współwystępowanie sygnałów opisanych
w dok. 08, a nie dokładną fizykę PostgreSQL czy Pythona.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import config as C

MIB = C.MIB
SEGMENT_BYTES = 16 * MIB      # segment WAL
ARCHIVE_TIMEOUT_S = 60        # archive_timeout — wymuszone przełączenie segmentu
WAL_SENDER_TIMEOUT_S = 60     # po tym czasie walsender znika -> brak serii opóźnienia
PROBE_TIMEOUT_S = 2.0

# id metryki -> (wyrażenie / źródło wg dok. 07, §3, jednostka, opis)
METRICS: dict[str, tuple[str, str, str]] = {
    "probe_ok": ('avg_over_time(probe_success{target="edge"}[15s])', "1", "odsetek udanych sond Edge"),
    "probe_dur": ('avg_over_time(probe_duration_seconds{target="edge"}[15s])', "s", "czas sondy Edge"),
    "req_rate": ('sum(rate(http_requests_total{site="edge"}[1m]))', "żąd./s", "liczba żądań"),
    "p95": ('histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket{site="edge"}[1m])))',
            "s", "p95 czasu odpowiedzi"),
    "err_5xx": ('sum(rate(http_requests_total{site="edge",code=~"5.."}[1m])) / sum(rate(http_requests_total{site="edge"}[1m]))',
                "1", "odsetek odpowiedzi 5xx"),
    "mem": ('process_resident_memory_bytes{job="app-primary"}', "B", "pamięć procesu aplikacji"),
    "cpu": ('rate(process_cpu_seconds_total{job="app-primary"}[1m])', "rdzenie", "CPU procesu aplikacji"),
    "pg_conn": ('sum(pg_stat_activity_count{site="edge"})', "1", "liczba połączeń z bazą"),
    "repl_lag": ('pg_replication_lag_seconds{site="edge"}', "s",
                 "opóźnienie replikacji (brak serii, gdy walsender rozłączony)"),
    "arch_age": ('time() - pg_stat_archiver_last_archive_time{site="edge"}', "s", "wiek ostatniej archiwizacji WAL"),
    "arch_fail": ('przyrost pg_stat_archiver_failed_count{site="edge"} w kroku 15 s', "1", "przyrost błędów archiwizacji"),
    "wal_size": ('pg_wal_size_bytes{site="edge"}', "B", "rozmiar WAL"),
    "wal_free": ('node_filesystem_avail_bytes{site="edge",mountpoint="/wal"}', "B", "wolne miejsce na wolumenie WAL"),
}
METRIC_IDS = list(METRICS)
APP_METRICS = ("req_rate", "p95", "err_5xx", "mem", "cpu")                       # scrape app-primary
PG_METRICS = ("pg_conn", "repl_lag", "arch_age", "arch_fail", "wal_size")        # scrape postgres_exporter
NODE_METRICS = ("wal_free",)                                                     # scrape node_exporter
SCRAPE_MISS_P = 0.002                                                            # losowe braki próbek


@dataclass
class Run:
    run_id: str
    scenario: str                       # "S1" | "S2" | "NORMAL"
    t_tick: np.ndarray                  # czasy sond [s] (0 = start przebiegu, ujemne = rozgrzewka)
    probe_ok: np.ndarray                # wynik sondy Edge co 5 s
    t_step: np.ndarray                  # czasy kroków 15 s [s] (czas ostatniej próbki kroku)
    metrics: dict[str, np.ndarray]      # 13 metryk na krokach 15 s
    log: dict = field(default_factory=dict)


# --------------------------------------------------------------------------------------
# Pomocnicze
# --------------------------------------------------------------------------------------
def _ar1(rng: np.random.Generator, n: int, tau_s: float, sd: float) -> np.ndarray:
    """Szum AR(1) o czasie korelacji tau_s i odchyleniu stacjonarnym sd."""
    phi = np.exp(-C.TICK_S / tau_s)
    innov = rng.normal(0.0, sd * np.sqrt(1.0 - phi ** 2), n)
    x = np.empty(n)
    x[0] = rng.normal(0.0, sd)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + innov[i]
    return x


def _trapezoid(t: np.ndarray, start: float, end: float, ramp: float = 30.0) -> np.ndarray:
    up = np.clip((t - start) / ramp, 0.0, 1.0)
    down = np.clip((end - t) / ramp, 0.0, 1.0)
    return np.minimum(up, down)


def _trailing_mean(x: np.ndarray, n: int) -> np.ndarray:
    """Średnia krocząca wstecz (jak okno rate(...[1m]))."""
    c = np.cumsum(np.insert(x, 0, 0.0))
    out = np.empty_like(x)
    idx = np.arange(1, len(x) + 1)
    lo = np.maximum(idx - n, 0)
    out[:] = (c[idx] - c[lo]) / (idx - lo)
    return out


def _run_params(rng: np.random.Generator) -> dict:
    """Parametry przebiegu losowane z zakresów (różnorodność środowiska i ruchu)."""
    return {
        "r0": rng.uniform(15, 25),                  # żądania/s (profil PERF-01: ok. 20 żąd./s)
        "base_p95": rng.uniform(0.10, 0.20),        # s
        "k_load": rng.uniform(0.3, 0.7),            # wrażliwość p95 na obciążenie
        "sigma_p95": rng.uniform(0.06, 0.12),
        "io_p95": rng.uniform(0.3, 1.0),            # wpływ I/O kopii pełnej na p95
        "gc_p95": rng.uniform(3.0, 8.0),            # wpływ presji GC na p95
        "base_err": rng.uniform(0.0005, 0.003),
        "spike_err": rng.uniform(0.01, 0.03),
        "gc_err": rng.uniform(0.02, 0.08),
        "base_mem": rng.uniform(0.30, 0.45),        # ułamek limitu pamięci
        "drift_mem": rng.uniform(0.0, 0.08),        # łagodne „rozgrzewanie” pamięci (cache)
        "tau_drift": rng.uniform(600, 1800),
        "gc_amp": rng.uniform(0.005, 0.02),
        "gc_period": rng.uniform(30, 90),
        "cpu_base": rng.uniform(0.15, 0.30),
        "gc_cpu": rng.uniform(0.2, 0.5),
        "conn_base": rng.uniform(8, 16),
        "lag_base": rng.uniform(0.05, 0.3),         # s
        "jit_lag": rng.uniform(3, 30),              # s — opóźnienie przy drganiach WAN
        "io_lag": rng.uniform(0.5, 3.0),            # s — opóźnienie przy kopii pełnej
        "wal_base": rng.uniform(220, 380) * MIB,    # zwykła zajętość pg_wal
        "saw_amp": rng.uniform(20, 60) * MIB,       # piła punktów kontrolnych
        "ckpt_period": rng.uniform(280, 320),       # s (checkpoint_timeout ok. 5 min)
        "g0": rng.uniform(0.15, 0.40) * MIB,        # generowanie WAL przy obciążeniu bazowym [B/s]
        "cap_mult": rng.uniform(3, 8),              # przepustowość archiwizacji (wielokrotność g0)
        "inet_extra": rng.uniform(0.1, 0.5),        # s — wydłużenie sondy przy drganiach Internetu
        "probe_base": rng.uniform(0.02, 0.05),      # s
    }


def _sample_s7(rng: np.random.Generator, t_from: float, t_to: float) -> list[dict]:
    """Zdarzenia niegroźne S7 (dok. 08, §3.2) — losowe w całym przebiegu."""
    lam = C.S7_EVENTS_PER_40MIN * (t_to - t_from) / 2400.0
    events = []
    for _ in range(int(rng.poisson(lam))):
        kind = C.S7_KINDS[int(rng.integers(len(C.S7_KINDS)))]
        start = float(rng.uniform(t_from, t_to))
        if kind == "pik_ruchu":
            dur = float(rng.uniform(60, 180))
            ev = {"mnoznik": float(rng.uniform(1.5, 4.0)),
                  "pamiec": float(rng.uniform(0.01, 0.04)),
                  "pamiec_reszta": float(rng.uniform(0.2, 0.6)),
                  "pamiec_tau_s": float(rng.uniform(120, 600))}
        elif kind == "kopia_pelna":
            dur = float(rng.uniform(180, 480))
            ev = {"io": float(rng.uniform(0.5, 1.0)),
                  "spowolnienie_archiwizacji": float(rng.uniform(0.3, 0.7))}
        else:  # drgania_lacza
            dur = float(rng.uniform(30, 240))
            link = "wan" if rng.random() < 0.6 else "internet"
            ev = {"lacze": link, "poziom": float(rng.uniform(0.4, 1.0))}
            if link == "wan" and rng.random() < 0.3:
                d = float(min(rng.uniform(15, 90), dur))
                s = start + float(rng.uniform(0, dur - d))
                ev.update({"zerwanie_start_s": s, "zerwanie_koniec_s": s + d})
        events.append({"typ": kind, "start_s": start, "koniec_s": start + dur, **ev})
    events.sort(key=lambda e: e["start_s"])
    return events


def _leak_profile(rng: np.random.Generator, t: np.ndarray, t_sc: float, d_sc: float,
                  need: float) -> tuple[np.ndarray, dict]:
    """Wyciek pamięci w losowym tempie: odcinki 60–180 s z mnożnikami 0,3–1,7
    i przyspieszaniem u^(gamma-1). Znormalizowany tak, by po d_sc osiągnąć `need`."""
    edges = [0.0]
    while edges[-1] < 3.0 * d_sc:
        edges.append(edges[-1] + float(rng.uniform(60, 180)))
    mult = rng.uniform(0.3, 1.7, len(edges) - 1)
    gamma = float(rng.uniform(1.0, 2.0))
    tau = t - t_sc
    on = tau >= 0
    idx = np.clip(np.searchsorted(edges, tau[on], side="right") - 1, 0, len(mult) - 1)
    dens = mult[idx] * np.maximum(tau[on] / d_sc, 1e-6) ** (gamma - 1.0)
    cum = np.cumsum(dens) * C.TICK_S
    ref = float(np.interp(d_sc, tau[on], cum))
    leak = np.zeros_like(t)
    leak[on] = need * cum / ref
    return leak, {"gamma": gamma}


# --------------------------------------------------------------------------------------
# Generacja przebiegu
# --------------------------------------------------------------------------------------
def generate_run(run_id: str, scenario: str, seed_seq: np.random.SeedSequence) -> Run:
    rng = np.random.default_rng(seed_seq)
    P = _run_params(rng)

    if scenario == "NORMAL":
        t_sc = d_sc = None
        t_gen_end = float(C.NORMAL_RUN_S)
    else:
        t_sc = float(rng.uniform(*C.SCENARIO_START_S))
        d_sc = float(rng.uniform(*C.DEGRADATION_S))
        t_gen_end = t_sc + 3.0 * d_sc + C.POST_FAILURE_S

    n_steps = int(np.ceil((t_gen_end + C.WARMUP_S) / C.STEP_S)) + 1
    K = 3 * n_steps
    # krok j obejmuje próbki 3j..3j+2; ostatnia ma czas -WARMUP + 15 j
    t = (-C.WARMUP_S - 2 * C.TICK_S) + C.TICK_S * np.arange(K, dtype=float)
    events = _sample_s7(rng, float(t[0]), float(t[-1]))

    # --- profile obciążenia i zdarzeń S7 ---------------------------------------------
    load = 1.0 + _ar1(rng, K, 120.0, 0.07)
    io = np.zeros(K)
    arch_slow = np.zeros(K)
    wan_level = np.zeros(K)            # degradacja tunelu WAN 0..1
    wan_cut = np.zeros(K, dtype=bool)  # połączenie TCP zerwane
    inet = np.zeros(K)                 # degradacja łącza Internet 0..1
    mem_bump = np.zeros(K)
    for ev in events:
        s, e = ev["start_s"], ev["koniec_s"]
        prof = _trapezoid(t, s, e)
        if ev["typ"] == "pik_ruchu":
            load *= 1.0 + (ev["mnoznik"] - 1.0) * prof
            a = (ev["mnoznik"] - 1.0) * ev["pamiec"]
            during = (t >= s) & (t < e)
            mem_bump[during] += a * np.clip((t[during] - s) / 30.0, 0.0, 1.0)
            after = t >= e
            rest = ev["pamiec_reszta"]
            mem_bump[after] += a * (rest + (1 - rest) * np.exp(-(t[after] - e) / ev["pamiec_tau_s"]))
        elif ev["typ"] == "kopia_pelna":
            io = np.maximum(io, ev["io"] * prof)
            arch_slow = np.maximum(arch_slow, ev["spowolnienie_archiwizacji"] * (prof > 0))
        elif ev["lacze"] == "wan":
            wan_level = np.maximum(wan_level, ev["poziom"] * prof)
            if "zerwanie_start_s" in ev:
                cut = (t >= ev["zerwanie_start_s"]) & (t < ev["zerwanie_koniec_s"])
                wan_level[cut] = 1.0
                wan_cut |= cut
        else:
            inet = np.maximum(inet, ev["poziom"] * prof)
    load *= 1.0 - 0.3 * inet          # część klientów nie dociera przez łącze
    load = np.maximum(load, 0.2)

    if scenario == "S1":              # zerwanie tunelu: proxy dr-s3 i edge-pg odcięte
        on = t >= t_sc
        wan_level[on] = 1.0
        wan_cut[on] = True

    # --- pamięć procesu (ułamek limitu) ----------------------------------------------
    tt = t - t[0]
    mem0 = P["base_mem"] + P["drift_mem"] * (1.0 - np.exp(-tt / P["tau_drift"]))
    mem0 = mem0 + P["gc_amp"] * (((t + rng.uniform(0, P["gc_period"])) % P["gc_period"]) / P["gc_period"])
    mem0 = mem0 + mem_bump
    mem_frac = mem0.copy()
    app_down = np.zeros(K, dtype=bool)
    t_phys = None
    extra_log: dict = {}
    if scenario == "S2":
        need = 1.0 - float(np.interp(t_sc + d_sc, t, mem0))
        leak, info = _leak_profile(rng, t, t_sc, d_sc, need)
        extra_log.update(info)
        mem_frac = mem0 + leak
        oom = np.flatnonzero((t >= t_sc) & (mem_frac >= 1.0))
        if len(oom) == 0:
            raise RuntimeError(f"{run_id}: brak OOM w horyzoncie generacji")
        k_oom = int(oom[0])
        t_phys = float(t[k_oom])
        restart = float(rng.uniform(20, 60))
        extra_log["restart_aplikacji_s"] = restart
        app_down = (t >= t_phys) & (t < t_phys + restart)
        mem_frac = np.where(t >= t_phys, mem0, mem_frac)     # po restarcie świeży proces
        mem_frac[app_down] = np.nan

    gcp = np.clip((np.nan_to_num(mem_frac, nan=0.0) - 0.7) / 0.3, 0.0, 1.0) ** 2   # presja GC

    # --- aplikacja ---------------------------------------------------------------------
    p95_true = (P["base_p95"] * (1.0 + P["k_load"] * np.maximum(load - 1.0, 0.0) ** 2)
                * (1.0 + io * P["io_p95"]) * (1.0 + P["gc_p95"] * gcp))
    err_true = (P["base_err"] + np.maximum(load - 2.5, 0.0) * P["spike_err"]
                + P["gc_err"] * np.clip((np.nan_to_num(mem_frac, nan=0.0) - 0.85) / 0.15, 0, 1) ** 2)
    cpu_true = P["cpu_base"] * load * (1.0 + 0.2 * io) + P["gc_cpu"] * gcp
    conn_true = P["conn_base"] + 2.5 * (load - 1.0) + 4.0 * gcp

    # --- WAL, archiwizacja, replikacja (stan sekwencyjny) ------------------------------
    saw = P["saw_amp"] * (((t + rng.uniform(0, P["ckpt_period"])) % P["ckpt_period"]) / P["ckpt_period"])
    rw = np.exp(_ar1(rng, K, 180.0, 0.15))            # wahania tempa zapisu w S1
    cap = P["cap_mult"] * P["g0"]                     # przepustowość archiwizacji [B/s]
    W = np.empty(K)
    age = np.empty(K)
    fails = np.zeros(K)
    lag = np.full(K, np.nan)
    db_down = np.zeros(K, dtype=bool)
    Q = 0.0                 # zaległość archiwizacji / WAL trzymany przez slot [B]
    archived = 0.0
    seg_done = 0
    a_age = float(rng.uniform(0, ARCHIVE_TIMEOUT_S))
    lagv = P["lag_base"]
    cut_el = 0.0
    frozen = None
    s1_rate = 0.0
    for k in range(K):
        if t_phys is not None and scenario == "S1" and t[k] >= t_phys:
            db_down[k] = True
            W[k] = C.WAL_VOLUME_BYTES
            age[k] = np.nan
            continue
        s1_on = scenario == "S1" and t[k] >= t_sc
        if s1_on and frozen is None:
            frozen = P["wal_base"] + saw[k] + Q       # od teraz nic nie jest odzyskiwane
            Q = 0.0
            s1_rate = (C.WAL_VOLUME_BYTES - frozen) / d_sc
        gen = s1_rate * load[k] * rw[k] if s1_on else P["g0"] * load[k]
        cap_eff = cap * (1.0 - wan_level[k]) * (1.0 - arch_slow[k])
        q_new = max(0.0, Q + (gen - cap_eff) * C.TICK_S)
        archived += gen * C.TICK_S - (q_new - Q)
        Q = q_new
        W[k] = (frozen + Q) if s1_on else (P["wal_base"] + saw[k] + Q)
        # wiek archiwizacji: zeruje się tylko po udanej próbie (gotowy segment albo
        # archive_timeout); przy degradacji WAN próba udaje się z prawd. 1 − poziom
        a_age += C.TICK_S
        due = int(archived // SEGMENT_BYTES) > seg_done or (
            a_age >= ARCHIVE_TIMEOUT_S and Q < SEGMENT_BYTES)
        if due and rng.random() >= wan_level[k]:
            seg_done = int(archived // SEGMENT_BYTES)
            a_age = 0.0
        age[k] = a_age
        # błędy archiwizacji: ok. 3 próby na gotowy segment + ponowienie co 60 s
        attempts = 3.0 * gen / SEGMENT_BYTES + 3.0 / 60.0
        p_fail = wan_level[k] if wan_level[k] > 0 else 0.002
        fails[k] = rng.poisson(attempts * p_fail * C.TICK_S)
        # opóźnienie replikacji
        if wan_cut[k]:
            cut_el += C.TICK_S
            lagv += C.TICK_S                          # replika stoi — opóźnienie rośnie
            lag[k] = lagv if cut_el <= WAL_SENDER_TIMEOUT_S else np.nan
        else:
            cut_el = 0.0
            target = (P["lag_base"] * (1.0 + 0.5 * max(load[k] - 1.0, 0.0))
                      + wan_level[k] * P["jit_lag"] + io[k] * P["io_lag"])
            tau = 20.0 if target > lagv else 30.0
            lagv = target + (lagv - target) * np.exp(-C.TICK_S / tau)
            lag[k] = lagv
        if s1_on and W[k] >= C.WAL_VOLUME_BYTES and t_phys is None:
            t_phys = float(t[k])                      # wolumen pełny -> PANIC bazy
            db_down[k] = True
            age[k] = np.nan
    if scenario == "S1" and t_phys is None:
        raise RuntimeError(f"{run_id}: wolumen WAL nie zapełnił się w horyzoncie generacji")

    # --- sondy Edge co 5 s ---------------------------------------------------------------
    site_up = ~(db_down | app_down)
    mem_safe = np.nan_to_num(mem_frac, nan=0.0)
    p_probe_fail = 0.0005 + 0.03 * inet + 0.1 * np.clip((mem_safe - 0.92) / 0.08, 0.0, 1.0)
    sporadic = rng.random(K) < p_probe_fail
    probe_ok = site_up & ~sporadic
    probe_dur = (P["probe_base"] + 0.3 * p95_true + inet * P["inet_extra"] + 0.02 * io
                 + rng.normal(0.0, 0.004, K))
    probe_dur = np.maximum(probe_dur, 0.005)
    probe_dur = np.where(sporadic, rng.uniform(0.5, PROBE_TIMEOUT_S, K), probe_dur)
    probe_dur = np.where(site_up, probe_dur, 0.003)    # odmowa połączenia — szybka porażka
    err_true = np.where(db_down, 1.0, err_true)

    # --- koniec przebiegu ------------------------------------------------------------------
    t_end = C.NORMAL_RUN_S if scenario == "NORMAL" else t_phys + C.POST_FAILURE_S
    n_keep = int(np.searchsorted(t[2::3], t_end, side="left"))   # kroki z czasem < t_end
    Kk = 3 * n_keep

    # --- agregacja do kroków 15 s ------------------------------------------------------------
    last = np.arange(2, Kk, 3)                    # indeks ostatniej próbki każdego kroku
    t_step = t[last]
    n = len(last)
    load_sm = _trailing_mean(load, 12)[last]      # okno 1 min jak rate(...[1m])
    p95_sm = _trailing_mean(p95_true, 12)[last]
    err_sm = _trailing_mean(err_true, 12)[last]
    cpu_sm = _trailing_mean(cpu_true, 12)[last]

    m: dict[str, np.ndarray] = {}
    m["probe_ok"] = probe_ok[:Kk].reshape(n, 3).mean(axis=1)
    m["probe_dur"] = probe_dur[:Kk].reshape(n, 3).mean(axis=1)
    req = P["r0"] * load_sm
    m["req_rate"] = req * (1.0 + rng.normal(0.0, 0.02, n))
    m["p95"] = p95_sm * np.exp(rng.normal(0.0, P["sigma_p95"], n))
    n_req = np.maximum(np.round(req * 60.0), 1).astype(int)
    m["err_5xx"] = rng.binomial(n_req, np.clip(err_sm, 0.0, 1.0)) / n_req
    m["mem"] = mem_frac[last] * C.MEM_LIMIT_BYTES * (1.0 + rng.normal(0.0, 0.002, n))
    m["cpu"] = np.maximum(cpu_sm + rng.normal(0.0, 0.01, n), 0.0)
    m["pg_conn"] = np.maximum(np.round(conn_true[last] + rng.normal(0.0, 0.8, n)), 0.0)
    m["repl_lag"] = np.maximum(lag[last] * (1.0 + rng.normal(0.0, 0.05, n)), 0.0)
    m["arch_age"] = age[last]
    m["arch_fail"] = fails[:Kk].reshape(n, 3).sum(axis=1)
    m["wal_size"] = W[last] * (1.0 + rng.normal(0.0, 0.002, n))
    m["wal_free"] = np.clip(C.WAL_VOLUME_BYTES - W[last] + rng.normal(0.0, 0.002 * C.WAL_VOLUME_BYTES, n),
                            0.0, C.WAL_VOLUME_BYTES)

    # --- braki danych ----------------------------------------------------------------------
    mem_last = mem_safe[last]
    p_app_miss = SCRAPE_MISS_P + 0.3 * np.clip((mem_last - 0.85) / 0.15, 0.0, 1.0)
    miss_app = (rng.random(n) < p_app_miss) | app_down[last]
    miss_pg = (rng.random(n) < SCRAPE_MISS_P) | db_down[last]
    miss_node = rng.random(n) < SCRAPE_MISS_P
    for mid in APP_METRICS:
        m[mid] = np.where(miss_app, np.nan, m[mid])
    for mid in PG_METRICS:
        m[mid] = np.where(miss_pg, np.nan, m[mid])
    for mid in NODE_METRICS:
        m[mid] = np.where(miss_node, np.nan, m[mid])

    log = {
        "scenariusz": scenario,
        "start_scenariusza_s": t_sc,
        "planowana_degradacja_s": d_sc,
        "awaria_fizyczna_s": t_phys,
        "koniec_przebiegu_s": float(t_end),
        "zdarzenia_s7": [e for e in events if e["start_s"] < t_end],
        **extra_log,
    }
    return Run(run_id=run_id, scenario=scenario, t_tick=t[:Kk], probe_ok=probe_ok[:Kk],
               t_step=t_step, metrics=m, log=log)


def generate_dataset(seed: int = C.SEED, n_runs: dict | None = None) -> list[Run]:
    """Wszystkie przebiegi; każdy ma własne, deterministyczne ziarno (SeedSequence.spawn)."""
    n_runs = n_runs or C.N_RUNS
    plan = []
    for scen in ("S1", "S2", "NORMAL"):
        prefix = "N" if scen == "NORMAL" else scen
        plan += [(f"{prefix}-{i + 1:02d}", scen) for i in range(n_runs[scen])]
    seqs = np.random.SeedSequence(seed).spawn(len(plan))
    return [generate_run(rid, scen, ss) for (rid, scen), ss in zip(plan, seqs)]
