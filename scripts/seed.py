#!/usr/bin/env python3
"""US-13 — generator danych syntetycznych i złota suma kontrolna (FR-02, test FUN-05).

Generuje fikcyjnych klientów firmowych, produkty i zamówienia z 12 miesięcy hurtowni ACME
(dokument 01, rozdział 7; dokument 09, rozdział 4), ładuje je do bazy `orders` w jednej transakcji
(COPY FROM STDIN, po jednym na tabelę) i zapisuje złotą sumę kontrolną w tabeli `seed_info`.
Działa na hoście; wyłącznie biblioteka standardowa Pythona 3.12+.

    python3 scripts/seed.py              # ziarno 42: 2000 klientów, 500 produktów, 200 000 zamówień
    python3 scripts/seed.py --dry-run    # tylko liczności i złota suma, bez bazy (FUN-05)
    python3 scripts/seed.py --verify --psql "docker exec -i -u postgres KONTENER psql -X -d orders"

Polecenie psql (opcja --psql albo zmienna FENIKS_SEED_PSQL) dostaje skrypt SQL na standardowe
wejście i działa w katalogu głównym repozytorium. Domyślne polecenie łączy się z `db-primary` przez
gniazdo lokalne jako `postgres` metodą peer (db/config/pg_hba-edge.conf) — dlatego `-u postgres`:
bez niego `docker compose exec` działa jako root i peer odrzuca połączenie. Z --verify skrypt
niczego nie zapisuje, tylko sprawdza złotą sumę względem `seed_info` (np. na odtworzonej instancji).

Determinizm. Dane zależą wyłącznie od ziarna i liczności: jeden strumień random.Random(ziarno),
stałe daty odniesienia (bez now() w danych), bez iteracji po zbiorach (kolejność zależna od
PYTHONHASHSEED). Losowanie korzysta tylko z random.Random.random() — jedynej metody, której
sekwencję Python gwarantuje między wersjami — oraz z dodawania, mnożenia, dzielenia i int();
bez pow/exp/log, których wynik może się różnić w ostatnim bicie między bibliotekami matematycznymi
systemów. Dlatego to samo ziarno daje te same dane na macOS, Linuksie i w CI.

Złota suma kontrolna (definicja). SHA-256 (zapis szesnastkowy) tekstu UTF-8 z czterech sekcji
w tej kolejności; sekcja to wiersz z nazwą tabeli, a po nim wynik `COPY (zapytanie) TO STDOUT`
(format tekstowy: kolumny rozdzielone tabulatorem, każdy wiersz zakończony \\n) w sesji z
client_encoding = 'UTF8', DateStyle = 'ISO, YMD', TimeZone = 'UTC', extra_float_digits = 3:

    customers    SELECT id, name, created_at FROM customers WHERE id <= K ORDER BY id
    products     SELECT sku, name, unit_price, active FROM products ORDER BY sku COLLATE "C"
    orders       SELECT id, customer_id, total, created_at FROM orders WHERE id <= Z ORDER BY id
    order_items  SELECT order_id, line_no, sku, quantity, unit_price FROM order_items
                 WHERE order_id <= Z ORDER BY order_id, line_no

K i Z to liczby wygenerowanych klientów i zamówień (`seed_info`). Wygenerowane wiersze mają
identyfikatory 1…K i 1…Z, a sekwencje tożsamości ustawiamy za nimi, więc zamówienia utworzone
później przez API do sumy nie wchodzą. Suma pomija kolumny, które API zmienia (`orders.status`
i `orders.updated_at` — PATCH /api/v1/orders/{id}/status), więc zmiana statusu jej nie zmienia;
zmienia ją każda inna zmiana danych historycznych: kwoty, klienta lub produktu, usunięcie zamówienia
albo pozycji. Produkty — wszystkie wiersze (API nie dodaje ani nie zmienia produktów). Tę samą sumę
liczymy z danych w pamięci; po załadowaniu skrypt sprawdza, że obie są równe. Ta definicja służy też
walidacji danych po odtworzeniu z kopii (dokument 06, test odtworzenia i RB-02; dokument 03, rozdział 9).

Ponowne uruchomienie na zasilonej bazie niczego nie dopisuje: gdy jest `seed_info`, skrypt liczy złotą
sumę z bazy, porównuje ją z zapisaną i kończy się kodem 0 (1 — gdy suma albo parametry się nie
zgadzają). Rozpoczęcie od nowa wymaga nowych wolumenów (`docker compose down -v`). Kody wyjścia:
0 — sukces, 1 — błąd lub niezgodność, 2 — błędne argumenty.
"""
from __future__ import annotations

