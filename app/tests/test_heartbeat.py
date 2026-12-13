"""US-44: zapisy kontrolne rpo-probe — POST /api/v1/heartbeat (dokument 06, rozdział 8)."""
from __future__ import annotations

import uuid

HB = "/api/v1/heartbeat"
SENT = "2026-12-12T12:00:00Z"


def body(run_id: str, seq: int) -> dict:
    return {"run_id": run_id, "seq": seq, "sent_at": SENT}


def test_heartbeat_201_po_zatwierdzeniu_z_osrodkiem(client):
    run = f"t-{uuid.uuid4().hex[:12]}"
    r = client.post(HB, json=body(run, 1))
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["run_id"] == run and out["seq"] == 1 and out["site"] == "test"  # site z ustawień (conftest)
    assert out["committed_at"]


def test_heartbeat_powtorka_jest_idempotentna(client):
    run = f"t-{uuid.uuid4().hex[:12]}"
    first = client.post(HB, json=body(run, 7)).json()
    again = client.post(HB, json=body(run, 7))
    assert again.status_code == 201
    assert again.json()["committed_at"] == first["committed_at"]


def test_heartbeat_wymaga_klucza(anon_client):
    assert anon_client.post(HB, json=body("t-anon", 1)).status_code == 401


def test_heartbeat_waliduje_dane(client):
    assert client.post(HB, json=body("zły run id!", 1)).status_code == 422
    assert client.post(HB, json=body("t-ok", 0)).status_code == 422
    assert client.post(HB, json={**body("t-ok", 1), "extra": 1}).status_code == 422


def test_heartbeat_na_replice_przed_promocja_503(standby_client):
    r = standby_client.post(HB, json=body("t-standby", 1))
    assert r.status_code == 503
