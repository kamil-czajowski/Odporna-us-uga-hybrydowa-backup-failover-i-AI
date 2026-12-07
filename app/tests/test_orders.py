"""FUN-01…FUN-03 (dokument 09): tworzenie i odczyt, statusy, brak usuwania."""
from __future__ import annotations

import concurrent.futures as cf
from decimal import Decimal

import psycopg
import pytest

from tests.conftest import APP_PASSWORD, PRIMARY_PORT

ORDERS = "/api/v1/orders"


# --- FUN-01: tworzenie i odczyt ---------------------------------------------------------

def test_create_and_read_same_data(client):
    r = client.post(ORDERS, json={"customer_id": 1, "items": [
        {"sku": "KAW-001", "quantity": 2}, {"sku": "HER-002", "quantity": 4}]})
    assert r.status_code == 201
    created = r.json()
    assert r.headers["Location"] == f"{ORDERS}/{created['id']}"
    assert created["status"] == "new"
    assert Decimal(created["total"]) == Decimal("149.80")  # 2*49,90 + 4*12,50
    assert [(i["sku"], i["quantity"], Decimal(i["unit_price"])) for i in created["items"]] == [
        ("KAW-001", 2, Decimal("49.90")), ("HER-002", 4, Decimal("12.50"))]

    got = client.get(f"{ORDERS}/{created['id']}")
    assert got.status_code == 200
    assert got.json() == created


@pytest.mark.parametrize("payload", [
    {"customer_id": 1, "items": []},                                          # pusta lista
    {"customer_id": 1},                                                       # brak items
    {"items": [{"sku": "KAW-001", "quantity": 1}]},                           # brak klienta
    {"customer_id": 0, "items": [{"sku": "KAW-001", "quantity": 1}]},         # id < 1
    {"customer_id": 1, "items": [{"sku": "KAW-001", "quantity": 0}]},         # ilość 0
    {"customer_id": 1, "items": [{"sku": "KAW-001", "quantity": 1001}]},      # ilość > limitu
    {"customer_id": 1, "items": [{"sku": "KAW-001", "quantity": 1.5}]},       # ilość ułamkowa
    {"customer_id": 1, "items": [{"sku": "zły sku!", "quantity": 1}]},        # wzorzec sku
    {"customer_id": 1, "items": [{"sku": "KAW-001", "quantity": 1},
                                 {"sku": "KAW-001", "quantity": 2}]},          # duplikat sku
    {"customer_id": 1, "status": "shipped",
     "items": [{"sku": "KAW-001", "quantity": 1}]},                           # nadmiarowe pole
    {"customer_id": 1, "items": [{"sku": "KAW-001", "quantity": 1}] * 51},    # za dużo pozycji
])
def test_invalid_payload_is_422(client, payload):
    assert client.post(ORDERS, json=payload).status_code == 422


def test_unknown_customer_or_product_is_422_and_nothing_is_written(client):
    before = client.get(ORDERS, params={"limit": 1}).json()["items"]
    r = client.post(ORDERS, json={"customer_id": 999, "items": [{"sku": "KAW-001", "quantity": 1}]})
    assert r.status_code == 422 and "klient" in r.json()["detail"]
    for sku in ("NIE-MA", "OLD-999"):  # nieistniejący i wycofany
        r = client.post(ORDERS, json={"customer_id": 1, "items": [{"sku": sku, "quantity": 1}]})
        assert r.status_code == 422 and sku in r.json()["detail"]
    assert client.get(ORDERS, params={"limit": 1}).json()["items"] == before


def test_get_missing_order_is_404_and_bad_id_is_422(client):
    assert client.get(f"{ORDERS}/987654321").status_code == 404
    assert client.get(f"{ORDERS}/abc").status_code == 422