import argparse
import bisect
import calendar
import hashlib
import itertools
import json
import os
import random
import shlex
import subprocess
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PSQL = "docker compose exec -T -u postgres db-primary psql -X -U postgres -d orders -v ON_ERROR_STOP=1"

DAY = 86_400
# Stałe daty odniesienia (UTC): klienci zakładani przez 2 lata przed oknem zamówień, zamówienia
# z 12 miesięcy kończących się przed M3 — zamówienia z API (now()) są zawsze późniejsze.
CUSTOMERS_FROM = calendar.timegm((2023, 12, 1, 0, 0, 0))
ORDERS_FROM = calendar.timegm((2025, 12, 1, 0, 0, 0))
ORDERS_TO = calendar.timegm((2026, 12, 1, 0, 0, 0))  # bez tej chwili

# ------------------------------------------------------------------------------- słowniki
# Klienci firmowi: rodzaj działalności, nazwa własna, forma prawna (6250 kombinacji).
RODZAJE = (
    "Hurtownia", "Drukarnia", "Biuro Rachunkowe", "Zakład Mechaniczny", "Przedsiębiorstwo Budowlane",
    "Pracownia Projektowa", "Sklep Papierniczy", "Kancelaria", "Serwis Komputerowy", "Warsztat Samochodowy",
    "Centrum Logistyczne", "Hotel", "Restauracja", "Szkoła Językowa", "Przychodnia", "Agencja Reklamowa",
    "Studio Graficzne", "Piekarnia", "Stolarnia", "Firma Transportowa", "Księgarnia", "Fabryka Mebli",
    "Odlewnia", "Tartak", "Pralnia",
)
NAZWY = (
    "Alfa", "Beta", "Delta", "Orion", "Zenit", "Atlas", "Nova", "Vega", "Lux", "Polaris", "Jantar", "Wisła",
    "Odra", "Tatry", "Bałtyk", "Mazury", "Sokół", "Orzeł", "Dąb", "Jawor", "Kasztan", "Lipa", "Buk", "Grab",
    "Kometa", "Meteor", "Gwiazda", "Promień", "Iskra", "Bryza", "Fala", "Kotwica", "Kompas", "Horyzont",
    "Perła", "Bursztyn", "Rubin", "Szafir", "Topaz", "Granit", "Bazalt", "Kwarc", "Tytan", "Argon", "Neon",
    "Merkury", "Saturn", "Pegaz", "Hermes", "Junona",
)
FORMY = ("sp. z o.o.", "S.A.", "s.c.", "sp.j.", "sp.k.")

