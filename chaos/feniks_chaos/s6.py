"""S6 — uszkodzenie logiczne danych (symulacja ransomware lub błędu operatora).

Skrypt z kontem administracyjnym bazy (superużytkownik `postgres` przez gniazdo lokalne — tak
działałby napastnik lub operator z pełnymi uprawnieniami; rola aplikacji `app_rw` nie ma DELETE)
nadpisuje część zamówień (status `cancelled`, kwota 0) i usuwa inną część razem z pozycjami.
Zmiana jest jedną transakcją, więc replika dostaje ją w ciągu sekund — przed S6 chroni tylko
PITR z archiwum WAL (RB-02, test DR-02).

Log zawiera dokładnie to, co zmieniono (`S6-zmiany.jsonl`: każdy rekord przed i po zmianie,
z sumą SHA-256 w logu wstrzyknięć), oraz cel odtworzenia: czas UTC tuż przed pierwszą szkodliwą
instrukcją (`t_target`), LSN i identyfikator transakcji — do `--type=time`, `lsn` albo `xid`.
"""
from __future__ import annotations

import argparse
import hashlib
import json

from .common import backup_status
from .injlog import parse_iso
from .lab import CommandError, Lab, Refused
from .parse import parse_s6_output
from .plan import plan_s6
from .runner import RunContext

BUCKET_EXPR = "((hashtextextended({col}::text, :sol) % :kubelki) + :kubelki) % :kubelki"

TABLES_SQL = """
SELECT json_build_object('orders', to_regclass('public.orders') IS NOT NULL,
                         'order_items', to_regclass('public.order_items') IS NOT NULL);
"""

FINGERPRINT_SQL = """
SELECT json_build_object(
  'zamowienia', (SELECT count(*) FROM orders),
  'pozycje', (SELECT count(*) FROM order_items),
  'anulowane', (SELECT count(*) FROM orders WHERE status = 'cancelled'),
  'suma_kwot', (SELECT coalesce(sum(total), 0)::text FROM orders),
  'md5_zamowien', (SELECT md5(coalesce(string_agg(concat_ws('|', id, customer_id, status, total, created_at,
                   updated_at), E'\\n' ORDER BY id), '')) FROM orders),
  'md5_pozycji', (SELECT md5(coalesce(string_agg(concat_ws('|', order_id, line_no, sku, quantity, unit_price),
                   E'\\n' ORDER BY order_id, line_no), '')) FROM order_items)
);
"""

VICTIMS_SQL = f"""
SELECT json_build_object(
  'do_nadpisania', count(*) FILTER (WHERE k < :prog_n),
  'do_usuniecia', count(*) FILTER (WHERE k >= :prog_n AND k < :prog_u))
FROM (SELECT {BUCKET_EXPR.format(col="id")} AS k FROM orders) x;
"""

