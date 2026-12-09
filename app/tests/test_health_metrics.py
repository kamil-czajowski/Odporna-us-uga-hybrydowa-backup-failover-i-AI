"""FUN-04 (dokument 09) i metryki: zdrowie zależy od zapisywalności bazy."""
from __future__ import annotations

import re

from fastapi.testclient import TestClient
from feniks_app.main import create_app

from tests.conftest import AUTH, PRIMARY_PORT, make_settings


def test_live_does_not_need_database(dead_client):
    r = dead_client.get("/health/live")
    assert r.status_code == 200 and r.json() == {"status": "live"}


def test_ready_200_on_primary(client):
    r = client.get("/health/ready")
    assert r.status_code == 200 and r.json() == {"status": "ready"}


def test_ready_503_on_replica_in_recovery(standby_client):
    r = standby_client.get("/health/ready")
    assert r.status_code == 503
    assert "odtwarzania" in r.json()["reason"]
    assert standby_client.get("/health/live").status_code == 200  # żyje, tylko niegotowa


def test_write_on_replica_in_recovery_is_503_like_ready(standby_client):
    # Zapis bezpośrednio do app-standby przed promocją: 503 z powodem z /health/ready, nie 500.
    ready = standby_client.get("/health/ready").json()
    r = standby_client.post("/api/v1/orders", json={"customer_id": 1, "items": [{"sku": "KAW-001", "quantity": 1}]})
    assert r.status_code == 503
    assert r.json() == {"status": "not_ready", "reason": ready["reason"]}
    assert "odtwarzania" in r.json()["reason"]
    r = standby_client.patch("/api/v1/orders/1/status", json={"status": "confirmed"})
    assert r.status_code == 503 and r.json() == {"status": "not_ready", "reason": ready["reason"]}
    assert standby_client.get("/api/v1/orders", params={"limit": 1}).status_code == 200  # odczyt działa


def test_ready_503_when_database_unreachable(dead_client):
    r = dead_client.get("/health/ready")
    assert r.status_code == 503 and r.json()["status"] == "not_ready"


def test_ready_503_when_database_is_read_only(cluster):
    # Ustawienie roli obowiązuje nowe połączenia, więc aplikację startujemy po zmianie.
    cluster.psql(PRIMARY_PORT, "ALTER ROLE app_rw SET default_transaction_read_only = on")
    try:
        with TestClient(create_app(make_settings(PRIMARY_PORT)), headers=AUTH) as c:
            r = c.get("/health/ready")
            assert r.status_code == 503 and "tylko do odczytu" in r.json()["reason"]
            w = c.post("/api/v1/orders", json={"customer_id": 1, "items": [{"sku": "KAW-001", "quantity": 1}]})
            assert w.status_code == 503 and w.json() == r.json()  # zapis: ten sam powód co /health/ready
    finally:
        cluster.psql(PRIMARY_PORT, "ALTER ROLE app_rw RESET default_transaction_read_only")
    with TestClient(create_app(make_settings(PRIMARY_PORT))) as c:
        assert c.get("/health/ready").status_code == 200


def test_metrics_exposed_with_route_templates(client, new_order):
    def counter(name: str) -> float:
        m = re.search(rf"^{name} (\S+)$", client.get("/metrics").text, re.MULTILINE)
        return float(m.group(1)) if m else 0.0

    before = counter("feniks_orders_created_total")
    oid = new_order()["id"]
    client.get(f"/api/v1/orders/{oid}")
    client.get("/api/v1/orders/987654321")
    text = client.get("/metrics").text

    assert counter("feniks_orders_created_total") == before + 1
    assert 'http_requests_total{method="POST",path="/api/v1/orders",status="201"}' in text
    # etykieta to wzorzec trasy, nie konkretny identyfikator (kontrola liczby szeregów)
    assert 'path="/api/v1/orders/{order_id}",status="404"' in text
    assert f'path="/api/v1/orders/{oid}"' not in text
    assert "http_request_duration_seconds_bucket" in text
    assert "process_resident_memory_bytes" in text
    assert "process_cpu_seconds_total" in text


def test_openapi_documents_endpoints(client):
    spec = client.get("/openapi.json").json()
    assert spec["openapi"].startswith("3.")
    assert {"/api/v1/orders", "/api/v1/orders/{order_id}", "/api/v1/orders/{order_id}/status",
            "/health/live", "/health/ready"} <= set(spec["paths"])
    assert "/metrics" not in spec["paths"]