# Produkty: artykuły biurowe i przemysłowe (dokument 01, rozdział 2) — prefiks SKU, nazwa, cena
# bazowa w groszach; do tego seria i opakowanie (540 kombinacji).
KATALOG = (
    ("BIU", "Długopis żelowy", 350), ("BIU", "Ołówek z gumką", 120), ("BIU", "Zakreślacz fluorescencyjny", 390),
    ("BIU", "Marker permanentny", 550), ("BIU", "Segregator A4 75 mm", 990), ("BIU", "Skoroszyt A4", 110),
    ("BIU", "Papier ksero A4 80 g/m² (ryza)", 2490), ("BIU", "Karteczki samoprzylepne 76×76 mm", 420),
    ("BIU", "Zszywacz biurowy", 2400), ("BIU", "Dziurkacz biurowy", 1990), ("BIU", "Koperta C4", 45),
    ("BIU", "Kalkulator biurowy", 3900),
    ("PRZ", "Opaski kablowe 200 mm (worek)", 890), ("PRZ", "Wkręty do drewna 4×40 mm (pudełko)", 1250),
    ("PRZ", "Kołki rozporowe 8 mm (pudełko)", 980), ("PRZ", "Smar uniwersalny 400 ml", 1890),
    ("PRZ", "Klej montażowy 300 ml", 2150), ("PRZ", "Silikon sanitarny 280 ml", 1790),
    ("PRZ", "Pianka montażowa 750 ml", 2790), ("PRZ", "Taśma izolacyjna 19 mm", 390),
    ("PRZ", "Wiertło do metalu 8 mm", 1140), ("PRZ", "Tarcza do cięcia metalu 125 mm", 690),
    ("PRZ", "Przedłużacz 5 m", 3490), ("PRZ", "Latarka warsztatowa LED", 4900),
    ("BHP", "Rękawice robocze powlekane", 490), ("BHP", "Rękawice nitrylowe (pudełko)", 2990),
    ("BHP", "Kask ochronny", 3200), ("BHP", "Okulary ochronne", 1290), ("BHP", "Nauszniki przeciwhałasowe", 3850),
    ("BHP", "Kamizelka odblaskowa", 990), ("BHP", "Półmaska filtrująca FFP2", 320),
    ("BHP", "Obuwie robocze S3", 14900), ("BHP", "Apteczka zakładowa", 8900),
    ("BHP", "Taśma ostrzegawcza 100 m", 1490), ("BHP", "Zatyczki do uszu (para)", 90),
    ("BHP", "Fartuch roboczy", 3990),
    ("CHE", "Płyn do mycia podłóg 5 l", 3290), ("CHE", "Mydło w płynie 5 l", 2750),
    ("CHE", "Ręcznik papierowy ZZ (karton)", 5900), ("CHE", "Papier toaletowy (zgrzewka)", 3990),
    ("CHE", "Worki na odpady 120 l (rolka)", 1290), ("CHE", "Płyn do szyb 750 ml", 890),
    ("CHE", "Środek odtłuszczający 1 l", 2450), ("CHE", "Ściereczka z mikrofibry", 450),
    ("CHE", "Płyn do naczyń 5 l", 2290), ("CHE", "Odświeżacz powietrza", 990),
    ("CHE", "Żel do dezynfekcji rąk 1 l", 1990), ("CHE", "Czyściwo przemysłowe (rolka)", 6900),
    ("OPK", "Karton klapowy 300×200×150 mm", 180), ("OPK", "Karton klapowy 600×400×400 mm", 490),
    ("OPK", "Folia stretch 23 µm (rolka)", 2490), ("OPK", "Taśma pakowa 48 mm", 440),
    ("OPK", "Folia bąbelkowa 1×100 m", 8900), ("OPK", "Koperta bąbelkowa C/13", 70),
    ("OPK", "Taśma pakowa z nadrukiem", 690), ("OPK", "Wypełniacz papierowy (karton)", 7900),
    ("OPK", "Etykiety logistyczne 100×150 mm (rolka)", 2900), ("OPK", "Paleta EUR", 6500),
    ("OPK", "Woreczki strunowe 100×150 mm (100 szt.)", 1190), ("OPK", "Narożniki ochronne (50 szt.)", 1590),
)
SERIE = (("Eko", 80), ("Standard", 100), ("Pro", 150))                         # mnożnik ceny w %
OPAKOWANIA = (("1 szt.", 100), ("opak. 5 szt.", 480), ("opak. 10 szt.", 920))   # mnożnik ceny w %

LINES_WEIGHTS = (24, 26, 19, 12, 8, 5, 3, 3)   # waga liczby pozycji zamówienia: 1, 2, …, 8
UPDATE_DELAY_S = {"confirmed": (600, DAY), "shipped": (DAY, 4 * DAY), "cancelled": (3600, 2 * DAY)}

MAX_CUSTOMERS = len(RODZAJE) * len(NAZWY) * len(FORMY)
MAX_PRODUCTS = len(KATALOG) * len(SERIE) * len(OPAKOWANIA)

# --------------------------------------------------------------------- SQL i złota suma
# Kolumny ładowane przez COPY FROM STDIN (kolejność tabel = kolejność kluczy obcych).
LOAD_COLUMNS = (
    ("customers", "id, name, created_at"),
    ("products", "sku, name, unit_price, active"),
    ("orders", "id, customer_id, status, total, created_at, updated_at"),
    ("order_items", "order_id, line_no, sku, quantity, unit_price"),
)
# Zapytania złotej sumy — definicja z opisu modułu; {customers} i {orders} — liczności z seed_info.
GOLDEN_QUERIES = (
    ("customers", "SELECT id, name, created_at FROM customers WHERE id <= {customers} ORDER BY id"),
    ("products", 'SELECT sku, name, unit_price, active FROM products ORDER BY sku COLLATE "C"'),
    ("orders", "SELECT id, customer_id, total, created_at FROM orders WHERE id <= {orders} ORDER BY id"),
    ("order_items", "SELECT order_id, line_no, sku, quantity, unit_price FROM order_items "
                    "WHERE order_id <= {orders} ORDER BY order_id, line_no"),
)
TABLES = tuple(t for t, _ in LOAD_COLUMNS)

