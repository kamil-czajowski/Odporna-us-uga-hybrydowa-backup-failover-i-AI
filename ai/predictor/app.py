"""ai-predictor (C20, US-42; dok. 08, §9): ryzyko niedostępności Edge w horyzoncie 10 min co 15 s.

Co 15 s pobiera z Prometheusa ostatnie 15 min sygnałów (te same zapytania i krok co w treningu —
feniks_ai.signals), liczy cechy, wywołuje model z kalibracją i wystawia na :8000/metrics:
  feniks_failure_risk{site="edge"}                 — ryzyko 0…1 (AL-11: > θ przez 1 min)
  feniks_failure_risk_threshold{site="edge"}       — próg θ z karty modelu (linia na dashboardzie D1)
  feniks_predictor_last_run_timestamp_seconds      — czas ostatniej udanej oceny (AL-16)
  feniks_model_info{version,sha256}                — wersja i suma kontrolna modelu
  feniks_predictor_inference_seconds, feniks_predictor_errors_total

Model ładowany z pliku tylko wtedy, gdy jego SHA-256 zgadza się z kartą modelu (zagrożenie T-19);
inaczej usługa kończy się błędem i odpala AL-16. Model jest doradczy — niczego nie przełącza.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import sys
import time
from pathlib import Path

import joblib
from feniks_ai import config as C
from feniks_ai.dataset import file_sha256
from feniks_ai.features import compute_features, feature_names
from feniks_ai.prom import Prometheus
from feniks_ai.signals import METRIC_IDS, METRICS
from prometheus_client import Counter, Gauge, Histogram, start_http_server

log = logging.getLogger("ai-predictor")

RISK = Gauge("feniks_failure_risk", "Ryzyko niedostępności ośrodka w horyzoncie 10 min (0-1)", ["site"])
THETA = Gauge("feniks_failure_risk_threshold", "Próg θ alertu AL-11 z karty modelu", ["site"])
LAST_RUN = Gauge("feniks_predictor_last_run_timestamp_seconds", "Czas ostatniej udanej oceny ryzyka")
INFO = Gauge("feniks_model_info", "Wersja i suma kontrolna modelu", ["version", "sha256"])
INFER = Histogram("feniks_predictor_inference_seconds", "Czas jednej oceny (zapytania + cechy + model)",
                  buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0))
ERRORS = Counter("feniks_predictor_errors_total", "Nieudane oceny ryzyka", ["reason"])


def load_model(model_dir: Path) -> dict:
    card = json.loads((model_dir / "model-card.json").read_text())
    path = model_dir / card["integralnosc"]["plik"]
    sha = file_sha256(path)
    if sha != card["integralnosc"]["sha256"]:
        raise SystemExit(f"SHA-256 modelu {sha} różni się od karty modelu — odmowa uruchomienia (T-19)")
    bundle = joblib.load(path)            # dopiero po weryfikacji sumy kontrolnej
    if bundle["features"] != feature_names() or bundle["signals"] != {m: METRICS[m][0] for m in METRIC_IDS}:
        raise SystemExit("model uczony na innych cechach lub zapytaniach niż ten kod — wymagany ponowny trening")
    bundle["sha256"] = sha
    return bundle


def assess(prom: Prometheus, bundle: dict, now: float) -> float:
    end = now - (now % C.STEP_S)                      # siatka 15 s, jak w eksporcie
    start = end - C.LOOKBACK_S
    series = {m: prom.range_on_grid(METRICS[m][0], start, end, C.STEP_S) for m in METRIC_IDS}
    X = compute_features(series)[-1:]
    raw = bundle["model"].predict_proba(X)[:, 1]
    return float(bundle["calibrator"].predict(raw)[0])


def main() -> int:
    logging.basicConfig(level=logging.INFO,
                        format='{"czas":"%(asctime)s","poziom":"%(levelname)s","komunikat":"%(message)s"}')
    model_dir = Path(os.environ.get("FENIKS_MODEL_DIR", "/srv/model"))
    prom = Prometheus(os.environ.get("FENIKS_PROMETHEUS_URL", "http://prometheus:9090"), timeout_s=5.0)
    interval = float(os.environ.get("FENIKS_PREDICTOR_INTERVAL_S", C.STEP_S))
    bundle = load_model(model_dir)
    INFO.labels(bundle["version"], bundle["sha256"]).set(1)
    THETA.labels("edge").set(bundle["theta"])
    start_http_server(int(os.environ.get("FENIKS_PREDICTOR_PORT", "8000")))
    log.info("model %s (sha256 %s…), θ = %.2f, ocena co %.0f s", bundle["version"], bundle["sha256"][:12],
             bundle["theta"], interval)

    stop = False

    def _stop(*_):
        nonlocal stop
        stop = True
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)

    while not stop:
        t0 = time.time()
        try:
            with INFER.time():
                risk = assess(prom, bundle, t0)
            RISK.labels("edge").set(risk)
            LAST_RUN.set(time.time())
        except (OSError, RuntimeError, ValueError) as e:     # Prometheus niedostępny, błąd zapytania
            ERRORS.labels(type(e).__name__).inc()
            log.warning("ocena nieudana: %s", e)
        time.sleep(max(0.0, interval - (time.time() - t0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
