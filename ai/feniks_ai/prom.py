"""Minimalny klient HTTP API Prometheusa (query, query_range) — tylko biblioteka standardowa."""

from __future__ import annotations

import json
import math
import urllib.parse
import urllib.request

import numpy as np


class Prometheus:
    def __init__(self, url: str, timeout_s: float = 10.0):
        self.url = url.rstrip("/")
        self.timeout_s = timeout_s

    def _get(self, path: str, params: dict) -> dict:
        req = f"{self.url}{path}?{urllib.parse.urlencode(params)}"
        with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:   # noqa: S310 — adres z konfiguracji
            body = json.load(resp)
        if body.get("status") != "success":
            raise RuntimeError(f"Prometheus: {body.get('error', body)}")
        return body["data"]

    def query(self, expr: str, at: float | None = None) -> list[dict]:
        params = {"query": expr}
        if at is not None:
            params["time"] = f"{at:.3f}"
        return self._get("/api/v1/query", params)["result"]

    def range_on_grid(self, expr: str, start: float, end: float, step: float) -> np.ndarray:
        """Wartości zapytania na siatce start, start+step, …, <= end (NaN tam, gdzie brak próbki).
        Zapytanie musi zwracać co najwyżej jeden szereg (agregacja w PromQL)."""
        n = int(math.floor((end - start) / step + 1e-9)) + 1
        out = np.full(n, np.nan)
        data = self._get("/api/v1/query_range",
                         {"query": expr, "start": f"{start:.3f}", "end": f"{start + (n - 1) * step:.3f}",
                          "step": f"{step:g}"})["result"]
        if len(data) > 1:
            raise RuntimeError(f"zapytanie zwraca {len(data)} szeregów (oczekiwany jeden): {expr}")
        for ts, val in (data[0]["values"] if data else []):
            i = int(round((float(ts) - start) / step))
            if 0 <= i < n:
                v = float(val)
                out[i] = v if math.isfinite(v) else np.nan
        return out