# Jedna sesja psql: znacznik czasu i LSN tuż przed pierwszą szkodliwą instrukcją, potem jedna
# transakcja. Wiersze RETURNING (JSON) to dokładny zapis zmian; znaczniki `#S6 klucz wartość`.
CORRUPT_SQL = f"""
SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"') AS t_przed,
       pg_current_wal_lsn() AS lsn_przed \\gset
\\echo '#S6 t_przed' :t_przed
\\echo '#S6 lsn_przed' :lsn_przed
BEGIN;
SELECT pg_current_xact_id() AS xid \\gset
\\echo '#S6 xid' :xid
WITH ofiary AS (
    SELECT id, status, total, updated_at FROM orders
     WHERE {BUCKET_EXPR.format(col="id")} < :prog_n
     FOR UPDATE
)
UPDATE orders o SET status = 'cancelled', total = 0, updated_at = now()
  FROM ofiary v WHERE o.id = v.id
RETURNING json_build_object('operacja', 'nadpisanie', 'tabela', 'orders', 'id', o.id,
    'przed', json_build_object('status', v.status, 'total', v.total, 'updated_at', v.updated_at),
    'po', json_build_object('status', o.status, 'total', o.total, 'updated_at', o.updated_at));
DELETE FROM order_items i
 WHERE {BUCKET_EXPR.format(col="i.order_id")} >= :prog_n
   AND {BUCKET_EXPR.format(col="i.order_id")} < :prog_u
RETURNING json_build_object('operacja', 'usuniecie', 'tabela', 'order_items', 'id', i.order_id,
    'pozycja', i.line_no,
    'przed', json_build_object('sku', i.sku, 'quantity', i.quantity, 'unit_price', i.unit_price));
DELETE FROM orders o
 WHERE {BUCKET_EXPR.format(col="o.id")} >= :prog_n
   AND {BUCKET_EXPR.format(col="o.id")} < :prog_u
RETURNING json_build_object('operacja', 'usuniecie', 'tabela', 'orders', 'id', o.id,
    'przed', json_build_object('customer_id', o.customer_id, 'status', o.status, 'total', o.total,
                               'created_at', o.created_at, 'updated_at', o.updated_at));
COMMIT;
SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"') AS t_po,
       pg_current_wal_lsn() AS lsn_po \\gset
\\echo '#S6 t_po' :t_po
\\echo '#S6 lsn_po' :lsn_po
"""


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--nadpisanie", type=float, nargs=2, metavar=("MIN", "MAKS"), default=(0.05, 0.20),
                   help="zakres odsetka nadpisanych zamówień (domyślnie 0.05 0.20)")
    p.add_argument("--usuniecie", type=float, nargs=2, metavar=("MIN", "MAKS"), default=(0.02, 0.10),
                   help="zakres odsetka usuniętych zamówień (domyślnie 0.02 0.10)")
    p.add_argument("--min-zamowien", type=int, default=50,
                   help="odmowa, gdy w bazie jest mniej zamówień (domyślnie 50 — najpierw make seed)")
    p.add_argument("--bez-pitr", action="store_true",
                   help="uszkodź dane mimo braku archiwizacji WAL i kopii (PITR niemożliwy; laboratorium: "
                        "dane odtworzą down -v, make up i make seed)")


def make_plan(seed: int, args: argparse.Namespace) -> dict:
    return plan_s6(seed, nadpisanie=args.nadpisanie, usuniecie=args.usuniecie)


def _vars(plan: dict) -> dict:
    return {"sol": plan["sol"], "kubelki": plan["kubelki"], "prog_n": plan["prog_nadpisania"],
            "prog_u": plan["prog_usuniecia"]}


def recovery(markers: dict) -> list[str]:
    t, xid, lsn = markers.get("t_przed"), markers.get("xid"), markers.get("lsn_przed")
    return [
        f"RB-02 (US-23): make restore TARGET=\"{t}\" — pgbackrest --stanza=feniks --type=time "
        f"--target=\"{t}\" --target-action=promote restore",
        f"dokładniej, bez zależności od zegara: --type=xid --target={xid} --target-exclusive "
        f"(zatrzymanie tuż przed transakcją S6) albo --type=lsn --target={lsn}",
        "laboratorium bez kopii: docker compose --profile '*' down -v, make up, make seed (US-13) — "
        "sam make seed na zmienionych danych tylko wykryje niezgodność złotej sumy",
    ]


