"""FUN-05 i spójność danych syntetycznych (US-13, FR-02): determinizm złotej sumy, ograniczenia schematu
(db/init/20-schema.sql) i reguły API (app/feniks_app/models.py), zakres złotej sumy i skrypt ładowania.

Ładowanie do prawdziwej bazy i porównanie sumy z bazą sprawdza sam skrypt po każdym `make seed`.
"""
from __future__ import annotations

import collections
import dataclasses
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import seed

ROOT = Path(__file__).resolve().parents[2]
SEED_PY = ROOT / "scripts" / "seed.py"
SCHEMA = (ROOT / "db" / "init" / "20-schema.sql").read_text(encoding="utf-8")
SKU_PATTERN = re.search(r"sku ~ '([^']+)'", SCHEMA).group(1)
STATUSES = set(re.findall(r"'(\w+)'", re.search(r"status IN \(([^)]*)\)", SCHEMA).group(1)))

SMALL = {"customers": 60, "products": 40, "orders": 1500}  # do testów determinizmu wystarczy mały zbiór
# Wartości regresyjne: każda zmiana generatora lub definicji sumy zmienia złotą sumę — wtedy trzeba
# świadomie zaktualizować te wartości, opis w docs/12 (rozdział 5) i zasilić bazy od nowa.
GOLDEN_42_SMALL = "f439ccfbea7b075629c1d12574c31b8c068879c8449c90e38b8f8c72b971ce80"
GOLDEN_42_DEFAULT = "acae3e380763962be279e86e67b88eafc781d54295f397073bbe5c58a76c08cd"
CHECKSUM_LINE = re.compile(r"^złota suma kontrolna: ([0-9a-f]{64})$", re.MULTILINE)


def _golden(ds: seed.Dataset) -> str:
    return seed.golden_checksum(seed.render(ds).golden)


def _dry_run(*args: str, hashseed: str) -> str:
    env = {**os.environ, "PYTHONHASHSEED": hashseed, "PYTHONIOENCODING": "utf-8"}
    r = subprocess.run([sys.executable, str(SEED_PY), "--dry-run", *args], capture_output=True, encoding="utf-8",
                       env=env, cwd=ROOT, timeout=120, check=False)
    assert r.returncode == 0, r.stderr
    found = CHECKSUM_LINE.findall(r.stdout)
    assert len(found) == 1, r.stdout
    return found[0]


@pytest.fixture(scope="module")
def ds() -> seed.Dataset:
    """Średni zbiór: wszystkie statusy (także z ostatnich 3 dni okna) i kilka tysięcy pozycji."""
    return seed.generate(42, customers=300, products=120, orders=4000)


# ------------------------------------------------------------------ FUN-05: powtarzalność


def test_fun05_dwa_uruchomienia_z_ziarnem_42_daja_te_sama_zlota_sume():
    # dwa osobne procesy z różnym PYTHONHASHSEED — wynik nie może zależeć od kolejności w zbiorach
    args = ["--seed", "42", *(f"--{k}={v}" for k, v in SMALL.items())]
    first, second = _dry_run(*args, hashseed="1"), _dry_run(*args, hashseed="2")
    assert first == second == GOLDEN_42_SMALL


def test_inne_ziarno_daje_inna_sume():
    assert _golden(seed.generate(43, **SMALL)) != _golden(seed.generate(42, **SMALL)) == GOLDEN_42_SMALL


def test_zlota_suma_ziarna_42_przy_domyslnych_licznosciach():
    # wartość z `make seed` w laboratorium — ta sama na macOS, Linuksie i w CI (tylko random() i + − × ÷)
    ds = seed.generate(42)
    assert ds.counts() == {"customers": 2000, "products": 500, "orders": 200_000, "order_items": 593_244}
    assert _golden(ds) == GOLDEN_42_DEFAULT


# ------------------------------------------------------------------ ograniczenia schematu i API


