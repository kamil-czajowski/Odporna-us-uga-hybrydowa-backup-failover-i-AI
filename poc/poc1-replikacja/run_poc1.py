#!/usr/bin/env python3
"""PoC-1: replikacja przez tunel z pełnym TLS i promocja repliki (docs/13-dowod-wykonalnosci.md).

Uruchomienie z katalogu głównego repozytorium:

    python3 poc/poc1-replikacja/run_poc1.py                  # 3 przebiegi
    python3 poc/poc1-replikacja/run_poc1.py --runs 1 --keep  # 1 przebieg, środowisko zostaje

Przebieg (odpowiada krokom PoC-1 i runbooka RB-01 z dokumentu 06):
  1. start db-primary i vpn-link (Toxiproxy, opóźnienie WAN), klon repliki przez tunel (verify-full);
  2. testy negatywne TLS i segmentacji (połączenie bez TLS, zła nazwa hosta, obce CA, spoza tunelu);
  3. sonda RPO zapisuje co 100 ms; próbkowanie opóźnienia replikacji;
  4. `docker kill` bazy głównej → zapis stanu repliki → `pg_promote(true, 60)` jako dr_operator
     → pierwszy zapis na nowej bazie głównej; liczba zapisów potwierdzonych, a utraconych;
  5. test najmniejszych uprawnień dr_operator; dowody (logi, JSON, SHA256SUMS) do evidence/poc/PoC-1/.

Wymagania: Docker z Compose v2, Python 3.9+ (tylko biblioteka standardowa).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))
import lib  # noqa: E402

PROJECT = "feniks-poc1"
TOXI_API = "http://127.0.0.1:8475"
SECRET_NAMES = ["postgres_password", "replicator_password", "dr_operator_password", "app_rw_password"]
PKI_SPECS = ["db-primary=db-primary,edge-db.vpn", "db-replica=db-replica"]
CA = "/run/feniks/ca.crt"
IMAGES = [lib.IMAGE, "ghcr.io/shopify/toxiproxy:2.13.0", "postgres:18"]

REPL_OK = (f"host=edge-db.vpn port=15432 user=replicator replication=true sslmode=verify-full "
           f"sslrootcert={CA} passfile=/run/feniks/replicator.pgpass connect_timeout=5")


# --------------------------------------------------------------------------- pomocnicze

def psql_local(cid: str, db: str, sql: str, check: bool = True):
    """psql przez gniazdo lokalne jako postgres (peer) — odczyt stanu bez ruchu sieciowego."""
    return lib.dexec(cid, "psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-d", db, "-c", sql,
                     user="postgres", check=check, timeout=30)


def psql_json(cid: str, db: str, sql: str) -> list:
    out = psql_local(cid, db, f"SELECT coalesce(json_agg(t), '[]'::json) FROM ({sql}) t").stdout.strip()
    return json.loads(out)


def ops_psql(ops_cid: str, role: str, db: str, sql: str, *, host: str = "db-replica", check: bool = True):
    """psql z kontenera operatora przez sieć (hostssl, verify-full); hasło czytane wewnątrz kontenera."""
    script = (f'export PGPASSWORD="$(cat /run/feniks/{role}_password)"; exec psql '
              f'"host={host} port=5432 dbname={db} user={role} sslmode=verify-full '
              f'sslrootcert={CA} connect_timeout=3" -X -q -At -v ON_ERROR_STOP=1 -c "$1"')
    return lib.dexec(ops_cid, "sh", "-c", script, "sh", sql, check=check, timeout=30)


def expect(name: str, opis: str, res, *, ok: bool, contains: str = "") -> dict:
    """Wynik testu bezpieczeństwa: oczekiwany sukces (ok=True) albo odmowa zawierająca `contains`."""
    text = (res.stdout + res.stderr).strip()
    if ok:
        passed = res.returncode == 0
    else:
        passed = res.returncode != 0 and contains.lower() in text.lower()
    return {"test": name, "opis": opis, "oczekiwane": "sukces" if ok else f"odmowa: „{contains}”",
            "kod_wyjscia": res.returncode, "wynik": text[-500:], "zaliczony": passed}


# --------------------------------------------------------------------------- etapy

def start_environment(c: lib.Compose, latency_ms: int, jitter_ms: int) -> dict:
    c("down", "-v", "--remove-orphans", check=False, timeout=120)
    t0 = time.monotonic()
    c("up", "-d", "--wait", "db-primary", "vpn-link", timeout=300)
    t_primary = time.monotonic() - t0
    toxic = {"name": "wan_latency", "type": "latency", "stream": "downstream", "toxicity": 1.0,
             "attributes": {"latency": latency_ms, "jitter": jitter_ms}}
    lib.http_json("POST", f"{TOXI_API}/proxies/edge-pg/toxics", toxic)
    proxies = lib.http_json("GET", f"{TOXI_API}/proxies")

    t1 = time.monotonic()
    c("up", "-d", "db-replica", "dr-ops", timeout=300)
    rep = c.cid("db-replica")

    def streaming() -> bool:
        rows = psql_json(rep, "postgres", "SELECT status FROM pg_stat_wal_receiver")
        return bool(rows) and rows[0]["status"] == "streaming"

    lib.wait_until(streaming, timeout=180, interval=0.5, what="replika w stanie streaming")
    return {"start_bazy_glownej_s": round(t_primary, 2), "klon_i_start_repliki_s": round(time.monotonic() - t1, 2),
            "toxiproxy": proxies}


def security_tests(c: lib.Compose) -> list:
    rep, ops = c.cid("db-replica"), c.cid("dr-ops")
    tests = []

    r = lib.dexec(rep, "psql", REPL_OK, "-X", "-At", "-c", "IDENTIFY_SYSTEM", user="postgres", check=False, timeout=20)
    tests.append(expect("TLS-01", "replikacja przez tunel z verify-full (kontrola pozytywna)", r, ok=True))

    r = lib.dexec(rep, "psql", REPL_OK.replace("sslmode=verify-full", "sslmode=disable"), "-X", "-At",
                  "-c", "IDENTIFY_SYSTEM", user="postgres", check=False, timeout=20)
    tests.append(expect("TLS-02", "replikacja bez TLS — pg_hba dopuszcza tylko hostssl", r, ok=False,
                        contains="no encryption"))

    r = lib.dexec(rep, "psql", REPL_OK.replace("host=edge-db.vpn", "host=10.207.6.20"), "-X", "-At",
                  "-c", "IDENTIFY_SYSTEM", user="postgres", check=False, timeout=20)
    tests.append(expect("TLS-03", "połączenie po adresie IP — nazwa spoza SAN certyfikatu", r, ok=False,
                        contains="does not match host name"))

    r = lib.dexec(rep, "psql", REPL_OK.replace(CA, "/etc/ssl/certs/ca-certificates.crt"), "-X", "-At",
                  "-c", "IDENTIFY_SYSTEM", user="postgres", check=False, timeout=20)
    tests.append(expect("TLS-04", "zaufanie do publicznych CA zamiast lokalnego CA projektu", r, ok=False,
                        contains="certificate verify failed"))

    r = c("run", "--rm", "--no-deps", "-T", "--entrypoint", "psql", "rpo-probe",
          "host=db-primary port=5432 user=replicator replication=true sslmode=verify-full "
          "sslrootcert=/run/secrets/ca.crt connect_timeout=5", "-X", "-At", "-c", "IDENTIFY_SYSTEM",
          check=False, timeout=60)
    tests.append(expect("SEG-01", "replikacja spoza tunelu (z net-edge-data) — odrzucona przez pg_hba", r,
                        ok=False, contains="no pg_hba.conf entry for replication connection"))

    r = lib.dexec(ops, "psql", "host=edge-db.vpn port=15432 dbname=orders user=app_rw sslmode=verify-full "
                  f"sslrootcert={CA} connect_timeout=3", "-X", "-At", "-c", "SELECT 1", check=False, timeout=20)
    tests.append(expect("SEG-02", "z warstwy danych DR nie ma ścieżki do tunelu ani do Edge", r, ok=False,
                        contains="could not translate host name"))
    return tests


def sample_lag(prim: str, seconds: float) -> list:
    samples, t_end = [], time.monotonic() + seconds
    while time.monotonic() < t_end:
        rows = psql_json(prim, "postgres",
                         "SELECT extract(epoch FROM replay_lag) AS replay_lag_s, "
                         "pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS replay_lag_bytes "
                         "FROM pg_stat_replication WHERE application_name = 'db-replica'")
        if rows:
            samples.append(rows[0])
        time.sleep(1)
    return samples


def snapshot(c: lib.Compose) -> dict:
    prim, rep = c.cid("db-primary"), c.cid("db-replica")
    return {
        "pg_stat_replication_ssl": psql_json(prim, "postgres", """
            SELECT r.application_name, host(r.client_addr) AS client_addr, r.state, r.sync_state,
                   r.write_lag::text, r.flush_lag::text, r.replay_lag::text,
                   pg_wal_lsn_diff(pg_current_wal_lsn(), r.replay_lsn) AS replay_lag_bytes,
                   s.ssl, s.version AS tls_version, s.cipher, s.bits
            FROM pg_stat_replication r JOIN pg_stat_ssl s ON s.pid = r.pid"""),
        "pg_replication_slots": psql_json(prim, "postgres",
                                          "SELECT slot_name, slot_type, active, wal_status FROM pg_replication_slots"),
        "pg_stat_wal_receiver": psql_json(rep, "postgres",
                                          "SELECT status, sender_host, sender_port, slot_name, conninfo "
                                          "FROM pg_stat_wal_receiver"),
        "wiersze_primary": psql_json(prim, "orders", "SELECT count(*) AS n, max(client_seq) AS max_client_seq "
                                                     "FROM rpo_probe")[0],
        "wiersze_replika": psql_json(rep, "orders", "SELECT count(*) AS n, max(client_seq) AS max_client_seq "
                                                    "FROM rpo_probe")[0],
    }


ACK = re.compile(r"^(\d+) ACK (\d+) (\d+)$")


def failover(c: lib.Compose) -> dict:
    prim, rep, ops = c.cid("db-primary"), c.cid("db-replica"), c.cid("dr-ops")
    probe = c.cid("rpo-probe")

    t_kill0 = time.time()
    lib.run(["docker", "kill", prim])                       # S5: nagła awaria ośrodka („zanik zasilania”)
    t_kill = time.time()

    state = psql_json(rep, "orders", """
        SELECT pg_is_in_recovery() AS w_odtwarzaniu, pg_last_wal_receive_lsn()::text AS receive_lsn,
               pg_last_wal_replay_lsn()::text AS replay_lsn,
               pg_last_xact_replay_timestamp() AS ostatnia_transakcja""")[0]   # RB-01 krok 3
    t_state = time.time()

    t_p0 = time.time()
    pr = ops_psql(ops, "dr_operator", "postgres", "SELECT pg_promote(true, 60)")   # RB-01 krok 4
    t_p1 = time.time()

    attempts, first_write = 0, None
    while True:                                              # RB-01 krok 6 (test dymny zapisu)
        attempts += 1
        w = ops_psql(ops, "app_rw", "orders",
                     "INSERT INTO rpo_probe(client_seq) VALUES (-1) RETURNING seq", check=False)
        if w.returncode == 0:
            first_write = time.time()
            break
        if time.time() - t_p1 > 60:
            raise RuntimeError(f"brak udanego zapisu po promocji: {w.stderr}")
        time.sleep(0.1)

    lib.run(["docker", "kill", probe], check=False)
    probe_log = lib.run(["docker", "logs", probe], check=False)
    probe_text = probe_log.stdout + probe_log.stderr
    acks = [(int(m.group(1)), int(m.group(2))) for m in map(ACK.match, probe_text.splitlines()) if m]
    ack_ts = {seq: ts for ts, seq in acks}
    max_acked = max(ack_ts) if ack_ts else 0

    after = psql_json(rep, "orders", """
        SELECT count(*) FILTER (WHERE client_seq > 0) AS n,
               max(client_seq) FILTER (WHERE client_seq > 0) AS max_client_seq,
               pg_is_in_recovery() AS w_odtwarzaniu,
               substr(pg_walfile_name(pg_current_wal_lsn()), 1, 8) AS timeline
        FROM rpo_probe""")[0]
    max_rep = after["max_client_seq"] or 0
    lost = max(0, max_acked - max_rep)
    window_ms = (ack_ts[max_acked] - ack_ts[max_rep]) if lost and max_rep in ack_ts else 0

    least_priv = [
        expect("PRIV-01", "dr_operator: promocja repliki (pg_promote) — dozwolona", pr, ok=True),
        expect("PRIV-02", "dr_operator: dostęp do bazy danych biznesowych orders — zabroniony",
               ops_psql(ops, "dr_operator", "orders", "SELECT count(*) FROM rpo_probe", check=False),
               ok=False, contains="no pg_hba.conf entry"),
        expect("PRIV-03", "dr_operator: odczyt katalogu haseł pg_authid — zabroniony",
               ops_psql(ops, "dr_operator", "postgres", "SELECT count(*) FROM pg_authid", check=False),
               ok=False, contains="permission denied"),
    ]

    rep_log = c.logs("db-replica")
    t_req = t_ready = None
    for line in rep_log.splitlines():
        if "received promote request" in line:
            t_req = lib.pg_log_time(line)
        if t_req and "database system is ready to accept connections" in line:
            t_ready = lib.pg_log_time(line)

    return {
        "czas_awarii_utc": lib.iso(t_kill),
        "docker_kill_s": round(t_kill - t_kill0, 3),
        "stan_repliki_w_chwili_awarii": state,
        "zapis_stanu_repliki_s": round(t_state - t_kill, 3),
        "promocja_wynik": pr.stdout.strip(),
        "promocja_klient_s": round(t_p1 - t_p0, 3),
        "promocja_serwer_s": round(t_ready - t_req, 3) if (t_req and t_ready) else None,
        "pierwszy_zapis_po_promocji_s": round(first_write - t_p1, 3),
        "proby_zapisu": attempts,
        "awaria_do_pierwszego_zapisu_s": round(first_write - t_kill, 3),
        "po_promocji": after,
        "sonda": {"potwierdzone_zapisy": len(ack_ts), "ostatni_potwierdzony": max_acked,
                  "ostatni_na_nowej_bazie": max_rep, "utracone_potwierdzone_zapisy": lost,
                  "okno_utraty_ms": window_ms},
        "najmniejsze_uprawnienia": least_priv,
        "_logi": {"rpo-probe.log": probe_text},
    }


def one_run(c: lib.Compose, n: int, args) -> tuple[dict, dict]:
    lib.log(f"przebieg {n}: start środowiska (opóźnienie WAN {args.latency} ms ± {args.jitter} ms)")
    result = {"przebieg": n, "start_utc": lib.iso()}
    logs = {}
    try:
        result["srodowisko"] = start_environment(c, args.latency, args.jitter)
        lib.log(f"przebieg {n}: replika streamuje; testy TLS i segmentacji")
        result["testy_bezpieczenstwa"] = security_tests(c)

        lib.log(f"przebieg {n}: sonda RPO zapisuje co 100 ms przez {args.load} s")
        c("up", "-d", "rpo-probe", timeout=120)
        result["opoznienie_replikacji_probki"] = sample_lag(c.cid("db-primary"), args.load)
        result["przed_awaria"] = snapshot(c)

        lib.log(f"przebieg {n}: docker kill db-primary → promocja repliki")
        fo = failover(c)
        logs.update(fo.pop("_logi"))
        result["przelaczenie"] = fo
        lib.log(f"przebieg {n}: promocja {fo['promocja_klient_s']} s, awaria→zapis "
                f"{fo['awaria_do_pierwszego_zapisu_s']} s, utracone potwierdzone zapisy: "
                f"{fo['sonda']['utracone_potwierdzone_zapisy']}")
        result["status"] = "ukończony"
    except Exception as e:  # noqa: BLE001 — błąd przebiegu też jest wynikiem; logi zbieramy niżej
        result["status"] = "błąd"
        result["blad"] = str(e)[-3000:]
        lib.log(f"przebieg {n}: BŁĄD — {str(e).splitlines()[0]}")
    finally:
        for svc in ("db-primary", "vpn-link", "db-replica"):
            logs[f"{svc}.log"] = c.logs(svc)
        result["koniec_utc"] = lib.iso()
    return result, logs


def summarize(runs: list, meta: dict) -> tuple[dict, str]:
    done = [r for r in runs if r.get("status") == "ukończony"]
    fo = [r["przelaczenie"] for r in done]
    lag_bytes = [s["replay_lag_bytes"] for r in done for s in r["opoznienie_replikacji_probki"]
                 if s.get("replay_lag_bytes") is not None]
    lag_s = [s["replay_lag_s"] for r in done for s in r["opoznienie_replikacji_probki"]
             if s.get("replay_lag_s") is not None]
    sec = [t for r in done for t in r["testy_bezpieczenstwa"]] + [t for f in fo for t in f["najmniejsze_uprawnienia"]]

    def tls_ok(r) -> bool:
        s = r["przed_awaria"]
        recv = s["pg_stat_wal_receiver"][0] if s["pg_stat_wal_receiver"] else {}
        ssl = s["pg_stat_replication_ssl"][0] if s["pg_stat_replication_ssl"] else {}
        return (recv.get("sender_host") == "edge-db.vpn" and "sslmode=verify-full" in recv.get("conninfo", "")
                and ssl.get("ssl") is True)

    agg = {
        "przebiegi": len(runs),
        "ukonczone": len(done),
        "promocja_klient_s": lib.stats([f["promocja_klient_s"] for f in fo]),
        "promocja_serwer_s": lib.stats([f["promocja_serwer_s"] for f in fo]),
        "awaria_do_pierwszego_zapisu_s": lib.stats([f["awaria_do_pierwszego_zapisu_s"] for f in fo]),
        "utracone_potwierdzone_zapisy": lib.stats([f["sonda"]["utracone_potwierdzone_zapisy"] for f in fo]),
        "okno_utraty_ms": lib.stats([f["sonda"]["okno_utraty_ms"] for f in fo]),
        "opoznienie_replikacji_bajty": lib.stats(lag_bytes),
        "opoznienie_replikacji_s": lib.stats(lag_s),
        "testy_bezpieczenstwa_zaliczone": f"{sum(t['zaliczony'] for t in sec)}/{len(sec)}",
    }
    criteria = {
        "replikacja przez proxy z sslmode=verify-full": bool(done) and all(tls_ok(r) for r in done),
        "promocja ≤ 10 s": bool(fo) and all(f["promocja_klient_s"] <= 10 for f in fo),
        "zapis po promocji działa": bool(fo) and all(f["proby_zapisu"] >= 1 for f in fo),
        "czas i liczba utraconych wierszy zapisane": bool(fo),
        "testy TLS, segmentacji i uprawnień zaliczone": bool(sec) and all(t["zaliczony"] for t in sec),
        "wszystkie przebiegi ukończone": len(done) == len(runs),
    }
    agg["kryteria"] = criteria
    agg["wynik"] = "SUKCES" if all(criteria.values()) else "NIEPOWODZENIE"

    first = done[0] if done else None
    lines = [
        "# PoC-1 — replikacja przez tunel z pełnym TLS i promocja repliki",
        "",
        f"**Wynik: {agg['wynik']}** · data: {meta['srodowisko']['data_utc']} · przebiegi: "
        f"{agg['ukonczone']}/{agg['przebiegi']} · opóźnienie WAN (Toxiproxy): {meta['parametry']['opoznienie_wan_ms']} ms "
        f"± {meta['parametry']['jitter_ms']} ms · obciążenie: zapis co 100 ms przez {meta['parametry']['czas_obciazenia_s']} s",
        "",
        "Plik wygenerowany automatycznie przez `poc/poc1-replikacja/run_poc1.py`. Surowe dane: `wyniki.json`, "
        "logi: `przebieg-N/`, sumy kontrolne: `SHA256SUMS`.",
        "",
        "## Kryteria sukcesu (dokument 13)",
        "",
        "| Kryterium | Spełnione |",
        "|---|---|",
    ]
    lines += [f"| {k} | {'tak' if v else '**nie**'} |" for k, v in criteria.items()]
    lines += [
        "",
        "## Pomiary",
        "",
        "| Miara | min | mediana | max |",
        "|---|---|---|---|",
    ]

    def row(label: str, key: str) -> str:
        s = agg[key]
        return f"| {label} | {s.get('min', '—')} | {s.get('mediana', '—')} | {s.get('max', '—')} |"

    lines += [
        row("Promocja `pg_promote(true, 60)` — po stronie klienta, z połączeniem TLS [s]", "promocja_klient_s"),
        row("Promocja — po stronie serwera, z logu (żądanie → gotowość) [s]", "promocja_serwer_s"),
        row("Awaria (`docker kill`) → pierwszy udany zapis na nowej bazie głównej [s]", "awaria_do_pierwszego_zapisu_s"),
        row("Utracone zapisy potwierdzone klientowi [szt.]", "utracone_potwierdzone_zapisy"),
        row("Okno utraty danych [ms]", "okno_utraty_ms"),
        row("Opóźnienie replikacji pod obciążeniem — replay lag [s]", "opoznienie_replikacji_s"),
        row("Opóźnienie replikacji pod obciążeniem [bajty WAL]", "opoznienie_replikacji_bajty"),
        "",
        "Czas „awaria → pierwszy zapis” obejmuje zapis stanu repliki, promocję i test dymny wykonane "
        "natychmiast po awarii przez skrypt. **Nie obejmuje** wykrycia awarii (alert) ani decyzji operatora — "
        "te wchodzą do RTO całkowitego mierzonego w teście DR-01 (dokument 06). Czasy zawierają narzut "
        "`docker exec` (ok. 0,1 s na wywołanie).",
        "",
        "## Testy bezpieczeństwa",
        "",
        "| Test | Opis | Oczekiwane | Zaliczony |",
        "|---|---|---|---|",
    ]
    if first:
        for t in first["testy_bezpieczenstwa"] + first["przelaczenie"]["najmniejsze_uprawnienia"]:
            lines.append(f"| {t['test']} | {t['opis']} | {t['oczekiwane']} | {'tak' if t['zaliczony'] else '**nie**'} |")
        s = first["przed_awaria"]
        ssl = s["pg_stat_replication_ssl"][0] if s["pg_stat_replication_ssl"] else {}
        recv = s["pg_stat_wal_receiver"][0] if s["pg_stat_wal_receiver"] else {}
        lines += [
            "",
            f"Tabela z przebiegu 1 (wyniki wszystkich przebiegów: `wyniki.json`; zaliczone łącznie: "
            f"{agg['testy_bezpieczenstwa_zaliczone']}).",
            "",
            "## Stan replikacji przed awarią (przebieg 1)",
            "",
            f"- `pg_stat_replication` (Edge): stan `{ssl.get('state')}`, tryb `{ssl.get('sync_state')}`, klient "
            f"`{ssl.get('client_addr')}` (adres proxy `vpn-link` w N05), TLS: `{ssl.get('ssl')}`, "
            f"`{ssl.get('tls_version')}`, `{ssl.get('cipher')}`.",
            f"- `pg_stat_wal_receiver` (DR): stan `{recv.get('status')}`, nadawca `{recv.get('sender_host')}:"
            f"{recv.get('sender_port')}`, slot `{recv.get('slot_name')}`.",
            f"- Połączenie repliki: `{recv.get('conninfo')}`",
        ]
    lines += ["", "## Przebiegi", "", "| # | Status | Promocja [s] | Awaria → zapis [s] | Potwierdzone | Utracone | Oś czasu po promocji |",
              "|---|---|---|---|---|---|---|"]
    for r in runs:
        f = r.get("przelaczenie")
        if f:
            lines.append(f"| {r['przebieg']} | {r['status']} | {f['promocja_klient_s']} | "
                         f"{f['awaria_do_pierwszego_zapisu_s']} | {f['sonda']['potwierdzone_zapisy']} | "
                         f"{f['sonda']['utracone_potwierdzone_zapisy']} | {f['po_promocji']['timeline']} |")
        else:
            lines.append(f"| {r['przebieg']} | {r['status']} | — | — | — | — | — |")
    lines += ["", "## Środowisko", ""]
    lines += [f"- {k}: {v}" for k, v in meta["srodowisko"].items()]
    lines += [f"- obraz `{k}`: `{v}`" for k, v in meta["obrazy"].items()]
    lines += [f"- pgBackRest w obrazie: {meta['pgbackrest']}", ""]
    return agg, "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=int, default=3, help="liczba przebiegów (domyślnie 3)")
    ap.add_argument("--load", type=int, default=20, help="czas zapisu sondy przed awarią [s]")
    ap.add_argument("--latency", type=int, default=20, help="opóźnienie WAN Toxiproxy [ms]")
    ap.add_argument("--jitter", type=int, default=5, help="wahania opóźnienia WAN [ms]")
    ap.add_argument("--keep", action="store_true", help="nie usuwaj środowiska po ostatnim przebiegu")
    ap.add_argument("--rebuild", action="store_true", help="przebuduj obraz PostgreSQL + pgBackRest")
    args = ap.parse_args()

    pgbr = lib.ensure_image(args.rebuild)
    secrets = lib.gen_secrets(HERE / ".secrets", SECRET_NAMES)
    lib.gen_pki(HERE / ".pki", PKI_SPECS)
    c = lib.Compose(HERE, PROJECT, profiles=["probe"])

    out_dir = lib.EVIDENCE_DIR / "PoC-1" / lib.stamp()
    meta = {"srodowisko": lib.environment_info(), "obrazy": lib.image_ids(IMAGES), "pgbackrest": pgbr,
            "parametry": {"przebiegi": args.runs, "czas_obciazenia_s": args.load,
                          "opoznienie_wan_ms": args.latency, "jitter_ms": args.jitter}}
    runs, files = [], {}
    for n in range(1, args.runs + 1):
        result, logs = one_run(c, n, args)
        runs.append(result)
        files.update({f"przebieg-{n}/{k}": v for k, v in logs.items()})
        files[f"przebieg-{n}/wynik.json"] = lib.jdump(result)
        if n < args.runs or not args.keep:
            c("down", "-v", "--remove-orphans", check=False, timeout=120)

    agg, summary = summarize(runs, meta)
    files["wyniki.json"] = lib.jdump({"meta": meta, "podsumowanie": agg, "przebiegi": runs})
    files["podsumowanie.md"] = summary
    lib.write_evidence(out_dir, files, list(secrets.values()))
    lib.log(f"wynik: {agg['wynik']} — dowody: {out_dir.relative_to(lib.ROOT)}")
    print(json.dumps({k: v for k, v in agg.items() if k != "kryteria"}, ensure_ascii=False, indent=2))
    print(json.dumps(agg["kryteria"], ensure_ascii=False, indent=2))
    return 0 if agg["wynik"] == "SUKCES" else 1


if __name__ == "__main__":
    sys.exit(main())