# Początek każdego skryptu: przerwanie przy pierwszym błędzie, bez komunikatów poleceń na stdout
# (wynik COPY TO STDOUT ma być czysty) i ustalony format tekstu niezależny od ustawień serwera.
SESSION = (
    r"\set ON_ERROR_STOP on",
    r"\set QUIET on",
    "SET client_encoding = 'UTF8';",
    "SET DateStyle = 'ISO, YMD';",
    "SET TimeZone = 'UTC';",
    "SET extra_float_digits = 3;",
)

STATE_SQL = r"""
\pset format unaligned
\pset tuples_only on
SELECT to_regclass('public.seed_info') IS NOT NULL AS seed_info_jest \gset
\if :seed_info_jest
SELECT coalesce(jsonb_agg(to_jsonb(s)), '[]') FROM seed_info s;
\else
SELECT 'null';
\endif
SELECT jsonb_build_object('customers', (SELECT count(*) FROM customers), 'products', (SELECT count(*) FROM products),
                          'orders', (SELECT count(*) FROM orders), 'order_items', (SELECT count(*) FROM order_items));
"""

# Ładowanie: blokada zapisów na czas transakcji (API nie wstawi wiersza z identyfikatorem, który
# zaraz załadujemy), ponowne sprawdzenie pustej bazy już pod blokadą, tabela seed_info dostępna
# tylko dla właściciela — domyślne uprawnienia schematu (ALTER DEFAULT PRIVILEGES z ról, docs/05)
# dałyby app_rw prawo zmiany zapisanej sumy.
LOAD_PROLOGUE = r"""
BEGIN;
LOCK TABLE customers, products, orders, order_items IN SHARE ROW EXCLUSIVE MODE;
DO $$
BEGIN
    IF to_regclass('public.seed_info') IS NOT NULL THEN
        RAISE EXCEPTION 'tabela seed_info już istnieje — dane syntetyczne były już ładowane';
    END IF;
    IF EXISTS (SELECT FROM customers) OR EXISTS (SELECT FROM products)
       OR EXISTS (SELECT FROM orders) OR EXISTS (SELECT FROM order_items) THEN
        RAISE EXCEPTION 'tabele customers, products, orders i order_items muszą być puste';
    END IF;
END $$;
CREATE TABLE seed_info (
    seed         bigint      NOT NULL CHECK (seed >= 0),
    customers    integer     NOT NULL,
    products     integer     NOT NULL,
    orders       integer     NOT NULL,
    order_items  integer     NOT NULL,
    checksum     text        NOT NULL CHECK (checksum ~ '^[0-9a-f]{64}$'),
    generated_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE seed_info IS 'Dane syntetyczne (US-13): ziarno, liczności i złota suma kontrolna — scripts/seed.py';
REVOKE ALL ON seed_info FROM PUBLIC;
DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT DISTINCT a.grantee::regrole AS rola
               FROM pg_class c, aclexplode(c.relacl) a
              WHERE c.oid = 'public.seed_info'::regclass AND a.grantee <> 0 AND a.grantee <> c.relowner
    LOOP
        EXECUTE format('REVOKE ALL ON public.seed_info FROM %s', r.rola);
    END LOOP;
END $$;
"""


class SeedError(Exception):
    """Błąd, który kończy skrypt kodem 1 z komunikatem dla operatora."""


# ------------------------------------------------------------------------------ losowanie
class Rng:
    """Strumień random.Random(ziarno); rozkłady zbudowane jawnie na random() (opis modułu)."""

    def __init__(self, seed: int) -> None:
        self.random = random.Random(seed).random

    def integer(self, lo: int, hi: int) -> int:
        """Liczba całkowita z przedziału domkniętego [lo, hi]."""
        return lo + min(int(self.random() * (hi - lo + 1)), hi - lo)

    def pick(self, cumulative: list[int]) -> int:
        """Indeks wylosowany według całkowitych wag skumulowanych."""
        return bisect.bisect_right(cumulative, int(self.random() * cumulative[-1]))

    def weights(self, n: int) -> list[int]:
        """Skumulowane wagi popularności o długim ogonie (od ok. 1000 do 50 000)."""
        return list(itertools.accumulate(int(1000 / (0.02 + self.random())) for _ in range(n)))

    def sample(self, population: int, k: int) -> list[int]:
        """k różnych liczb z range(population) — częściowe tasowanie Fishera–Yatesa."""
        pool = list(range(population))
        for i in range(k):
            j = self.integer(i, population - 1)
            pool[i], pool[j] = pool[j], pool[i]
        return pool[:k]


