"""SEC-01 (dokument 09), część M3: uwierzytelnianie kluczem API (US-12).

Brak klucza, zły i unieważniony klucz → 401; poprawny klucz → 201; `/health/*` i `/metrics` bez
klucza. Klucza nie ma w logach, a app_rw tylko czyta `api_keys`. Do tego wczytywanie skrótów przez
db/init/22-api-keys.sh. Zakresy (403 dla klucza bez zakresu) to Should — US-60, ADR-012 — i nie
są tu sprawdzane.
"""
from __future__ import annotations

import logging
import os
import re
import secrets
import subprocess
from pathlib import Path

import psycopg
import pytest

from tests.conftest import API_KEY, APP_PASSWORD, DB_INIT, PRIMARY_PORT, sha256_hex

ORDERS = "/api/v1/orders"
ORDER = {"customer_id": 1, "items": [{"sku": "KAW-001", "quantity": 1}]}
PROVISION = DB_INIT / "22-api-keys.sh"


def assert_401(r) -> None:
    assert r.status_code == 401, r.text
    assert r.headers["WWW-Authenticate"] == "ApiKey"
    assert "klucz" in r.json()["detail"]


def test_no_key_is_401(anon_client):
    assert_401(anon_client.get(ORDERS))
    assert_401(anon_client.post(ORDERS, json=ORDER))
    assert_401(anon_client.post(ORDERS, json={"zle": "dane"}))  # 401 przed walidacją danych
    assert_401(anon_client.get(ORDERS, headers={"X-API-Key": ""}))


def test_wrong_key_is_401(anon_client):
    # losowy klucz, klucz w złym formacie i skrót poprawnego klucza (to, co leży w bazie)
    for key in (secrets.token_hex(32), "x", sha256_hex(API_KEY)):
        assert_401(anon_client.get(ORDERS, headers={"X-API-Key": key}))


def test_revoked_key_is_401(cluster, anon_client):
    key = secrets.token_hex(32)
    cluster.psql(PRIMARY_PORT, "INSERT INTO api_keys (client, key_sha256, scopes) VALUES "
                 f"('sec01-revoked', '{sha256_hex(key)}', ARRAY['orders:read'])", db="orders")
    assert anon_client.get(ORDERS, headers={"X-API-Key": key}).status_code == 200
    cluster.psql(PRIMARY_PORT, "UPDATE api_keys SET revoked_at = now() WHERE client = 'sec01-revoked'", db="orders")
    assert_401(anon_client.get(ORDERS, headers={"X-API-Key": key}))  # od następnego żądania


def test_valid_key_is_201(anon_client):
    r = anon_client.post(ORDERS, json=ORDER, headers={"X-API-Key": API_KEY})
    assert r.status_code == 201, r.text
    assert anon_client.get(r.headers["Location"], headers={"X-API-Key": API_KEY}).status_code == 200


def test_health_and_metrics_without_key(anon_client):
    assert anon_client.get("/health/live").status_code == 200
    assert anon_client.get("/health/ready").status_code == 200
    assert anon_client.get("/metrics").status_code == 200


def test_every_api_v1_operation_requires_key(anon_client):
    # Każda operacja /api/v1/* z OpenAPI — także dodana później — bez klucza odpowiada 401.
    spec = anon_client.get("/openapi.json").json()
    calls = [(method.upper(), re.sub(r"\{[^}]+\}", "1", path), op)
             for path, ops in spec["paths"].items() if path.startswith("/api/v1/")
             for method, op in ops.items()]
    assert len(calls) >= 4, calls
    for method, path, op in calls:
        assert_401(anon_client.request(method, path))
        assert op.get("security") == [{"ApiKey": []}], (method, path)  # schemat w /docs


