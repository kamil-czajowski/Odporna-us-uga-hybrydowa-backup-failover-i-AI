#!/usr/bin/env python3
"""rpo-probe — zapisy kontrolne przez bramę do pomiaru RTO/RPO (US-44; dokument 06, rozdział 8).

Co `FENIKS_PROBE_INTERVAL` sekund (domyślnie 1) wysyła `POST /api/v1/heartbeat` z rosnącym numerem
`seq` i identyfikatorem przebiegu `run_id` (nowy przy każdym starcie). Zapis jest potwierdzony, gdy
przyjdzie 2xx — API odpowiada po zatwierdzeniu transakcji. Każda próba to jeden wiersz JSON na
stdout (`docker compose logs rpo-probe`): seq, czas wysłania, status, czas potwierdzenia, ośrodek.
Czasy w UTC z milisekundami, z zegara hosta (ograniczenie L-08).

Metryki Prometheusa na :9101 (sieć net-mgmt): ostatni potwierdzony zapis, ośrodek, liczniki prób.
Tylko biblioteka standardowa; TLS weryfikowany lokalnym CA, nazwa `gateway` w SAN certyfikatu bramy.
"""
from __future__ import annotations

import datetime as dt
import http.server
import json
import os
import signal
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request

URL = os.environ.get("FENIKS_PROBE_URL", "https://gateway/api/v1/heartbeat")
INTERVAL = float(os.environ.get("FENIKS_PROBE_INTERVAL", "1"))
TIMEOUT = float(os.environ.get("FENIKS_PROBE_TIMEOUT", "2"))
KEY_FILE = os.environ.get("FENIKS_PROBE_KEY_FILE", "/run/secrets/api_key_rpo_probe")
CA_FILE = os.environ.get("FENIKS_PROBE_CA_FILE", "/run/secrets/ca.crt")
METRICS_HOST = os.environ.get("FENIKS_PROBE_METRICS_HOST", "0.0.0.0")
METRICS_PORT = int(os.environ.get("FENIKS_PROBE_METRICS_PORT", "9101"))


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class State:
    def __init__(self, run_id: str) -> None:
        self.lock = threading.Lock()
        self.run_id = run_id
        self.ok = 0
        self.err = 0
        self.last_seq = 0
        self.last_ok_ts = 0.0
        self.last_site = ""
        self.up = 0
        self.latency = 0.0

    def metrics(self) -> str:
        with self.lock:
            lines = [
                "# HELP feniks_probe_up 1, gdy ostatni zapis kontrolny został potwierdzony",
                "# TYPE feniks_probe_up gauge",
                f"feniks_probe_up {self.up}",
                "# HELP feniks_probe_attempts_total próby zapisu kontrolnego według wyniku",
                "# TYPE feniks_probe_attempts_total counter",
                f'feniks_probe_attempts_total{{result="ok"}} {self.ok}',
                f'feniks_probe_attempts_total{{result="error"}} {self.err}',
                "# HELP feniks_probe_last_success_timestamp_seconds czas ostatniego potwierdzonego zapisu",
                "# TYPE feniks_probe_last_success_timestamp_seconds gauge",
                f"feniks_probe_last_success_timestamp_seconds {self.last_ok_ts:.3f}",
                "# HELP feniks_probe_last_confirmed_seq numer ostatniego potwierdzonego zapisu",
                "# TYPE feniks_probe_last_confirmed_seq gauge",
                f"feniks_probe_last_confirmed_seq {self.last_seq}",
                "# HELP feniks_probe_latency_seconds czas ostatniej udanej próby",
                "# TYPE feniks_probe_latency_seconds gauge",
                f"feniks_probe_latency_seconds {self.latency:.4f}",
                "# HELP feniks_probe_site ośrodek, który przyjął ostatni potwierdzony zapis",
                "# TYPE feniks_probe_site gauge",
            ]
            for site in ("edge", "dr"):
                lines.append(f'feniks_probe_site{{active="{site}"}} {1 if self.last_site == site else 0}')
            return "\n".join(lines) + "\n"


def serve_metrics(state: State) -> None:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 — nazwa wymagana przez http.server
            if self.path != "/metrics":
                self.send_error(404)
                return
            data = state.metrics().encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):  # bez logu dostępu — stdout to log zapisów kontrolnych
            pass

    srv = http.server.ThreadingHTTPServer((METRICS_HOST, METRICS_PORT), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()


def main() -> int:
    key = open(KEY_FILE).read().strip()
    ctx = ssl.create_default_context(cafile=CA_FILE)
    run_id = now().strftime("%Y-%m-%dT%H-%M-%SZ")
    state = State(run_id)
    serve_metrics(state)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    print(json.dumps({"zdarzenie": "start", "run_id": run_id, "url": URL, "interwal_s": INTERVAL}), flush=True)

    seq = 0
    next_at = time.monotonic()
    while not stop.is_set():
        seq += 1
        sent = now()
        rec = {"run_id": run_id, "seq": seq, "sent": iso(sent)}
        payload = json.dumps({"run_id": run_id, "seq": seq, "sent_at": iso(sent)}).encode()
        req = urllib.request.Request(URL, data=payload, method="POST",
                                     headers={"Content-Type": "application/json", "X-API-Key": key})
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx) as resp:
                body = json.loads(resp.read() or b"{}")
                rec.update(status=resp.status, confirmed=iso(now()), site=body.get("site"),
                           committed_at=body.get("committed_at"))
        except urllib.error.HTTPError as e:
            rec.update(status=e.code, error=f"HTTP {e.code}")
        except Exception as e:  # noqa: BLE001 — każdy błąd sieci to nieudana próba, sonda działa dalej
            rec.update(status=0, error=f"{type(e).__name__}: {e}"[:200])
        ok = 200 <= rec["status"] < 300
        with state.lock:
            if ok:
                state.ok += 1
                state.up = 1
                state.last_seq = seq
                state.last_ok_ts = time.time()
                state.last_site = rec.get("site") or ""
                state.latency = time.monotonic() - t0
            else:
                state.err += 1
                state.up = 0
        print(json.dumps(rec, ensure_ascii=False), flush=True)
        next_at += INTERVAL
        delay = next_at - time.monotonic()
        if delay < 0:  # próba trwała dłużej niż interwał (timeout) — bez nadrabiania zaległych
            next_at = time.monotonic()
            delay = 0
        stop.wait(delay)
    print(json.dumps({"zdarzenie": "koniec", "run_id": run_id, "ostatni_seq": seq}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
