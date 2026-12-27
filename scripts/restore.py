#!/usr/bin/env python3
"""RB-02 — odtworzenie do punktu w czasie (PITR) po uszkodzeniu logicznym (US-23; dokument 06, §6).

    make restore XID=<xid transakcji S6>            # zatrzymanie tuż przed transakcją (--target-exclusive)
    make restore TARGET="2026-12-12 10:00:00+00"     # albo do chwili (zegar serwera, UTC)

Kroki (każdy w timeline.jsonl z czasem i wynikiem):
  1. wstrzymanie zapisów — oba serwery w bramie w MAINT (503), T_decision;
  2. zabezpieczenie dowodów — log db-primary do katalogu dowodów; stary wolumen zostaje (krok 7);
  3. cel odtworzenia z parametru (z logu S6: xid albo t_target);
  4. `pg_switch_wal()` i potwierdzenie archiwizacji bieżącego segmentu (jeśli baza działa);
  5. odtworzenie do nowego wolumenu w backup-verifier (klucz pgbr-reader), promocja w punkcie celu;
  6. walidacja: złota suma, liczności, pg_amcheck, brak zmian po chwili incydentu (--incident);
     przy niezgodności procedura się zatrzymuje (bramy zostają w MAINT, decyzja operatora);
  7. podmiana: kopia starego wolumenu edge-pgdata do <projekt>_edge-pgdata-przed-pitr-<czas>,
     odtworzony katalog do edge-pgdata, start db-primary, archiwizacja pliku historii nowej linii
     czasu, slot dr_slot, start app-primary, zdjęcie MAINT z Edge — usługa działa;
  8. odbudowa repliki DR z nowej bazy głównej (pg_basebackup przez tunel) i nowa kopia pełna.

Transakcje zatwierdzone między celem a wstrzymaniem zapisów nie wracają — to świadomy koszt PITR;
ich liczbę (zapisy kontrolne) raportuje sterownik testu DR-02 (scripts/dr_test.py).
Kody wyjścia: 0 — usługa przywrócona z danymi zgodnymi; 1 — błąd lub niezgodna walidacja.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from opslib import (  # noqa: E402
    PGDATA,
    OpsError,
    Refused,
    Timeline,
    Verifier,
    archive_current_segment,
    compose,
    container,
    evidence_dir,
    gateway_set,
    gateway_state,
    https,
    iso,
    parse_iso,
    psql,
    run,
    running,
    secret,
    utc_now,
    wait_for,
    write_sha256sums,
)

PROJECT = os.environ.get("COMPOSE_PROJECT_NAME", "feniks")
DB_IMAGE = "feniks/postgres-pgbackrest:18.7"


def vol(name: str) -> str:
    return f"{PROJECT}_{name}"


def helper(cmd: str, *mounts: str, timeout: float = 600) -> None:
    """Jednorazowy kontener z obrazem bazy (bez sieci) do operacji na wolumenach."""
    args = ["docker", "run", "--rm", "--network", "none", "--entrypoint", "sh"]
    for m in mounts:
        args += ["-v", m]
    run([*args, DB_IMAGE, "-c", cmd], timeout=timeout)


def wal_na_tmpfs(rel: str) -> bool:
    """Czy pg_wal bazy Edge leży na małym tmpfs /pgwal (nakładka S1, chaos/compose.s1.yml).

    Rozstrzyga dowiązanie w katalogu bazy albo wolumen w kontenerze db-primary: po przerwanej podmianie
    dowiązania już nie ma, a ponowne `make restore` ma odtworzyć ten sam układ."""
    link = run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "sh", "-v",
                f"{vol('edge-pgdata')}:/d:ro", DB_IMAGE, "-c", f"[ -L /d/{rel}/pg_wal ] && echo tak"], check=False)
    if link.stdout.strip() == "tak":
        return True
    cid = container("db-primary")
    fmt = "{{range .Mounts}}{{.Destination}} {{end}}"
    return bool(cid) and "/pgwal" in run(["docker", "inspect", "-f", fmt, cid], check=False).stdout.split()


def polecenia_podmiany(rel: str, tmpfs: bool, src: str = "/from", dst: str = "/to", wal: str = "/pgwal/pg_wal") -> str:
    """Skrypt sh: katalog bazy z odtworzonej kopii (src) w miejsce starego (dst).

    Ustawienia celu odtworzenia dopisane przez pgbackrest usuwamy: pg_basebackup przeniósłby je na nową
    replikę, która zatrzymałaby się na tym samym xid w nowej linii czasu.

    WAL na tmpfs (nakładka S1): odtworzona instancja zostawia w pg_wal segmenty przygotowane na zapas
    (27.12.2026: 273 MB), a tmpfs ma 192 MiB. Po czystym zatrzymaniu do startu wystarczy segment z ostatnim
    punktem kontrolnym i historia linii czasu, więc kopiujemy tylko je (D-13). Warunki sprawdzamy, zanim
    cokolwiek usuniemy; katalogi archive_status i summaries tworzy serwer przy starcie."""
    baza, nowa = f"{src}/{rel}", f"{dst}/{rel}"
    kroki = ["set -e"]
    if tmpfs:
        kroki += [
            f"stan=$(pg_controldata {baza})",
            "echo \"$stan\" | grep -q '^Database cluster state: *shut down$'"
            " || { echo 'odtworzona instancja nie została czysto zatrzymana' >&2; exit 3; }",
            "seg=$(echo \"$stan\" | sed -n \"s/^Latest checkpoint's REDO WAL file: *//p\")",
            f"test -n \"$seg\" -a -f \"{baza}/pg_wal/$seg\""
            " || { echo \"brak segmentu WAL z punktem kontrolnym: $seg\" >&2; exit 3; }",
        ]
    kroki += [
        f"find {dst} -mindepth 1 -delete",
        f"cp -a {src}/. {dst}/",
        f"sed '/^recovery_target/d' {nowa}/postgresql.auto.conf > {nowa}/auto.conf.nowy",
        f"cat {nowa}/auto.conf.nowy > {nowa}/postgresql.auto.conf",
        f"rm {nowa}/auto.conf.nowy",
    ]
    if tmpfs:  # dowiązanie jak po initdb z POSTGRES_INITDB_WALDIR
        kroki += [
            f"find {wal} -mindepth 1 -delete",
            f"cp -a \"{baza}/pg_wal/$seg\" {wal}/",
            f"for h in {baza}/pg_wal/*.history; do if [ -f \"$h\" ]; then cp -a \"$h\" {wal}/; fi; done",
            f"rm -rf {nowa}/pg_wal",
            f"ln -s {wal} {nowa}/pg_wal",
            f"chown -h postgres:postgres {nowa}/pg_wal",
        ]
    return "\n".join(kroki)


def wait_db_primary_ready() -> None:
    wait_for(lambda: psql("db-primary", "select not pg_is_in_recovery()", check=False) == "t",
             timeout=180, interval=1, what="db-primary przyjmuje zapisy")


def smoke_order() -> tuple[int, object]:
    sku = psql("db-primary", "select sku from products where active order by sku limit 1", db="orders")
    cust = psql("db-primary", "select id from customers order by id limit 1", db="orders")
    return https("POST", "/api/v1/orders", key=secret("api_key_loadgen"),
                 body={"customer_id": int(cust), "items": [{"sku": sku, "quantity": 1}]})


def restore(args: argparse.Namespace, out: Path) -> dict:
    tl = Timeline(out / "timeline.jsonl", "RB-02")
    report: dict = {"procedura": "RB-02", "operator": tl.op, "kroki_s": {}}
    stamp = utc_now().strftime("%Y%m%dT%H%M%SZ")

    def lap(name: str, t0: float) -> None:
        report["kroki_s"][name] = round(time.monotonic() - t0, 3)

    if args.xid:
        target = ["--type=xid", f"--target={args.xid}", "--target-exclusive"]
        report["cel"] = {"typ": "xid", "xid": args.xid, "exclusive": True}
    else:
        target = ["--type=time", f"--target={args.target}"]
        report["cel"] = {"typ": "time", "czas": args.target}
    target.append("--target-action=promote")

    # 1. wstrzymanie zapisów
    t_decision = utc_now()
    report["T_decision"] = iso(t_decision)
    t0 = time.monotonic()
    gateway_set("maint", "edge")
    gateway_set("maint", "dr")
    tl.event("wstrzymanie_zapisow", brama=gateway_state(), T_decision=report["T_decision"],
             opis="oba serwery w MAINT — klienci dostają 503")
    lap("wstrzymanie_zapisow", t0)

    # 2. dowody
    r = compose("logs", "--no-color", "--timestamps", "--tail", "2000", "db-primary", check=False)
    (out / "db-primary-przed.log").write_text(r.stdout + r.stderr)
    tl.event("dowody", opis="log db-primary zapisany; stary wolumen zostanie skopiowany przed podmianą")

    # 3–4. cel i archiwizacja bieżącego segmentu
    tl.event("cel", **report["cel"])
    t0 = time.monotonic()
    archive_current_segment(tl)
    lap("archiwizacja_segmentu", t0)

    # 5. odtworzenie do nowego wolumenu
    v = Verifier(f"{PROJECT}-backup-verifier-pitr")
    t0 = time.monotonic()
    try:
        v.start(target)
    except OpsError:
        (out / "verifier.log").write_text(v.logs())
        raise
    report["T_restored_copy"] = iso()
    tl.event("odtworzenie", opis=f"pgbackrest restore {' '.join(target)} do verifier-pgdata")
    lap("odtworzenie", t0)

    # 6. walidacja
    t0 = time.monotonic()
    checks = v.checks()
    if args.incident:
        inc = parse_iso(args.incident)
        last_order = v.psql("select coalesce(max(updated_at), 'epoch') from orders")
        last_hb = v.psql("select coalesce(max(committed_at), 'epoch') from heartbeats")
        after = parse_iso(last_order) >= inc
        checks["brak_zmian_po_incydencie"] = {"incydent": args.incident, "ostatnia_zmiana_zamowien": last_order,
                                              "ostatni_zapis_kontrolny": last_hb, "zgodny": not after}
        if after:
            checks["wynik"] = "blad"
    report["walidacja"] = checks
    tl.event("walidacja", checks["wynik"], **checks)
    lap("walidacja", t0)
    (out / "verifier.log").write_text(v.logs())
    v.stop()
    if checks["wynik"] != "ok" and not args.force:
        raise OpsError("walidacja odtworzonej kopii niezgodna — podmiana wstrzymana, bramy w MAINT "
                       "(decyzja operatora; --force pomija tę blokadę)")

    # 7. podmiana bazy Edge
    t0 = time.monotonic()
    compose("stop", "backup-scheduler", check=False, timeout=60)
    compose("kill", "app-primary", check=False, timeout=30)
    compose("stop", "-t", "30", "db-primary", check=False, timeout=90)
    rel = PGDATA.removeprefix("/var/lib/postgresql/")
    # tmpfs z WAL (nakładka S1) żyje, dopóki montuje go jakiś kontener — tu node-exporter-edge
    overlay = wal_na_tmpfs(rel)
    report["nakladka_s1_wal_tmpfs"] = overlay
    if overlay and not running("node-exporter-edge"):
        raise OpsError("nakładka S1: node-exporter-edge nie działa — tmpfs z WAL zniknąłby między krokami")
    wal = [f"{vol('edge-wal')}:/pgwal"] if overlay else []
    old = vol(f"edge-pgdata-przed-pitr-{stamp}")
    run(["docker", "volume", "create", "--label", "feniks.lab=true", "--label", "feniks.pitr=true", old])
    helper("cp -a /from/. /to/" + (" && cp -a /pgwal/pg_wal /to/pg_wal-z-tmpfs" if overlay else ""),
           f"{vol('edge-pgdata')}:/from:ro", f"{old}:/to", *wal)
    helper(polecenia_podmiany(rel, overlay), f"{vol('verifier-pgdata')}:/from:ro", f"{vol('edge-pgdata')}:/to", *wal)
    tl.event("podmiana_wolumenu", stary_wolumen=old, opis=f"stary katalog zachowany w {old}")
    compose("up", "-d", "--no-deps", "db-primary", timeout=120)
    wait_db_primary_ready()
    hist = run(["docker", "compose", "exec", "-T", "-u", "postgres", "db-primary", "sh", "-c",
                f"ls {PGDATA}/pg_wal/*.history 2>/dev/null | sort | tail -1"], check=False).stdout.strip()
    if hist:
        r = compose("exec", "-T", "-u", "postgres", "db-primary", "pgbackrest", "--stanza=feniks", "archive-push",
                    hist, check=False, timeout=120)
        tl.event("historia_linii_czasu", "ok" if r.returncode == 0 else "blad", plik=hist.rsplit("/", 1)[-1])
    psql("db-primary", "select pg_create_physical_replication_slot('dr_slot', true) "
         "where not exists (select 1 from pg_replication_slots where slot_name = 'dr_slot')")
    compose("up", "-d", "--no-deps", "app-primary", "backup-scheduler", timeout=120)
    gateway_set("ready", "edge")
    wait_for(lambda: gateway_state().get("edge") == "UP", timeout=90, interval=0.5, what="serwer edge UP w bramie")
    code, body = wait_for(lambda: (lambda r: r if r[0] == 201 else None)(smoke_order()),
                          timeout=60, interval=0.5, what="zamówienie testowe 201 przez bramę")
    report["T_service"] = iso()
    report["linia_czasu"] = psql("db-primary", "select timeline_id from pg_control_checkpoint()")
    tl.event("usluga_dziala", opis=f"Edge z odtworzonymi danymi; zamówienie testowe {code}",
             T_service=report["T_service"], linia_czasu=report["linia_czasu"])
    lap("podmiana_i_start", t0)
    report["rto_techniczne_skrypt_s"] = round((parse_iso(report["T_service"]) - t_decision).total_seconds(), 3)

    # 8. odbudowa repliki i kopia pełna (po przywróceniu usługi — poza RTO)
    t0 = time.monotonic()
    compose("rm", "-sf", "db-replica", check=False, timeout=90)
    run(["docker", "volume", "rm", vol("dr-pgdata")], check=False)
    compose("up", "-d", "--no-deps", "db-replica", timeout=120)
    wait_for(lambda: psql("db-primary", "select count(*) from pg_stat_replication where state = 'streaming'",
                          check=False) == "1", timeout=600, interval=2, what="replika DR odbudowana (streaming)")
    gateway_set("ready", "dr")
    tl.event("odbudowa_repliki", opis="db-replica sklonowana z nowej bazy głównej, streaming")
    lap("odbudowa_repliki", t0)
    t0 = time.monotonic()
    r = compose("exec", "-T", "backup-scheduler", "backup.sh", "full", check=False, timeout=900)
    (out / "kopia-pelna-po-pitr.txt").write_text(r.stdout + r.stderr)
    tl.event("kopia_pelna", "ok" if r.returncode == 0 else "blad", kod=r.returncode)
    lap("kopia_pelna", t0)
    report["wynik"] = "przywrocono"
    tl.event("koniec", opis=f"RTO techniczne (skrypt) {report['rto_techniczne_skrypt_s']} s")
    return report


def main() -> int:
    p = argparse.ArgumentParser(description="RB-02: odtworzenie PITR i podmiana bazy Edge")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--xid", help="identyfikator transakcji incydentu (odtworzenie tuż przed nią)")
    g.add_argument("--target", help="chwila docelowa, np. \"2026-12-12 10:00:00.123+00\"")
    p.add_argument("--incident", help="chwila incydentu (UTC) — kontrola braku późniejszych zmian")
    p.add_argument("--force", action="store_true", help="podmień mimo niezgodnej walidacji (tylko świadomie)")
    p.add_argument("--out", type=Path, help="katalog dowodów (domyślnie evidence/RB-02/<czas>)")
    args = p.parse_args()
    out = args.out or evidence_dir("RB-02")
    out.mkdir(parents=True, exist_ok=True)
    try:
        report, code = restore(args, out), 0
    except (Refused, OpsError) as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        report, code = {"procedura": "RB-02", "wynik": "blad", "przyczyna": str(e)}, 1
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    write_sha256sums(out)
    print(f"RB-02: {report['wynik']} — {out}/report.json")
    return code


if __name__ == "__main__":
    sys.exit(main())