def test_key_is_never_logged(anon_client, caplog):
    caplog.set_level(logging.INFO)  # poziom z app_factory
    wrong = secrets.token_hex(32)
    anon_client.get(ORDERS, headers={"X-API-Key": API_KEY})
    anon_client.get(ORDERS, headers={"X-API-Key": wrong})
    for value in (API_KEY, wrong, sha256_hex(API_KEY)):
        assert value not in caplog.text
    assert '"client": "test-client"' in caplog.text  # w logu identyfikator klienta (dokument 05, rozdz. 10)


@pytest.mark.parametrize("sql", [
    "INSERT INTO api_keys (client, key_sha256) VALUES ('intruz', repeat('0', 64))",
    "UPDATE api_keys SET revoked_at = NULL",
    "DELETE FROM api_keys",
])
def test_app_rw_reads_api_keys_but_cannot_change_them(cluster, sql):
    with psycopg.connect(host="127.0.0.1", port=PRIMARY_PORT, dbname="orders", user="app_rw",
                         password=APP_PASSWORD, sslmode="disable") as conn:
        assert conn.execute("SELECT count(*) FROM api_keys").fetchone()[0] >= 1
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(sql)


# --- db/init/22-api-keys.sh: wczytanie skrótów z sekretu api_key_hashes -------------------

def _provision(cluster, hashes: Path, *command: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "PATH": f"{cluster.bin}:{os.environ['PATH']}",
           "POSTGRES_USER": "postgres", "POSTGRES_DB": "orders",
           "PGHOST": str(cluster.sock), "PGPORT": str(PRIMARY_PORT),
           "FENIKS_API_KEY_HASHES_FILE": str(hashes)}
    return subprocess.run(list(command) or ["bash", str(PROVISION)], env=env,
                          capture_output=True, text=True, timeout=60, check=False)


def test_provisioning_script_loads_hashes(cluster, anon_client, tmp_path):
    k1, k2 = secrets.token_hex(32), secrets.token_hex(32)
    hashes = tmp_path / "api_key_hashes"
    hashes.write_text(
        "# skróty kluczy API: <klient> <sha256> <zakresy>\n"
        "\n"
        f"  prov-loadgen {sha256_hex(k1)} orders:read,orders:write  \r\n"   # białe znaki i CRLF
        f"prov-probe\t{sha256_hex(k2)}\tprobe:write\n"
        "prov-zly-wpis ABC probe:write\n"                                    # linia 5: zły skrót
        f"prov-loadgen {sha256_hex(k2)} orders:read"                         # już jest; bez \n
    )
    for _ in range(2):  # drugi przebieg niczego nie zmienia
        r = _provision(cluster, hashes)
        assert r.returncode == 0, r.stderr
        rows = cluster.psql(PRIMARY_PORT, "SELECT client, key_sha256, array_to_string(scopes, ',') "
                            "FROM api_keys WHERE client LIKE 'prov-%' ORDER BY client", db="orders")
        assert rows.splitlines() == [f"prov-loadgen|{sha256_hex(k1)}|orders:read,orders:write",
                                     f"prov-probe|{sha256_hex(k2)}|probe:write"]
    assert "linia 5" in r.stderr and "prov-zly-wpis" not in r.stderr  # bez treści złej linii
    assert sha256_hex(k1) not in r.stdout + r.stderr
    assert anon_client.get(ORDERS, headers={"X-API-Key": k1}).status_code == 200
    assert anon_client.get(ORDERS, headers={"X-API-Key": k2}).status_code == 200


def test_provisioning_script_without_file_warns_and_exits_0(cluster, tmp_path):
    missing = tmp_path / "brak"
    r = _provision(cluster, missing)
    assert r.returncode == 0 and "OSTRZEŻENIE" in r.stderr
    # Obraz postgres wczytuje `.` pliki *.sh bez prawa wykonania — wtedy inicjalizacja musi iść dalej.
    r = _provision(cluster, missing, "bash", "-c", f'set -Eeo pipefail; . "{PROVISION}"; echo dalej')
    assert r.returncode == 0 and r.stdout.strip() == "dalej", r.stderr
