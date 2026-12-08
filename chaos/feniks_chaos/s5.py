"""S5 — nagła awaria ośrodka Edge („zanik zasilania”): `docker kill` na app-primary i db-primary.

Awaria nagła, bez prekursorów (dok. 08, §3.2) — test DR-01 i kontrola, że model jej nie
„przewiduje”. Sygnał KILL odpowiada zanikowi zasilania: procesy nie kończą pracy, niczego nie
zapisują. `czas` zdarzenia `wstrzykniecie` to T_fail do pomiaru RTO (dok. 06, §8) — chwila tuż
przed wysłaniem polecenia. Stan awarii trwa do decyzji operatora (bez polityki `restart:`).
"""
from __future__ import annotations

import argparse
import time

from .common import replica_status, replication_status
from .injlog import utc_iso
from .lab import Lab, Refused, check_labels
from .parse import split_docker_ts
from .runner import RunContext

TARGETS = ("app-primary", "db-primary")
WAITING_FOR = {"app-primary": "usługa zamówień czeka na US-10/US-11 (PR #59)"}


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--po-awarii-s", type=float, default=30.0,
                   help="jak długo obserwować replikę po awarii [s] (domyślnie 30)")


def make_plan(seed: int, args: argparse.Namespace) -> dict:
    # S5 nie ma parametrów losowych — moment wywołania wybiera operator albo sterownik przebiegu
    return {"uslugi": list(TARGETS), "sygnal": "KILL", "po_awarii_s": args.po_awarii_s}


def recovery(lab: Lab, killed: list[str]) -> list[str]:
    compose = lab.compose_cmd("db-primary")
    return [
        "DR-01 (docelowo): make failover REASON=\"S5\" — RB-01, US-26; po przełączeniu Edge wraca "
        "wyłącznie jako replika (RB-04), więc NIE uruchamiaj ponownie starego db-primary",
        f"laboratorium bez przełączenia: {compose} up -d " + " ".join(killed)
        + " (ten sam wolumen; PostgreSQL odtworzy się po awarii, replika połączy się ponownie)",
    ]


def execute(ctx: RunContext, lab: Lab, plan: dict, args: argparse.Namespace) -> dict:
    present: list[str] = []
    for svc in plan["uslugi"]:
        info = lab.inspect(svc)
        if info is None:
            why = WAITING_FOR.get(svc, "brak kontenera")
            ctx.log.event("pominiete", f"kill_{svc.replace('-', '_')}", cele=[lab.name(svc)], wynik="pominiete",
                          parametry={"przyczyna": "brak_kontenera"}, opis=f"brak kontenera {lab.name(svc)} — {why}")
            ctx.say(f"pomijam {svc}: brak kontenera ({why})")
            continue
        problems = check_labels(info, lab.project, svc)
        if problems:
            raise Refused(f"{lab.name(svc)} nie należy do laboratorium: {'; '.join(problems)}")
        if not info["State"]["Running"]:
            ctx.log.event("pominiete", f"kill_{svc.replace('-', '_')}", cele=[lab.name(svc)], wynik="pominiete",
                          parametry={"przyczyna": "kontener_nie_dziala", "stan": info["State"]["Status"]},
                          opis=f"{lab.name(svc)} już nie działa — nie ma czego zatrzymać")
            continue
        lab.require(svc)
        present.append(svc)
    if "db-primary" not in present:
        raise Refused("db-primary nie działa — S5 nie ma czego zatrzymać")

    before = {"baza_glowna": replication_status(lab), "replika": replica_status(lab)}
    ctx.log.event("znacznik", "stan_przed_awaria", cele=[lab.name("db-primary"), lab.name("db-replica")],
                  parametry=before, opis="stan replikacji tuż przed awarią (kontekst RPO)")

    names = [lab.name(s) for s in present]
    ctx.say(f"docker kill --signal KILL {' '.join(names)}")
    t_fail = time.time()
    lab.kill(present, "KILL")
    t_done = time.time()
    ctx.log.event("wstrzykniecie", "docker_kill", cele=names, ts=t_fail,
                  parametry={"sygnal": "KILL", "uslugi": present, "czas_polecenia_ms": round((t_done - t_fail) * 1000)},
                  opis="nagła awaria ośrodka Edge (zanik zasilania); czas zdarzenia = T_fail")

    states, finished = {}, []
    for svc in present:
        st = lab.state(svc) or {}
        states[svc] = {k: st.get(k) for k in ("Status", "Running", "ExitCode", "OOMKilled", "FinishedAt")}
        ts, _ = split_docker_ts(st.get("FinishedAt") or "")
        if ts:
            finished.append(ts)
    down = all(not s["Running"] for s in states.values())
    ctx.log.event("awaria", "osrodek_edge_zatrzymany", cele=names, ts=max(finished) if finished else t_done,
                  wynik="awaria" if down else "blad", parametry={"kontenery": states},
                  opis="kontenery Edge zatrzymane (czas = FinishedAt z Dockera)" if down
                  else "nie wszystkie kontenery się zatrzymały")
    if not down:
        return {"wynik": "blad", "kod": 1, "opis": "docker kill nie zatrzymał wszystkich kontenerów",
                "parametry": {"kontenery": states}}

    # obserwacja repliki po awarii: walreceiver traci połączenie, ostatni odtworzony WAL = kontekst RPO
    end = time.time() + plan["po_awarii_s"]
    last = None
    while time.time() < end:
        last = replica_status(lab) or last
        time.sleep(min(5.0, max(end - time.time(), 0.0)))
    last = replica_status(lab) or last
    ctx.log.event("znacznik", "stan_repliki_po_awarii", cele=[lab.name("db-replica")], parametry={"replika": last},
                  opis="ostatni odebrany i odtworzony WAL repliki po awarii Edge")
    return {"wynik": "awaria", "kod": 0,
            "opis": "stan awarii pozostaje do decyzji operatora (DR-01: przełączenie RB-01)",
            "parametry": {"t_fail": utc_iso(t_fail), "zatrzymane": present, "stan_koncowy": "Edge niedostępny",
                          "przywracanie": recovery(lab, present)}}