def execute(ctx: RunContext, lab: Lab, plan: dict, args: argparse.Namespace) -> dict:
    lab.require("db-primary")
    try:
        tables = lab.psql_json(TABLES_SQL, db="orders", timeout=30)
    except CommandError as e:
        raise Refused(f"brak bazy orders lub brak dostępu: {str(e).splitlines()[-1]}") from e
    if not (tables.get("orders") and tables.get("order_items")):
        raise Refused("brak tabel orders/order_items — schemat usługi zamówień (US-10, db/init/20-schema.sql) "
                      "i dane (make seed, US-13)")
    backups = backup_status(lab)
    if not backups["pitr_mozliwy"] and not args.bez_pitr:
        mode, copies = backups["archiwizacja"].get("archive_mode"), backups["pgbackrest"]["kopie"]
        raise Refused(f"PITR niemożliwy (archiwizacja WAL: {mode}, kopie pgBackRest: {copies}) — uszkodzenie "
                      "byłoby nieodwracalne. Świadomie w laboratorium: dodaj --bez-pitr")
    before = lab.psql_json(FINGERPRINT_SQL, db="orders", timeout=300)
    if before["zamowienia"] < args.min_zamowien:
        raise Refused(f"w bazie jest {before['zamowienia']} zamówień (< {args.min_zamowien}) — najpierw make seed")
    victims = lab.psql_json(VICTIMS_SQL, db="orders", variables=_vars(plan), timeout=300)
    ctx.log.event("znacznik", "stan_przed_uszkodzeniem", cele=[f"{lab.name('db-primary')}/orders"],
                  parametry={"odcisk": before, "plan_ofiar": victims, "kopie": backups},
                  opis="liczności i sumy kontrolne tabel zamówień przed S6")
    if not backups["pitr_mozliwy"]:
        ctx.say("UWAGA: PITR niemożliwy (brak archiwizacji WAL lub kopii) — uruchomiono z --bez-pitr")

    ctx.say(f"uszkadzam zamówienia: nadpisanie {victims['do_nadpisania']}, usunięcie {victims['do_usuniecia']}")
    out = lab.psql(CORRUPT_SQL, db="orders", variables=_vars(plan), timeout=600)
    markers, rows = parse_s6_output(out)
    for key in ("t_przed", "lsn_przed", "xid", "t_po", "lsn_po"):
        if key not in markers:
            raise RuntimeError(f"brak znacznika {key} w wyjściu skryptu S6: {out[-500:]}")

    changes = ctx.dir / "S6-zmiany.jsonl"
    with changes.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n")
    digest = hashlib.sha256(changes.read_bytes()).hexdigest()
    counts = {"nadpisane_zamowienia": sum(1 for r in rows if r["operacja"] == "nadpisanie"),
              "usuniete_zamowienia": sum(1 for r in rows if r["operacja"] == "usuniecie" and r["tabela"] == "orders"),
              "usuniete_pozycje": sum(1 for r in rows if r["tabela"] == "order_items")}
    ids = sorted({r["id"] for r in rows if r["tabela"] == "orders"})

    ctx.log.event("znacznik", "t_target", cele=[f"{lab.name('db-primary')}/orders"], ts=parse_iso(markers["t_przed"]),
                  parametry={"t_target": markers["t_przed"], "lsn_przed": markers["lsn_przed"], "xid": markers["xid"],
                             "przywracanie": recovery(markers)},
                  opis="T_target dla RB-02: chwila tuż przed pierwszą szkodliwą instrukcją (zegar serwera, UTC)")
    ctx.log.event("wstrzykniecie", "uszkodzenie_zamowien", cele=[f"{lab.name('db-primary')}/orders"],
                  ts=parse_iso(markers["t_po"]), wynik="uszkodzenie",
                  parametry={**counts, "konto": "postgres (superużytkownik, gniazdo lokalne)",
                             "transakcja_xid": markers["xid"], "lsn_przed": markers["lsn_przed"],
                             "lsn_po": markers["lsn_po"], "t_przed": markers["t_przed"],
                             "t_zatwierdzenia": markers["t_po"],
                             "zamowienia_id_min": ids[0] if ids else None,
                             "zamowienia_id_maks": ids[-1] if ids else None,
                             "plik_zmian": changes.name, "plik_zmian_sha256": digest,
                             "nadpisanie": "status='cancelled', total=0, updated_at=now()",
                             "usuniecie": "DELETE order_items i orders"},
                  opis="nadpisanie i usunięcie części zamówień jedną transakcją (czas = zatwierdzenie)")
    after = lab.psql_json(FINGERPRINT_SQL, db="orders", timeout=300)
    ctx.log.event("znacznik", "stan_po_uszkodzeniu", cele=[f"{lab.name('db-primary')}/orders"],
                  parametry={"odcisk": after}, opis="liczności i sumy kontrolne po S6 (do porównania po PITR)")
    return {"wynik": "uszkodzenie", "kod": 0,
            "opis": "dane uszkodzone; odtworzenie: RB-02 (PITR) do t_target",
            "parametry": {**counts, "t_target": markers["t_przed"], "xid": markers["xid"],
                          "pitr_mozliwy": backups["pitr_mozliwy"], "stan_koncowy": "dane zamówień uszkodzone",
                          "przywracanie": recovery(markers)}}