def test_klienci_spelniaja_schemat(ds):
    assert [c[0] for c in ds.customers] == list(range(1, 301))          # IDENTITY: 1…K
    assert len({c[1] for c in ds.customers}) == len(ds.customers)       # nazwy bez powtórzeń
    assert all(1 <= len(name) <= 200 for _, name, _ in ds.customers)
    created = [c[2] for c in ds.customers]
    assert created == sorted(created)
    assert seed.CUSTOMERS_FROM <= created[0] and created[-1] < seed.ORDERS_FROM


def test_produkty_spelniaja_schemat(ds):
    skus = [p[0] for p in ds.products]
    assert skus == sorted(skus) and len(set(skus)) == len(skus)          # klucz główny, kolejność jak w sumie
    assert all(re.match(SKU_PATTERN, s) for s in skus)
    assert all(1 <= len(p[1]) <= 200 for p in ds.products)
    assert all(0 <= p[2] < 10**12 for p in ds.products)                 # numeric(12,2) ≥ 0 (w groszach)
    assert {p[3] for p in ds.products} == {True, False}                 # są też produkty wycofane


def test_zamowienia_spelniaja_schemat(ds):
    assert [o[0] for o in ds.orders] == list(range(1, 4001))
    assert {o[2] for o in ds.orders} == STATUSES
    for oid, customer_id, status, total, created, updated in ds.orders:
        assert 1 <= customer_id <= len(ds.customers)                    # klucz obcy
        assert 0 <= total < 10**14                                      # numeric(14,2) ≥ 0
        assert seed.ORDERS_FROM <= created <= updated < seed.ORDERS_TO, oid
        assert status != "new" or updated == created
    created = [o[4] for o in ds.orders]
    assert created == sorted(created)                                   # identyfikatory rosną z czasem


def test_pozycje_spelniaja_schemat_i_reguly_api(ds):
    prices = {p[0]: p[2] for p in ds.products}
    per_order = collections.defaultdict(list)
    for order_id, line_no, sku, quantity, unit_price in ds.order_items:
        per_order[order_id].append((line_no, sku, quantity, unit_price))
        assert sku in prices and unit_price == prices[sku] >= 0         # klucz obcy, cena z cennika
        assert 1 <= quantity <= 1000
    totals = {o[0]: o[3] for o in ds.orders}
    assert set(per_order) == set(totals)                                # każde zamówienie ma pozycje
    for order_id, lines in per_order.items():
        assert [n for n, *_ in lines] == list(range(1, len(lines) + 1))  # klucz (order_id, line_no)
        assert 1 <= len(lines) <= 50                                    # OrderCreate: 1–50 pozycji
        assert len({sku for _, sku, _, _ in lines}) == len(lines)       # bez powtórzeń SKU
        assert totals[order_id] == sum(q * p for _, _, q, p in lines)   # total jak w API


def test_teksty_bez_znakow_sterujacych(ds):
    texts = [c[1] for c in ds.customers] + [p[1] for p in ds.products]
    assert not [t for t in texts if re.search(r"[\x00-\x1f\x7f\\]", t)]


# ------------------------------------------------------------------ format COPY i zakres złotej sumy


def test_format_wartosci_jak_w_copy_postgresql():
    assert [seed.money(g) for g in (0, 5, 99, 100, 123450)] == ["0.00", "0.05", "0.99", "1.00", "1234.50"]
    assert seed.timestamp(seed.ORDERS_FROM) == "2025-12-01 00:00:00+00"
    assert seed.timestamp(seed.ORDERS_TO - 1) == "2026-11-30 23:59:59+00"
    assert seed.copy_text("a\\b\tc\nd\re") == "a\\\\b\\tc\\nd\\re"


def test_sekcje_zlotej_sumy_maja_kolumny_z_definicji(ds):
    golden = dict(seed.render(ds).golden)
    assert list(golden) == ["customers", "products", "orders", "order_items"]
    for table, columns in (("customers", 3), ("products", 4), ("orders", 4), ("order_items", 5)):
        lines = golden[table].splitlines()
        assert len(lines) == len(getattr(ds, table))
        assert all(line.count("\t") == columns - 1 for line in lines), table
    oid, customer_id, _, total, created, _ = ds.orders[0]
    assert golden["orders"].splitlines()[0] == f"{oid}\t{customer_id}\t{seed.money(total)}\t{seed.timestamp(created)}"