# ------------------------------------------------------------------------------- dane
@dataclass(frozen=True)
class Dataset:
    """Wygenerowane wiersze. Kwoty w groszach, czasy w sekundach od epoki (UTC)."""

    seed: int
    customers: list[tuple[int, str, int]]                   # id, name, created_at
    products: list[tuple[str, str, int, bool]]              # sku, name, unit_price, active (według sku)
    orders: list[tuple[int, int, str, int, int, int]]       # id, customer_id, status, total, created_at, updated_at
    order_items: list[tuple[int, int, str, int, int]]       # order_id, line_no, sku, quantity, unit_price

    def counts(self) -> dict[str, int]:
        return {t: len(getattr(self, t)) for t in TABLES}


def generate(seed: int, customers: int = 2000, products: int = 500, orders: int = 200_000) -> Dataset:
    """Dane syntetyczne dla ziarna i liczności — zawsze te same (opis modułu: determinizm)."""
    if not (1 <= customers <= MAX_CUSTOMERS and 1 <= products <= MAX_PRODUCTS and orders >= 1):
        raise ValueError(f"liczności poza zakresem: klienci 1…{MAX_CUSTOMERS}, produkty 1…{MAX_PRODUCTS}, "
                         "zamówienia ≥ 1")
    r = Rng(seed)

    # Klienci: różne nazwy, daty założenia rosnące razem z identyfikatorem (jak przy IDENTITY).
    names = r.sample(MAX_CUSTOMERS, customers)
    created = sorted(r.integer(CUSTOMERS_FROM, ORDERS_FROM - 1) for _ in range(customers))
    cust_rows = []
    for cid, (combo, ts) in enumerate(zip(names, created, strict=True), start=1):
        rodzaj, rest = divmod(combo, len(NAZWY) * len(FORMY))
        nazwa, forma = divmod(rest, len(FORMY))
        cust_rows.append((cid, f"{RODZAJE[rodzaj]} {NAZWY[nazwa]} {FORMY[forma]}", ts))

    # Produkty: różne kombinacje katalog × seria × opakowanie, SKU numerowane w obrębie prefiksu;
    # ok. 5% wycofanych (active = false — API odrzuca je w nowych zamówieniach).
    numbers: dict[str, int] = {}
    prod_rows = []
    for combo in r.sample(MAX_PRODUCTS, products):
        item, rest = divmod(combo, len(SERIE) * len(OPAKOWANIA))
        seria, opak = divmod(rest, len(OPAKOWANIA))
        prefix, name, base = KATALOG[item]
        numbers[prefix] = numbers.get(prefix, 0) + 1
        price = base * SERIE[seria][1] * OPAKOWANIA[opak][1] * r.integer(90, 110) // 1_000_000
        prod_rows.append((f"{prefix}-{numbers[prefix]:04d}", f"{name}, seria {SERIE[seria][0]}, {OPAKOWANIA[opak][0]}",
                          max(price, 1), r.random() >= 0.05))
    prod_rows.sort()

    # Zamówienia: czasy z okna 12 miesięcy, identyfikatory rosnące z czasem; klient i produkty według
    # popularności; pozycje bez powtórzeń SKU (jak w API); cena pozycji = cena produktu.
    cust_cum, prod_cum = r.weights(customers), r.weights(products)
    lines_cum = list(itertools.accumulate(LINES_WEIGHTS))
    times = sorted(r.integer(ORDERS_FROM, ORDERS_TO - 1) for _ in range(orders))
    order_rows, item_rows = [], []
    for oid, ts in enumerate(times, start=1):
        customer_id = r.pick(cust_cum) + 1
        k = min(r.pick(lines_cum) + 1, products)
        chosen: list[int] = []
        while len(chosen) < k:
            p = r.pick(prod_cum)
            if p not in chosen:
                chosen.append(p)
        total = 0
        for line_no, p in enumerate(chosen, start=1):
            u = r.random()
            quantity = 1 + int(u / (1.04 - u))       # 1…25, najczęściej 1–3
            sku, _, price, _ = prod_rows[p]
            total += quantity * price
            item_rows.append((oid, line_no, sku, quantity, price))
        status, updated = _status(r, ts)
        order_rows.append((oid, customer_id, status, total, ts, updated))
    return Dataset(seed, cust_rows, prod_rows, order_rows, item_rows)