def test_list_filters_and_cursor_pagination(client, new_order):
    mine = [new_order(customer_id=2)["id"] for _ in range(5)]
    client.patch(f"{ORDERS}/{mine[0]}/status", json={"status": "confirmed"})

    page1 = client.get(ORDERS, params={"customer_id": 2, "limit": 2}).json()
    assert [o["id"] for o in page1["items"]] == mine[::-1][:2]  # od najnowszych
    assert page1["next_before_id"] == page1["items"][-1]["id"]
    page2 = client.get(ORDERS, params={"customer_id": 2, "limit": 2,
                                       "before_id": page1["next_before_id"]}).json()
    assert [o["id"] for o in page2["items"]] == mine[::-1][2:4]
    last = client.get(ORDERS, params={"customer_id": 2, "limit": 2,
                                      "before_id": page2["next_before_id"]}).json()
    assert [o["id"] for o in last["items"]] == [mine[0]]
    assert last["next_before_id"] is None

    confirmed = client.get(ORDERS, params={"customer_id": 2, "status": "confirmed"}).json()
    assert [o["id"] for o in confirmed["items"]] == [mine[0]]
    assert client.get(ORDERS, params={"status": "nieznany"}).status_code == 422
    assert client.get(ORDERS, params={"limit": 201}).status_code == 422


# --- FUN-02: statusy ---------------------------------------------------------------------

def _set(client, oid, status):
    return client.patch(f"{ORDERS}/{oid}/status", json={"status": status})


def test_happy_path_new_confirmed_shipped(client, new_order):
    oid = new_order()["id"]
    created_at = client.get(f"{ORDERS}/{oid}").json()["created_at"]
    r = _set(client, oid, "confirmed")
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert r.json()["updated_at"] >= created_at and r.json()["created_at"] == created_at
    r = _set(client, oid, "shipped")
    assert r.status_code == 200 and r.json()["status"] == "shipped"
    assert client.get(f"{ORDERS}/{oid}").json()["status"] == "shipped"  # zapis trwały


@pytest.mark.parametrize("path", [["cancelled"], ["confirmed", "cancelled"]])
def test_cancel_is_a_status_change(client, new_order, path):
    oid = new_order()["id"]
    for s in path:
        assert _set(client, oid, s).status_code == 200
    got = client.get(f"{ORDERS}/{oid}")
    assert got.status_code == 200 and got.json()["status"] == "cancelled"  # nadal istnieje


@pytest.mark.parametrize("setup,target", [
    ([], "shipped"),                              # new -> shipped (pominięte potwierdzenie)
    ([], "new"),                                  # powrót do new
    (["confirmed"], "new"),
    (["confirmed"], "confirmed"),                 # ten sam status
    (["confirmed", "shipped"], "cancelled"),      # wysłanego nie anulujemy
    (["confirmed", "shipped"], "confirmed"),
    (["cancelled"], "confirmed"),                 # stan końcowy
    (["cancelled"], "cancelled"),
])
def test_forbidden_transition_is_409_and_state_unchanged(client, new_order, setup, target):
    oid = new_order()["id"]
    for s in setup:
        assert _set(client, oid, s).status_code == 200
    before = client.get(f"{ORDERS}/{oid}").json()
    r = _set(client, oid, target)
    assert r.status_code == 409 and "->" in r.json()["detail"]
    assert client.get(f"{ORDERS}/{oid}").json() == before


def test_status_errors(client):
    assert _set(client, 987654321, "confirmed").status_code == 404
    assert _set(client, 1, "wyslane").status_code == 422
    assert client.patch(f"{ORDERS}/1/status", json={}).status_code == 422
    assert client.patch(f"{ORDERS}/1/status", json={"status": "confirmed", "x": 1}).status_code == 422


def test_concurrent_status_changes_exactly_one_wins(client, new_order):
    oid = new_order()["id"]
    with cf.ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(lambda _: _set(client, oid, "confirmed").status_code, range(8)))
    assert sorted(codes) == [200] + [409] * 7


# --- FUN-03: brak usuwania ---------------------------------------------------------------

def test_api_has_no_delete(client, new_order):
    oid = new_order()["id"]
    assert client.delete(f"{ORDERS}/{oid}").status_code == 405
    assert client.delete(ORDERS).status_code == 405
    assert client.get(f"{ORDERS}/{oid}").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert not any("delete" in ops for ops in paths.values())


@pytest.mark.parametrize("sql", [
    "DELETE FROM orders",
    "DELETE FROM order_items",
    "TRUNCATE orders CASCADE",
    "DROP TABLE orders",
    "CREATE TABLE x (a int)",
])
def test_app_rw_cannot_delete_or_ddl(cluster, sql):
    with psycopg.connect(host="127.0.0.1", port=PRIMARY_PORT, dbname="orders", user="app_rw",
                         password=APP_PASSWORD, sslmode="disable") as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(sql)