def test_zmiana_statusu_nie_zmienia_sumy_a_zmiana_danych_tak():
    ds = seed.generate(42, **SMALL)
    orders = list(ds.orders)
    oid, customer_id, _, total, created, updated = orders[-1]
    orders[-1] = (oid, customer_id, "cancelled", total, created, updated + 60)   # PATCH /status
    assert _golden(dataclasses.replace(ds, orders=orders)) == GOLDEN_42_SMALL
    orders[-1] = (oid, customer_id, "cancelled", 0, created, updated + 60)       # jak S6: kwota 0
    assert _golden(dataclasses.replace(ds, orders=orders)) != GOLDEN_42_SMALL
    assert _golden(dataclasses.replace(ds, order_items=ds.order_items[:-1])) != GOLDEN_42_SMALL


def test_zapytania_zlotej_sumy_obejmuja_tylko_wygenerowane_wiersze_i_kolumny():
    sql = seed.golden_sql(customers=2000, orders=200_000)
    assert "FROM customers WHERE id <= 2000 ORDER BY id" in sql
    assert "FROM orders WHERE id <= 200000 ORDER BY id" in sql
    assert "WHERE order_id <= 200000 ORDER BY order_id, line_no" in sql
    assert 'ORDER BY sku COLLATE "C"' in sql
    orders_query = next(q for t, q in seed.GOLDEN_QUERIES if t == "orders")
    assert "status" not in orders_query and "updated_at" not in orders_query
    assert [line for line in sql.splitlines() if line.startswith(r"\echo")] == [
        r"\echo customers", r"\echo products", r"\echo orders", r"\echo order_items"]
    for setting in ("client_encoding = 'UTF8'", "DateStyle = 'ISO, YMD'", "TimeZone = 'UTC'", "extra_float_digits"):
        assert setting in sql


# ------------------------------------------------------------------ skrypt ładowania i CLI


def test_skrypt_ladowania_jedna_transakcja_copy_i_sekwencje():
    ds = seed.generate(42, customers=5, products=4, orders=7)
    rendered = seed.render(ds)
    lines = seed.load_sql(ds, rendered, "0" * 64).splitlines()
    copies = [i for i, line in enumerate(lines) if line.startswith("COPY ")]
    assert [lines[i] for i in copies] == [f"COPY {t} ({c}) FROM STDIN;" for t, c in seed.LOAD_COLUMNS]
    for i, (table, _) in zip(copies, seed.LOAD_COLUMNS, strict=True):
        rows = len(getattr(ds, table))
        assert lines[i + 1 + rows] == "\\.", table                       # dane kończy \. po ostatnim wierszu
    assert lines.count("BEGIN;") == 1 and lines[-1] == "COMMIT;"
    assert "IN SHARE ROW EXCLUSIVE MODE" in lines[lines.index("BEGIN;") + 1]
    text = "\n".join(lines)
    assert "setval(pg_get_serial_sequence('public.customers', 'id'), 5)" in text
    assert "setval(pg_get_serial_sequence('public.orders', 'id'), 7)" in text
    assert f"VALUES (42, 5, 4, 7, {len(ds.order_items)}, '{'0' * 64}');" in text


def test_dry_run_nie_laczy_sie_z_baza(capsys):
    args = ["--dry-run", "--psql", "/nie/ma/takiego/psql", *(f"--{k}={v}" for k, v in SMALL.items())]
    assert seed.main(args) == 0
    assert CHECKSUM_LINE.findall(capsys.readouterr().out) == [GOLDEN_42_SMALL]


@pytest.mark.parametrize("args", [["--seed", "-1"], ["--customers", "0"], ["--products", "100000"],
                                  ["--orders", "0"], ["--dry-run", "--verify"], ["--psql", ""]])
def test_bledne_argumenty(args):
    with pytest.raises(SystemExit) as e:
        seed.parse_args(args)
    assert e.value.code == 2


def test_bledy_bazy_koncza_sie_kodem_1(capsys):
    assert seed.main(["--psql", "/nie/ma/takiego/psql"]) == 1
    assert "BŁĄD: nie można uruchomić" in capsys.readouterr().err