def _status(r: Rng, created: int) -> tuple[str, int]:
    """Status według wieku zamówienia: z ostatnich 3 dni w toku, starsze zakończone."""
    if ORDERS_TO - created < 3 * DAY:
        x = r.random()
        status = "new" if x < 0.6 else "confirmed" if x < 0.95 else "cancelled"
    else:
        status = "cancelled" if r.random() < 0.05 else "shipped"
    if status == "new":
        return status, created
    lo, hi = UPDATE_DELAY_S[status]
    return status, min(created + r.integer(lo, hi), ORDERS_TO - 1)


# ------------------------------------------------------------------ format tekstowy COPY
_COPY_ESCAPES = str.maketrans({"\\": "\\\\", "\b": "\\b", "\f": "\\f", "\n": "\\n", "\r": "\\r",
                               "\t": "\\t", "\v": "\\v"})


def copy_text(value: str) -> str:
    """Tekst tak, jak zapisuje go COPY w formacie tekstowym (sekwencje z odwrotnym ukośnikiem)."""
    return value.translate(_COPY_ESCAPES)


def money(grosze: int) -> str:
    """numeric(…, 2) tak, jak wypisuje go PostgreSQL: 1234.50, 0.05."""
    return f"{grosze // 100}.{grosze % 100:02d}"


def timestamp(t: int) -> str:
    """timestamptz przy DateStyle = 'ISO, YMD' i TimeZone = 'UTC' (pełne sekundy)."""
    return time.strftime("%Y-%m-%d %H:%M:%S+00", time.gmtime(t))


@dataclass(frozen=True)
class Rendered:
    load: dict[str, str]                 # tabela → wiersze do COPY FROM STDIN
    golden: tuple[tuple[str, str], ...]  # (tabela, wynik zapytania złotej sumy) w kolejności definicji


def render(ds: Dataset) -> Rendered:
    customers = "".join(f"{i}\t{copy_text(n)}\t{timestamp(t)}\n" for i, n, t in ds.customers)
    products = "".join(f"{s}\t{copy_text(n)}\t{money(p)}\t{'t' if a else 'f'}\n" for s, n, p, a in ds.products)
    orders_load, orders_golden = [], []
    for oid, cid, status, total, created, updated in ds.orders:
        c, t = timestamp(created), money(total)
        orders_load.append(f"{oid}\t{cid}\t{status}\t{t}\t{c}\t{timestamp(updated)}\n")
        orders_golden.append(f"{oid}\t{cid}\t{t}\t{c}\n")
    items = "".join(f"{o}\t{n}\t{s}\t{q}\t{money(p)}\n" for o, n, s, q, p in ds.order_items)
    load = {"customers": customers, "products": products, "orders": "".join(orders_load), "order_items": items}
    golden = (("customers", customers), ("products", products), ("orders", "".join(orders_golden)),
              ("order_items", items))
    return Rendered(load, golden)


def golden_checksum(sections: Iterable[tuple[str, str]]) -> str:
    """SHA-256 sekcji złotej sumy: wiersz z nazwą tabeli, potem wiersze COPY (opis modułu)."""
    h = hashlib.sha256()
    for table, text in sections:
        h.update(f"{table}\n".encode())
        h.update(text.encode())
    return h.hexdigest()


def golden_sql(customers: int, orders: int) -> str:
    """Skrypt psql, którego wyjście to dokładnie tekst złotej sumy (spójny odczyt w jednej transakcji)."""
    lines = [*SESSION, "BEGIN ISOLATION LEVEL REPEATABLE READ, READ ONLY;"]
    for table, query in GOLDEN_QUERIES:
        lines += [rf"\echo {table}", f"COPY ({query.format(customers=int(customers), orders=int(orders))}) TO STDOUT;"]
    lines.append("COMMIT;")
    return "\n".join(lines) + "\n"


def load_sql(ds: Dataset, rendered: Rendered, checksum: str) -> str:
    """Skrypt psql ładujący dane w jednej transakcji (dane COPY w tym samym strumieniu wejścia)."""
    n = ds.counts()
    parts = [*SESSION, LOAD_PROLOGUE.strip()]
    for table, columns in LOAD_COLUMNS:
        parts += [f"COPY {table} ({columns}) FROM STDIN;", rendered.load[table] + "\\."]
    parts += [
        # COPY zapisuje podane identyfikatory, ale nie przesuwa sekwencji tożsamości — bez tego
        # pierwsze zamówienie z API dostałoby id = 1 i naruszyło klucz główny.
        f"SELECT setval(pg_get_serial_sequence('public.customers', 'id'), {n['customers']}) AS seq_customers, "
        f"setval(pg_get_serial_sequence('public.orders', 'id'), {n['orders']}) AS seq_orders \\gset",
        "INSERT INTO seed_info (seed, customers, products, orders, order_items, checksum) "
        f"VALUES ({int(ds.seed)}, {n['customers']}, {n['products']}, {n['orders']}, {n['order_items']}, '{checksum}');",
        "ANALYZE customers, products, orders, order_items, seed_info;",
        "COMMIT;",
    ]
    return "\n".join(parts) + "\n"


