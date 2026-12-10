"""Metryki Prometheus (dokument 07, rozdział 3) i log dostępu w formacie JSON.

Etykieta `path` to wzorzec trasy (`/api/v1/orders/{order_id}`), nie surowy adres,
żeby liczba szeregów nie rosła z liczbą zamówień. Metryki procesu
(`process_resident_memory_bytes`, `process_cpu_seconds_total`) dostarcza prometheus_client.
"""
from __future__ import annotations

import json
import logging
import time

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Histogram,
    PlatformCollector,
    ProcessCollector,
)
from starlette.types import ASGIApp, Message, Receive, Scope, Send

access_log = logging.getLogger("feniks.access")

REGISTRY = CollectorRegistry(auto_describe=True)
ProcessCollector(registry=REGISTRY)
PlatformCollector(registry=REGISTRY)

HTTP_REQUESTS = Counter(
    "http_requests_total", "Liczba żądań HTTP", ["method", "path", "status"], registry=REGISTRY
)
HTTP_DURATION = Histogram(
    "http_request_duration_seconds",
    "Czas obsługi żądania HTTP",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.5, 5.0),
    registry=REGISTRY,
)
ORDERS_CREATED = Counter(
    "feniks_orders_created_total", "Liczba utworzonych zamówień", registry=REGISTRY
)


class MetricsMiddleware:
    """Czysty ASGI (bez BaseHTTPMiddleware), by nie dokładać narzutu do każdego żądania."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - start
            route = scope.get("route")
            path = getattr(route, "path", None) or "unmatched"
            method = scope["method"]
            HTTP_REQUESTS.labels(method, path, str(status)).inc()
            HTTP_DURATION.labels(method, path).observe(elapsed)
            if path not in ("/metrics", "/health/live"):
                access_log.info(
                    json.dumps(
                        {
                            "method": method,
                            "path": path,
                            "status": status,
                            "duration_ms": round(elapsed * 1000, 2),
                            "scope": scope.get("state", {}).get("required_scope"),
                            # identyfikator klienta z klucza API (US-12), nigdy sam klucz
                            "client": scope.get("state", {}).get("api_client"),
                        },
                        ensure_ascii=False,
                    )
                )
