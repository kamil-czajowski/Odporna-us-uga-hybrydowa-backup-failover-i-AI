#!/usr/bin/env python3
"""RB-01 — przełączenie awaryjne Edge → Cloud/DR (US-26; dokument 06, §6 i §7; ADR-006).

Półautomat: przełączenie uruchamia operator (`make failover REASON="…"`) po potwierdzeniu alertu
AL-02 EdgeSiteDown albo AL-01. Skrypt wykonuje kroki RB-01 i loguje każdy z czasem i wynikiem:

  1. decyzja — T_decision, operator, powód;
  2. odgrodzenie Edge — serwer `edge` w bramie w stan MAINT (utrwalony w pliku stanu, ADR-006)
     i zatrzymanie `app-primary` oraz `db-primary` (`docker kill`), jeśli jeszcze działają;
     blokada split-brain (§7.4): bez potwierdzonego odgrodzenia skrypt NIE promuje repliki;
  3. stan repliki — odebrany i odtworzony LSN, czas ostatniej transakcji;
  4. promocja — `pg_promote(true, 60)` jako `dr_operator` (hostssl, verify-full, sieć net-dr-data);
     potem archiwizacja WAL w DR przechodzi na klucz `pgbr-writer-dr` (pgbackrest-dr.conf);
  5. oczekiwanie na serwer `dr` w stanie UP w bramie (app-standby /health/ready = 200);
  6. test dymny — zamówienie przez bramę kluczem `loadgen`;
  7. raport — czasy kroków i RTO techniczne z perspektywy skryptu (`report.json`, `timeline.jsonl`).

RTO całkowite i RPO z zapisów kontrolnych liczy sterownik testu DR-01 (scripts/dr_test.py).
Stary primary nigdy nie wraca jako primary — powrót tylko przez RB-04 (US-27, Should).

Kody wyjścia: 0 — usługa przywrócona w DR; 2 — odmowa (nic nie zmieniono albo zatrzymano przed
promocją); 1 — błąd w trakcie (stan w timeline.jsonl).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from opslib import (  # noqa: E402
    OpsError,
    Refused,
    Timeline,
    compose,
    container,
    evidence_dir,
    gateway_set,
    gateway_state,
    https,
    iso,
    network_ip,
    psql,
    run,
    running,
    secret,
    utc_now,
    wait_for,
    write_sha256sums,
)

EDGE_SERVICES = ("app-primary", "db-primary")


def promote_as_dr_operator() -> str:
    """pg_promote() jako dr_operator: TLS verify-full do db-replica po adresie w net-dr-data (pg_hba-dr.conf).
    Hasło trafia do psql przez stdin (`read`), nie przez argumenty ani `docker exec -e`."""
    ip = network_ip("db-replica", "net-dr-data")
    conninfo = (f"host=db-replica hostaddr={ip} port=5432 dbname=postgres user=dr_operator "
                "sslmode=verify-full sslrootcert=/run/feniks/ca.crt connect_timeout=5")
    script = ('read -r P; PGPASSWORD="$P" exec psql "$1" -XAtq -v ON_ERROR_STOP=1 '
              '-c "select pg_promote(true, 60)"')
    r = run(["docker", "exec", "-i", container("db-replica"), "sh", "-c", script, "sh", conninfo],
            input=secret("dr_operator_password") + "\n", timeout=90)
    return r.stdout.strip()


def switch_archive_key_to_writer_dr() -> None:
    """Po promocji: archive-push w DR kluczem pgbr-writer-dr (klucz odczytu niczego nie zapisze).
    Klucz idzie przez stdin do pliku conf.d (0600, postgres) — jak w db/image/feniks-entrypoint.sh."""
    script = ('umask 077; read -r K; read -r S; P=$(cat /run/feniks/repo_cipher_pass); '
              'f=/etc/pgbackrest/conf.d/secrets.conf; '
              'printf "[global]\\nrepo1-s3-key=%s\\nrepo1-s3-key-secret=%s\\nrepo1-cipher-pass=%s\\n" '
              '"$K" "$S" "$P" > "$f.new" && chown postgres:postgres "$f.new" && mv "$f.new" "$f"')
    run(["docker", "exec", "-i", "-u", "root", container("db-replica"), "sh", "-c", script],
        input=f"{secret('pgbr_writer_dr_key')}\n{secret('pgbr_writer_dr_secret')}\n", timeout=30)


def smoke_order() -> tuple[int, object]:
    sku = psql("db-replica", "select sku from products where active order by sku limit 1", db="orders")
    cust = psql("db-replica", "select id from customers order by id limit 1", db="orders")
    if not sku or not cust:
        return 0, "brak klientów lub produktów (make seed)"
    return https("POST", "/api/v1/orders", key=secret("api_key_loadgen"),
                 body={"customer_id": int(cust), "items": [{"sku": sku, "quantity": 1}]})


def failover(reason: str, out: Path) -> dict:
    tl = Timeline(out / "timeline.jsonl", "RB-01")
    report: dict = {"procedura": "RB-01", "powod": reason, "operator": tl.op, "kroki_s": {}}
    t_start = time.monotonic()

    def lap(name: str, t0: float) -> None:
        report["kroki_s"][name] = round(time.monotonic() - t0, 3)

    # warunki wstępne — przed decyzją, nic nie zmieniają
    if not running("db-replica"):
        raise Refused("db-replica nie działa — promocja niemożliwa; RB-03 (odtworzenie z repozytorium)")
    if psql("db-replica", "select pg_is_in_recovery()") != "t":
        raise Refused("db-replica nie jest repliką (już po promocji?) — przełączenie było wykonane wcześniej")

    # 1. decyzja
    t_decision = utc_now()
    report["T_decision"] = iso(t_decision)
    tl.event("decyzja", opis=f"powód: {reason}", T_decision=iso(t_decision))

    # 2. odgrodzenie Edge
    t0 = time.monotonic()
    try:
        gateway_set("maint", "edge")
    except OpsError as e:
        tl.event("odgrodzenie_bramy", "blad", opis=str(e))
    to_kill = [s for s in EDGE_SERVICES if running(s)]
    if to_kill:
        compose("kill", *to_kill, check=False, timeout=30)
    gw = gateway_state()
    still = [s for s in EDGE_SERVICES if running(s)]
    fenced = gw.get("edge") == "MAINT" and not still
    tl.event("odgrodzenie", "ok" if fenced else "blad", brama=gw, zatrzymane=to_kill, nadal_dzialaja=still,
             opis="edge MAINT w bramie, usługi Edge zatrzymane" if fenced else "odgrodzenie niepotwierdzone")
    lap("odgrodzenie", t0)
    if not fenced:
        report["wynik"] = "odmowa"
        raise Refused(f"blokada split-brain: odgrodzenie Edge niepotwierdzone (brama {gw}, działają: {still}) — "
                      "promocja wstrzymana (dokument 06, §7.4)")

    # 3. stan repliki przed promocją
    t0 = time.monotonic()
    state = psql("db-replica", "select json_build_object('odebrany_lsn', pg_last_wal_receive_lsn(), "
                 "'odtworzony_lsn', pg_last_wal_replay_lsn(), "
                 "'ostatnia_transakcja', pg_last_xact_replay_timestamp())")
    report["replika_przed_promocja"] = json.loads(state) if state else {}
    tl.event("stan_repliki", **report["replika_przed_promocja"])
    lap("stan_repliki", t0)

    # 4. promocja
    t0 = time.monotonic()
    res = promote_as_dr_operator()
    if res != "t":
        tl.event("promocja", "blad", opis=f"pg_promote zwróciło {res!r}")
        raise OpsError(f"pg_promote zwróciło {res!r}")
    report["T_promoted"] = iso()
    tl.event("promocja", opis="pg_promote(true, 60) jako dr_operator", T_promoted=report["T_promoted"])
    lap("promocja", t0)
    try:
        switch_archive_key_to_writer_dr()
        tl.event("klucz_archiwizacji", opis="archive-push w DR kluczem pgbr-writer-dr")
    except OpsError as e:  # usługa i tak działa; WAL zostaje lokalnie do naprawy klucza (AL-07)
        tl.event("klucz_archiwizacji", "blad", opis=str(e))

    # 5. brama widzi DR
    t0 = time.monotonic()
    wait_for(lambda: gateway_state().get("dr") == "UP", timeout=60, interval=0.5, what="serwer dr UP w bramie")
    report["T_dr_up"] = iso()
    tl.event("dr_w_bramie", brama=gateway_state(), T_dr_up=report["T_dr_up"])
    lap("dr_w_bramie", t0)

    # 6. test dymny
    t0 = time.monotonic()
    code, body = wait_for(lambda: (lambda r: r if r[0] == 201 else None)(smoke_order()),
                          timeout=30, interval=0.5, what="zamówienie testowe 201 przez bramę")
    report["T_smoke_ok"] = iso()
    report["zamowienie_testowe"] = body.get("id") if isinstance(body, dict) else None
    tl.event("test_dymny", opis=f"POST /api/v1/orders przez bramę: {code}, zamówienie {report['zamowienie_testowe']}")
    lap("test_dymny", t0)

    # 7. raport
    report["rto_techniczne_skrypt_s"] = round((utc_now() - t_decision).total_seconds(), 3)
    report["czas_calkowity_skryptu_s"] = round(time.monotonic() - t_start, 3)
    report["wynik"] = "przywrocono"
    report["po_przelaczeniu"] = ("Edge odgrodzony (MAINT) — wraca wyłącznie jako replika (RB-04); "
                                 "kopie w DR i failback: US-27 (Should)")
    tl.event("koniec", opis=f"usługa w DR; RTO techniczne (skrypt) {report['rto_techniczne_skrypt_s']} s")
    return report


def main() -> int:
    p = argparse.ArgumentParser(description="RB-01: przełączenie awaryjne Edge → DR (półautomat, ADR-006)")
    p.add_argument("--reason", required=True, help="powód decyzji, np. \"AL-02 EdgeSiteDown\"")
    p.add_argument("--out", type=Path, help="katalog dowodów (domyślnie evidence/RB-01/<czas>)")
    args = p.parse_args()
    out = args.out or evidence_dir("RB-01")
    out.mkdir(parents=True, exist_ok=True)
    try:
        report = failover(args.reason, out)
        code = 0
    except Refused as e:
        print(f"ODMOWA: {e}", file=sys.stderr)
        report, code = {"procedura": "RB-01", "wynik": "odmowa", "przyczyna": str(e)}, 2
    except OpsError as e:
        print(f"BŁĄD: {e}", file=sys.stderr)
        report, code = {"procedura": "RB-01", "wynik": "blad", "przyczyna": str(e)}, 1
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    write_sha256sums(out)
    print(f"Raport: {out.relative_to(Path.cwd()) if out.is_relative_to(Path.cwd()) else out}/report.json")
    return code


if __name__ == "__main__":
    sys.exit(main())