# ------------------------------------------------------------------------------- psql
def run_psql(cmd: list[str], script: str, *, timeout: float) -> bytes:
    """Uruchamia polecenie psql ze skryptem na stdin; zwraca stdout, błąd → SeedError."""
    try:
        r = subprocess.run(cmd, input=script.encode(), capture_output=True, cwd=ROOT, timeout=timeout, check=False)
    except FileNotFoundError as e:
        raise SeedError(f"nie można uruchomić {cmd[0]!r}: {e.strerror}") from e
    except subprocess.TimeoutExpired as e:
        raise SeedError(f"polecenie psql nie zakończyło się w {timeout:.0f} s") from e
    if r.returncode != 0:
        err = r.stderr.decode(errors="replace").strip()[-3000:]
        raise SeedError(f"polecenie psql zakończyło się kodem {r.returncode}:\n{err}")
    return r.stdout


def db_state(cmd: list[str]) -> tuple[list[dict] | None, dict[str, int]]:
    """(wiersze seed_info albo None, gdy tabeli nie ma; liczby wierszy tabel usługi)."""
    out = run_psql(cmd, "\n".join(SESSION) + STATE_SQL, timeout=120).decode()
    lines = [line for line in out.splitlines() if line.strip()]
    if len(lines) != 2:
        raise SeedError(f"nieoczekiwany wynik zapytania o stan bazy:\n{out[-2000:]}")
    return json.loads(lines[0]), json.loads(lines[1])


def db_golden(cmd: list[str], customers: int, orders: int) -> tuple[str, dict[str, int]]:
    """Złota suma policzona z bazy i liczba wierszy w każdej sekcji (do diagnozy niezgodności)."""
    out = run_psql(cmd, golden_sql(customers, orders), timeout=1800)
    rows: dict[str, int] = {}
    section = None
    for line in out.split(b"\n")[:-1]:
        if b"\t" not in line:          # wiersz nagłówka sekcji (dane mają co najmniej dwie kolumny)
            section = line.decode(errors="replace")
            rows[section] = 0
        elif section is not None:
            rows[section] += 1
    return hashlib.sha256(out).hexdigest(), rows


# ------------------------------------------------------------------------------ CLI
def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="seed.py",
        description="Dane syntetyczne FENIKS i złota suma kontrolna (US-13). Szczegóły: opis w pliku.",
    )
    p.add_argument("--seed", type=int, default=42, help="ziarno generatora (domyślnie 42)")
    p.add_argument("--customers", type=int, default=2000, help="liczba klientów (domyślnie 2000)")
    p.add_argument("--products", type=int, default=500, help="liczba produktów (domyślnie 500)")
    p.add_argument("--orders", type=int, default=200_000, help="liczba zamówień (domyślnie 200000)")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true",
                      help="tylko liczności i złota suma, bez połączenia z bazą (FUN-05)")
    mode.add_argument("--verify", action="store_true",
                      help="tylko sprawdź złotą sumę w bazie względem seed_info, bez zapisu (np. odtworzona instancja)")
    p.add_argument("--psql", default=os.environ.get("FENIKS_SEED_PSQL") or DEFAULT_PSQL,
                   help="polecenie psql czytające skrypt ze stdin, uruchamiane w katalogu głównym repozytorium "
                        f"(domyślnie zmienna FENIKS_SEED_PSQL albo: {DEFAULT_PSQL})")
    args = p.parse_args(argv)
    if not 0 <= args.seed < 2**63:
        p.error("--seed: liczba całkowita z zakresu 0…2^63−1")
    if not 1 <= args.customers <= MAX_CUSTOMERS:
        p.error(f"--customers: 1…{MAX_CUSTOMERS}")
    if not 1 <= args.products <= MAX_PRODUCTS:
        p.error(f"--products: 1…{MAX_PRODUCTS}")
    if args.orders < 1:
        p.error("--orders: co najmniej 1")
    args.psql_cmd = shlex.split(args.psql)
    if not args.psql_cmd:
        p.error("--psql: puste polecenie")
    return args


