#!/usr/bin/env python3
"""Sterownik testów odbiorczych DR-01 i DR-02 z pomiarem RTO/RPO (US-45; dokumenty 06 §8 i 09 §6).

    python3 scripts/dr_test.py DR-01 --runs 3      # make test-dr T=DR-01 RUNS=3
    python3 scripts/dr_test.py DR-02 --runs 3

Każdy przebieg zaczyna się od świeżego środowiska (down -v, make up, make seed) z sondą rpo-probe
(profil `test`) i zostawia katalog evidence/<test>/<czas>/ z report.json, timeline.jsonl, probe.jsonl,
alerts.json, logs.txt, logiem wstrzyknięć chaos/ i dowodami procedury (rb01/ albo rb02/), plus SHA256SUMS.

DR-01: zapisy kontrolne → S5 (docker kill app-primary, db-primary; T_fail) → AL-02 EdgeSiteDown firing
       (T_detect) → `scripts/failover.py` (T_decision, RB-01) → T_restored → SEC-09 (stary primary
       uruchomiony ponownie nie dostaje ruchu ani zapisów).
DR-02: zapisy kontrolne → S6 (uszkodzenie logiczne; T_fail, xid) → wykrycie (stałe opóźnienie
       --wykrycie-s) → `scripts/restore.py --xid` (T_decision, RB-02) → T_restored.

Definicje (dokument 06, §8): T_restored — pierwszy potwierdzony zapis kontrolny po awarii, po którym
usługa działa nieprzerwanie ≥ 10 s; RTO całkowite = T_restored − T_fail; RTO techniczne =
T_restored − T_decision; TTD = T_detect − T_fail; RPO — czas potwierdzenia ostatniego zapisu
potwierdzonego przed T_fail minus czas potwierdzenia ostatniego takiego zapisu obecnego w bazie po
odtworzeniu (0, gdy nic nie zginęło). Zegar: host (UTC, ms) — ograniczenie L-08.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ["COMPOSE_FILE"] = "docker-compose.yml"          # standardowe środowisko, bez nakładki S1
os.environ["COMPOSE_PROFILES"] = "core,monitoring,test"   # z rpo-probe
os.environ.setdefault("FENIKS_OPERATOR", "sterownik dr_test.py")

from opslib import (  # noqa: E402
    ROOT,
    OpsError,
    Timeline,
    compose,
    evidence_dir,
    gateway_state,
    iso,
    parse_iso,
    prom_alerts,
    prom_query,
    psql,
    run,
    utc_now,
    wait_for,
    write_sha256sums,
)

PY = sys.executable
GOALS = {
    "DR-01": {"rto_calkowite_s": 300, "rto_techniczne_s": 60, "rpo_s": 30},
    "DR-02": {"rto_calkowite_s": 1800, "rpo_s": 300},
}


# --------------------------------------------------------------------------- środowisko

def reset_env(tl: Timeline) -> None:
    # tryb stosu dla późniejszych `make …` / `docker compose …` (jak w make demo-m5, Makefile)
    (ROOT / ".env").write_text("# Wygenerowane przez scripts/dr_test.py — tryb stosu dla docker compose i make\n"
                               f"COMPOSE_FILE={os.environ['COMPOSE_FILE']}\n"
                               f"COMPOSE_PROFILES={os.environ['COMPOSE_PROFILES']}\n")
    compose("--profile", "*", "down", "-v", "--remove-orphans", timeout=300)
    for v in run(["docker", "volume", "ls", "-q", "--filter", "label=feniks.pitr=true"]).stdout.split():
        run(["docker", "volume", "rm", v], check=False)
    t0 = time.monotonic()
    run(["make", "up"], timeout=900)
    run(["make", "seed"], timeout=900)
    tl.event("srodowisko", opis=f"down -v, make up, make seed w {time.monotonic() - t0:.0f} s")


def probe_records() -> list[dict]:
    r = compose("logs", "--no-log-prefix", "--no-color", "rpo-probe", check=False, timeout=60)
    recs = []
    for line in r.stdout.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if "seq" in rec:
            rec["_sent"] = parse_iso(rec["sent"])
            if rec.get("confirmed"):
                rec["_conf"] = parse_iso(rec["confirmed"])
            recs.append(rec)
    return recs


def ok(rec: dict) -> bool:
    return 200 <= rec.get("status", 0) < 300


def warmup(tl: Timeline, seconds: float) -> None:
    wait_for(lambda: sum(ok(r) for r in probe_records()) >= 5, timeout=120, interval=2,
             what="rpo-probe potwierdza zapisy")
    time.sleep(seconds)
    recs = probe_records()
    tl.event("rozgrzewka", opis=f"{sum(ok(r) for r in recs)} potwierdzonych zapisów kontrolnych przed awarią")


def restored_since(recs: list[dict], since: dt.datetime, hold_s: float = 10.0) -> dt.datetime | None:
    """T_restored: pierwszy potwierdzony zapis po `since`, po którym wszystkie próby przez ≥ hold_s są udane."""
    after = [r for r in recs if r["_sent"] >= since]
    for i, r in enumerate(after):
        if not ok(r):
            continue
        t = r["_conf"]
        window = [x for x in after[i:] if x["_sent"] <= t + dt.timedelta(seconds=hold_s)]
        if window and all(ok(x) for x in window) and after[-1]["_sent"] >= t + dt.timedelta(seconds=hold_s):
            return t
    return None


def wait_restored(since: dt.datetime, timeout: float) -> tuple[dt.datetime, list[dict]]:
    def check():
        recs = probe_records()
        t = restored_since(recs, since)
        return (t, recs) if t else None
    return wait_for(check, timeout=timeout, interval=2, what="usługa działa nieprzerwanie 10 s (zapisy kontrolne)")


def rpo(recs: list[dict], t_fail: dt.datetime, present: set[tuple[str, int]]) -> dict:
    a = [r for r in recs if ok(r) and r["_conf"] < t_fail]
    lost = [r for r in a if (r["run_id"], r["seq"]) not in present]
    kept = [r for r in a if (r["run_id"], r["seq"]) in present]
    if not a:
        return {"rpo_s": None, "utracone": 0, "potwierdzone_przed_awaria": 0}
    last_a = max(a, key=lambda r: r["_conf"])
    last_kept = max(kept, key=lambda r: r["_conf"]) if kept else None
    value = 0.0 if not lost else (
        (last_a["_conf"] - last_kept["_conf"]).total_seconds() if last_kept else None)
    return {"rpo_s": round(value, 3) if value is not None else None, "utracone": len(lost),
            "potwierdzone_przed_awaria": len(a), "utracone_seq": [r["seq"] for r in lost][:50],
            "ostatni_potwierdzony_przed_awaria": iso(last_a["_conf"])}


def heartbeats_in(service: str, run_ids: set[str]) -> set[tuple[str, int]]:
    ids = ",".join("'" + r.replace("'", "") + "'" for r in run_ids) or "''"
    out = psql(service, f"select run_id || ' ' || seq from heartbeats where run_id in ({ids})", db="orders",
               timeout=120)
    res = set()
    for line in out.splitlines():
        rid, seq = line.rsplit(" ", 1)
        res.add((rid, int(seq)))
    return res


def chaos(scenario: str, out: Path, *extra: str) -> tuple[list[dict], subprocess.CompletedProcess]:
    d = out / "chaos"
    r = run([PY, str(ROOT / "chaos" / "chaos.py"), scenario, "--katalog", str(d), *extra], check=False, timeout=900)
    (out / f"chaos-{scenario}.txt").write_text(r.stdout + r.stderr)
    logs = sorted(d.glob("*/wstrzykniecia.jsonl"))
    if not logs:
        raise OpsError(f"chaos {scenario}: brak logu wstrzyknięć (kod {r.returncode}): {(r.stdout + r.stderr)[-500:]}")
    events = [json.loads(x) for x in logs[-1].read_text().splitlines() if x.strip()]
    return events, r


def first_event(events: list[dict], kind: str, name: str | None = None) -> dict:
    for e in events:
        if e.get("zdarzenie") == kind and (name is None or e.get("krok") == name):
            return e
    raise OpsError(f"brak zdarzenia {kind}/{name} w logu wstrzyknięć")


def collect(out: Path, t_from: dt.datetime, recs: list[dict]) -> None:
    with (out / "probe.jsonl").open("w") as f:
        for r in recs:
            f.write(json.dumps({k: v for k, v in r.items() if not k.startswith("_")}, ensure_ascii=False) + "\n")
    start = t_from.timestamp() - 60
    series = prom_query("ALERTS", range_s=(start, time.time(), 5))
    alerts = []
    for s in series:
        ts = [float(v[0]) for v in s["values"]]
        alerts.append({**s["metric"], "od": iso(dt.datetime.fromtimestamp(ts[0], dt.UTC)),
                       "do": iso(dt.datetime.fromtimestamp(ts[-1], dt.UTC))})
    (out / "alerts.json").write_text(json.dumps(sorted(alerts, key=lambda a: a["od"]), ensure_ascii=False, indent=2))
    since = (utc_now() - t_from).total_seconds() + 120
    logs = compose("logs", "--no-color", "--timestamps", "--since", f"{int(since)}s", "gateway", "app-primary",
                   "app-standby", "db-primary", "db-replica", check=False, timeout=120)
    (out / "logs.txt").write_text(logs.stdout + logs.stderr)


def alert_firing(name: str) -> dict | None:
    for a in prom_alerts():
        if a["labels"].get("alertname") == name and a["state"] == "firing":
            return a
    return None


# --------------------------------------------------------------------------- DR-01

def sec09(tl: Timeline, t_decision: dt.datetime) -> dict:
    """SEC-09: po przełączeniu stary db-primary i app-primary wracają — bez ruchu (MAINT) i bez zapisów."""
    compose("start", "db-primary", "app-primary", check=False, timeout=120)
    try:
        wait_for(lambda: psql("db-primary", "select 1", check=False) == "1", timeout=180, interval=2,
                 what="stary db-primary uruchomiony")
    except OpsError as e:
        return {"wynik": "blad", "opis": str(e)}
    time.sleep(20)  # czas na ewentualny ruch: sonda pisze co 1 s
    gw = gateway_state()
    writes = psql("db-primary", f"select count(*) from heartbeats where committed_at > '{iso(t_decision)}'",
                  db="orders", check=False)
    recs = probe_records()
    last = [r for r in recs if ok(r)][-10:]
    sites = sorted({r.get("site") for r in last})
    passed = gw.get("edge") == "MAINT" and writes == "0" and sites == ["dr"]
    res = {"wynik": "zaliczony" if passed else "niezaliczony", "brama": gw,
           "zapisy_na_starym_primary_po_decyzji": writes, "osrodek_ostatnich_zapisow": sites}
    tl.event("SEC-09", res["wynik"], **res)
    compose("kill", "app-primary", "db-primary", check=False, timeout=60)
    return res


def run_dr01(n: int, args) -> dict:
    out = evidence_dir("DR-01")
    tl = Timeline(out / "timeline.jsonl", f"DR-01/{n}")
    rep: dict = {"test": "DR-01", "przebieg": n, "katalog": out.name, "cele": GOALS["DR-01"]}
    reset_env(tl)
    warmup(tl, args.rozgrzewka_s)
    t_start = utc_now()

    events, _ = chaos("S5", out, "--po-awarii-s", "3")
    t_fail = parse_iso(first_event(events, "wstrzykniecie")["czas"])
    rep["T_fail"] = iso(t_fail)
    tl.event("awaria", opis="S5: docker kill app-primary, db-primary", T_fail=rep["T_fail"])

    a = wait_for(lambda: alert_firing("EdgeSiteDown"), timeout=300, interval=1, what="AL-02 EdgeSiteDown firing")
    t_detect = utc_now()
    rep["T_detect"], rep["AL02_activeAt"] = iso(t_detect), a.get("activeAt")
    tl.event("wykrycie", opis="AL-02 EdgeSiteDown firing", T_detect=rep["T_detect"])

    t_decision = utc_now()
    rep["T_decision"] = iso(t_decision)
    r = run([PY, str(ROOT / "scripts" / "failover.py"), "--reason", f"DR-01 przebieg {n}: AL-02 EdgeSiteDown",
             "--out", str(out / "rb01")], check=False, timeout=600)
    (out / "failover.txt").write_text(r.stdout + r.stderr)
    rep["failover_kod"] = r.returncode
    rb = json.loads((out / "rb01" / "report.json").read_text())
    rep["rb01"] = {k: rb.get(k) for k in ("wynik", "kroki_s", "rto_techniczne_skrypt_s", "T_promoted", "T_smoke_ok")}
    tl.event("przelaczenie", "ok" if r.returncode == 0 else "blad", kod=r.returncode)

    t_restored, recs = wait_restored(t_fail, timeout=300)
    present = heartbeats_in("db-replica", {x["run_id"] for x in recs})
    rep["T_restored"] = iso(t_restored)
    rep["TTD_s"] = round((t_detect - t_fail).total_seconds(), 3)
    rep["rto_calkowite_s"] = round((t_restored - t_fail).total_seconds(), 3)
    rep["rto_techniczne_s"] = round((t_restored - t_decision).total_seconds(), 3)
    rep.update(rpo(recs, t_fail, present))
    tl.event("pomiar", opis=f"RTO całk. {rep['rto_calkowite_s']} s, techn. {rep['rto_techniczne_s']} s, "
                            f"RPO {rep['rpo_s']} s, utracone {rep['utracone']}")
    rep["SEC-09"] = sec09(tl, t_decision)
    g = GOALS["DR-01"]
    rep["zaliczony"] = bool(r.returncode == 0 and rep["rto_calkowite_s"] <= g["rto_calkowite_s"]
                            and rep["rto_techniczne_s"] <= g["rto_techniczne_s"]
                            and rep["rpo_s"] is not None and rep["rpo_s"] <= g["rpo_s"])
    collect(out, t_start, probe_records())
    return finish(out, rep)


# --------------------------------------------------------------------------- DR-02

def run_dr02(n: int, args) -> dict:
    out = evidence_dir("DR-02")
    tl = Timeline(out / "timeline.jsonl", f"DR-02/{n}")
    rep: dict = {"test": "DR-02", "przebieg": n, "katalog": out.name, "cele": GOALS["DR-02"]}
    reset_env(tl)
    wait_for(lambda: '"label"' in compose("exec", "-T", "-u", "postgres", "backup-scheduler", "pgbackrest",
                                          "--stanza=feniks", "--output=json", "info", check=False).stdout,
             timeout=600, interval=5, what="pierwsza kopia pełna w repozytorium")
    warmup(tl, args.rozgrzewka_s)
    t_start = utc_now()

    events, _ = chaos("S6", out)
    tgt = first_event(events, "znacznik", "t_target")["parametry"]
    t_fail = parse_iso(tgt["t_target"])  # ostatnia chwila sprzed uszkodzenia (zegar serwera)
    rep["T_fail"], rep["t_target"], rep["xid"] = iso(t_fail), tgt["t_target"], tgt["xid"]
    tl.event("awaria", opis=f"S6: uszkodzenie zamówień, xid {tgt['xid']}", T_fail=rep["T_fail"])

    time.sleep(args.wykrycie_s)  # wykrycie uszkodzenia logicznego (zgłoszenie) — stałe w teście
    t_decision = utc_now()
    rep["T_decision"] = iso(t_decision)
    r = run([PY, str(ROOT / "scripts" / "restore.py"), "--xid", str(tgt["xid"]), "--incident", tgt["t_target"],
             "--out", str(out / "rb02")], check=False, timeout=3600)
    (out / "restore.txt").write_text(r.stdout + r.stderr)
    rep["restore_kod"] = r.returncode
    rb = json.loads((out / "rb02" / "report.json").read_text())
    rep["rb02"] = {k: rb.get(k) for k in ("wynik", "kroki_s", "rto_techniczne_skrypt_s", "linia_czasu")}
    rep["walidacja"] = rb.get("walidacja")
    tl.event("odtworzenie", "ok" if r.returncode == 0 else "blad", kod=r.returncode)

    t_restored, recs = wait_restored(t_decision, timeout=600)
    present = heartbeats_in("db-primary", {x["run_id"] for x in recs})
    rep["T_restored"] = iso(t_restored)
    rep["rto_calkowite_s"] = round((t_restored - t_fail).total_seconds(), 3)
    rep["rto_techniczne_s"] = round((t_restored - t_decision).total_seconds(), 3)
    rep.update(rpo(recs, t_fail, present))
    after = [x for x in recs if ok(x) and t_fail <= x["_conf"] and (x["run_id"], x["seq"]) not in present]
    rep["odrzucone_po_incydencie"] = len(after)
    tl.event("pomiar", opis=f"RTO całk. {rep['rto_calkowite_s']} s, RPO (sprzed incydentu) {rep['rpo_s']} s, "
                            f"utracone {rep['utracone']}, odrzucone po incydencie {len(after)}")
    g = GOALS["DR-02"]
    val = rep.get("walidacja") or {}
    rep["zaliczony"] = bool(r.returncode == 0 and val.get("wynik") == "ok"
                            and rep["rto_calkowite_s"] <= g["rto_calkowite_s"]
                            and rep["rpo_s"] is not None and rep["rpo_s"] <= g["rpo_s"])
    collect(out, t_start, probe_records())
    return finish(out, rep)


def finish(out: Path, rep: dict) -> dict:
    rep["wynik"] = "zaliczony" if rep["zaliczony"] else "niezaliczony"
    (out / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
    write_sha256sums(out)
    print(f"== {rep['test']} przebieg {rep['przebieg']}: {rep['wynik']} — RTO całk. {rep.get('rto_calkowite_s')} s, "
          f"techn. {rep.get('rto_techniczne_s')} s, RPO {rep.get('rpo_s')} s, utracone {rep.get('utracone')} "
          f"({out.relative_to(ROOT)})", flush=True)
    return rep


def main() -> int:
    p = argparse.ArgumentParser(description="Testy DR-01 (failover) i DR-02 (PITR) z pomiarem RTO/RPO")
    p.add_argument("test", choices=["DR-01", "DR-02"])
    p.add_argument("--runs", type=int, default=1)
    p.add_argument("--rozgrzewka-s", type=float, default=60, help="ruch kontrolny przed awarią [s]")
    p.add_argument("--wykrycie-s", type=float, default=10, help="DR-02: czas do wykrycia uszkodzenia [s]")
    args = p.parse_args()
    if shutil.which("docker") is None:
        sys.exit("brak Docker CLI")
    results = []
    for n in range(1, args.runs + 1):
        try:
            results.append((run_dr01 if args.test == "DR-01" else run_dr02)(n, args))
        except OpsError as e:
            print(f"== {args.test} przebieg {n}: BŁĄD — {e}", file=sys.stderr, flush=True)
            results.append({"przebieg": n, "wynik": "blad", "przyczyna": str(e)})
    passed = sum(r.get("wynik") == "zaliczony" for r in results)
    print(f"{args.test}: {passed}/{len(results)} przebiegów zaliczonych")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