def _counts_line(counts: dict[str, int]) -> str:
    return (f"klienci {counts['customers']}, produkty {counts['products']}, zamówienia {counts['orders']}, "
            f"pozycje {counts['order_items']}")


def _verify_seeded(args: argparse.Namespace, rows: list[dict]) -> int:
    """Baza już zasilona: nic nie ładujemy, sprawdzamy złotą sumę z seed_info."""
    if len(rows) != 1:
        raise SeedError(f"seed_info powinna mieć dokładnie jeden wiersz, ma {len(rows)}")
    info = rows[0]
    print(f"Baza ma już dane syntetyczne (seed_info: ziarno {info['seed']}, {_counts_line(info)}, "
          f"załadowane {info['generated_at']}) — nic nie dopisuję.")
    requested = {"seed": args.seed, "customers": args.customers, "products": args.products, "orders": args.orders}
    differ = {k: (info[k], v) for k, v in requested.items() if info[k] != v}
    if differ and not args.verify:   # --verify sprawdza to, co jest w seed_info, bez względu na parametry
        detail = ", ".join(f"{k}: w bazie {a}, żądane {b}" for k, (a, b) in differ.items())
        raise SeedError(f"baza ma dane z innymi parametrami ({detail}). Inne dane wymagają nowych wolumenów "
                        "(docker compose down -v).")
    started = time.monotonic()
    checksum, found = db_golden(args.psql_cmd, info["customers"], info["orders"])
    took = time.monotonic() - started
    if checksum != info["checksum"]:
        expected = {t: info[t] for t in TABLES}
        raise SeedError(f"złota suma danych historycznych w bazie ({checksum}) różni się od zapisanej "
                        f"({info['checksum']}).\n  wiersze wygenerowane: {_counts_line(expected)}\n"
                        f"  wiersze w bazie:      {_counts_line({t: found.get(t, 0) for t in TABLES})}")
    print(f"Złota suma policzona z bazy w {took:.1f} s — zgodna z seed_info.")
    print(f"złota suma kontrolna: {checksum}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    mode = ", bez bazy (--dry-run)" if args.dry_run else ", tylko sprawdzenie (--verify)" if args.verify else ""
    print(f"FENIKS — dane syntetyczne (US-13): ziarno {args.seed}{mode}")
    try:
        if not args.dry_run:
            seed_rows, counts = db_state(args.psql_cmd)
            if seed_rows is not None:
                return _verify_seeded(args, seed_rows)
            if args.verify:
                raise SeedError(f"brak tabeli seed_info ({_counts_line(counts)}) — baza nie została zasilona "
                                "generatorem albo odtworzono stan sprzed jego uruchomienia; nie ma z czym porównać.")
            if any(counts.values()):
                raise SeedError(f"tabele nie są puste ({_counts_line(counts)}), a seed_info nie ma — dane nie "
                                "pochodzą z generatora. Zacznij od nowych wolumenów (docker compose down -v).")

        started = time.monotonic()
        ds = generate(args.seed, args.customers, args.products, args.orders)
        rendered = render(ds)
        checksum = golden_checksum(rendered.golden)
        print(f"Wygenerowano w {time.monotonic() - started:.1f} s: {_counts_line(ds.counts())}.")
        if args.dry_run:
            print(f"złota suma kontrolna: {checksum}")
            return 0

        started = time.monotonic()
        run_psql(args.psql_cmd, load_sql(ds, rendered, checksum), timeout=3600)
        print(f"Załadowano w {time.monotonic() - started:.1f} s (jedna transakcja; seed_info zapisana).")
        started = time.monotonic()
        db_checksum, found = db_golden(args.psql_cmd, args.customers, args.orders)
        if db_checksum != checksum:
            raise SeedError(f"złota suma z bazy ({db_checksum}) różni się od sumy wygenerowanych danych "
                            f"({checksum}).\n  wiersze wygenerowane: {_counts_line(ds.counts())}\n"
                            f"  wiersze w bazie:      {_counts_line({t: found.get(t, 0) for t in TABLES})}")
        print(f"Złota suma policzona z bazy w {time.monotonic() - started:.1f} s — zgodna z wygenerowanymi danymi.")
        print(f"złota suma kontrolna: {checksum}")
        return 0
    except SeedError as e:
        sys.stdout.flush()   # komunikat błędu po dotychczasowych wierszach także przy wyjściu do pliku lub potoku
        print(f"BŁĄD: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
