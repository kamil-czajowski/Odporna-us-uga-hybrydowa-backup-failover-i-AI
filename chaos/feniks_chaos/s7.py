"""S7 — zdarzenia niegroźne: krótkie piki zapisu, kopia pełna (I/O), chwilowe drgania łącza WAN.

Przykłady negatywne dla AI (dok. 08, §3.2): sygnały podobne do prekursorów awarii — rośnie
opóźnienie replikacji, WAL albo I/O — ale nic nie kończy się awarią. Każde zdarzenie samo się
wycofuje (toksyny usunięte, pik zakończony), a na końcu scenariusz sprawdza, że środowisko
wróciło do normy: baza działa, łącze bez toksyn, replika znów odbiera WAL.

Bezpiecznik: gdy pg_wal leży na wolumenie o ograniczonym rozmiarze (nakładka S1), pik zapisu
ma tempo ograniczone do 30% wolnego miejsca na cały czas trwania i kończy się wcześniej, jeśli
wolne miejsce spadnie poniżej 25% wolumenu — S7 nigdy nie może sam wywołać awarii S1.
"""
from __future__ import annotations

import argparse
import time

from . import walgen
from .common import (
    CHAOS_TOXIC_PREFIX,
    STANZA,
    backup_service,
    pgbackrest_info,
    replication_status,
    require_link_normal,
    restore_link,
)
from .lab import Lab
from .observe import Sampler, wal_location
from .plan import S7_KINDS, plan_s7
from .runner import RunContext

BURST_MAX_FRACTION = 0.30   # pik zapisze najwyżej 30% wolnego miejsca wolumenu WAL
BURST_STOP_FREE = 0.25      # przerwij pik, gdy wolne < 25% wolumenu WAL
SETTLE_S = 90.0             # ile czekać na powrót replikacji po ostatnim zdarzeniu


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--czas-s", type=float, default=600.0, help="czas przebiegu [s] (domyślnie 600)")
    p.add_argument("--liczba", type=int, default=None,
                   help="liczba zdarzeń (domyślnie z rozkładu Poissona: --na-godzine × czas)")
    p.add_argument("--na-godzine", type=float, default=6.0, help="średnia liczba zdarzeń na godzinę (domyślnie 6)")
    p.add_argument("--rodzaje", default=",".join(S7_KINDS),
                   help=f"rodzaje zdarzeń, po przecinku (domyślnie {','.join(S7_KINDS)})")
    p.add_argument("--probkowanie-s", type=float, default=5.0, help="odstęp próbek obserwacji [s] (domyślnie 5)")


def make_plan(seed: int, args: argparse.Namespace) -> dict:
    kinds = [k.strip() for k in args.rodzaje.split(",") if k.strip()]
    return plan_s7(seed, czas_s=args.czas_s, liczba=args.liczba, na_godzine=args.na_godzine, rodzaje=kinds)


def _burst(ctx: RunContext, lab: Lab, ev: dict, wal: dict, sampler: Sampler) -> None:
    step = f"s7_{ev['nr']}_pik_zapisu"
    rate = ev["parametry"]["tempo_kibs"] * 1024.0
    duration = ev["czas_s"]
    params = {"zdarzenie_planu": ev["nr"], "tempo_bps": round(rate, 1), "czas_s": duration}
    size = wal["wal"]["rozmiar"] if wal["osobny_wolumen"] else None
    if size:
        free = ((sampler.last or {}).get("wal") or wal["wal"])["wolne"]
        if rate * duration > BURST_MAX_FRACTION * free:
            params["ograniczono_z_bps"] = params["tempo_bps"]
            rate = BURST_MAX_FRACTION * free / duration
            params["tempo_bps"] = round(rate, 1)
    gen = walgen.WalGenerator(lab, lambda _t: rate, krok_s=min(5.0, duration), name=f"pik-{ev['nr']}")
    cleanup = ctx.on_cleanup(step, lambda: gen.stop(terminate=True))
    gen.start()
    ctx.log.event("wstrzykniecie", step, cele=[f"{lab.name('db-primary')}/postgres"], parametry=params,
                  opis="krótki pik zapisu (WAL) — zdarzenie niegroźne")
    ctx.say(f"zdarzenie {ev['nr']}: pik zapisu {rate / 1024:.0f} KiB/s przez {duration:.0f} s")
    end = time.time() + duration
    stopped_early = None
    while time.time() < end and gen.is_alive():
        last = (sampler.last or {}).get("wal")
        if size and last and last["wolne"] < BURST_STOP_FREE * size:
            stopped_early = f"wolne miejsce WAL {last['wolne']} B < {BURST_STOP_FREE:.0%} wolumenu"
            break
        time.sleep(1.0)
    gen.stop(terminate=stopped_early is not None)
    cleanup.disarm()
    summary = gen.summary()
    if stopped_early:
        summary["przerwano_wczesniej"] = stopped_early
    ctx.log.event("wycofanie", step, cele=[f"{lab.name('db-primary')}/postgres"], parametry=summary,
                  wynik="blad" if summary["blad"] else "ok", opis="koniec piku zapisu")


def _link(ctx: RunContext, lab: Lab, ev: dict) -> None:
    step = f"s7_{ev['nr']}_drgania_lacza"
    p = ev["parametry"]
    proxies = ["edge-pg", "dr-s3"] if p["proxy"] == "oba" else [p["proxy"]]
    cele = [f"vpn-link/{pr}" for pr in proxies]
    toxics, cleanups = [], []
    for proxy in proxies:
        for stream in ("upstream", "downstream"):
            name = f"{CHAOS_TOXIC_PREFIX}s7-{ev['nr']}-{stream}"
            cleanups.append(ctx.on_cleanup(f"{step}_{proxy}_{stream}",
                                           lambda pr=proxy, n=name: lab.remove_toxic(pr, n)))
            lab.add_toxic(proxy, {"name": name, "type": "latency", "stream": stream, "toxicity": 1.0,
                                  "attributes": {"latency": p["opoznienie_ms"], "jitter": p["rozrzut_ms"]}})
            toxics.append((proxy, name))
    ctx.log.event("wstrzykniecie", step, cele=cele,
                  parametry={"zdarzenie_planu": ev["nr"], "toksyna": "latency", "kierunki": ["upstream", "downstream"],
                             "opoznienie_ms": p["opoznienie_ms"], "rozrzut_ms": p["rozrzut_ms"], "czas_s": ev["czas_s"],
                             "toksyny": [f"{pr}/{n}" for pr, n in toxics]},
                  opis="chwilowe drgania łącza WAN (opóźnienie z rozrzutem w obu kierunkach)")
    ctx.say(f"zdarzenie {ev['nr']}: drgania łącza {p['proxy']} {p['opoznienie_ms']}±{p['rozrzut_ms']} ms "
            f"przez {ev['czas_s']:.0f} s")
    time.sleep(ev["czas_s"])
    removed = [f"{pr}/{n}" for pr, n in toxics if lab.remove_toxic(pr, n)]
    for c in cleanups:
        c.disarm()
    ctx.log.event("wycofanie", step, cele=cele, parametry={"usuniete_toksyny": removed},
                  opis="toksyny usunięte — łącze wraca do normy")


def _backup(ctx: RunContext, lab: Lab, ev: dict) -> None:
    step = f"s7_{ev['nr']}_kopia_pelna"
    service = backup_service(lab)
    info = pgbackrest_info(lab, service)
    if not info["gotowy"]:
        ctx.log.event("pominiete", step, cele=[lab.name(service)], wynik="pominiete",
                      parametry={"zdarzenie_planu": ev["nr"], "pgbackrest": info},
                      opis="pgBackRest nieskonfigurowany (US-22) — kopia pełna pominięta")
        ctx.say(f"zdarzenie {ev['nr']}: kopia pełna pominięta (pgBackRest nieskonfigurowany)")
        return
    ctx.log.event("wstrzykniecie", step, cele=[lab.name(service)],
                  parametry={"zdarzenie_planu": ev["nr"], "typ": "full", "stanza": STANZA,
                             "kopie_przed": info["kopie"]},
                  opis="kopia pełna pgBackRest (I/O, WAL, ruch przez dr-s3)")
    ctx.say(f"zdarzenie {ev['nr']}: kopia pełna pgBackRest w {service}")
    t0 = time.time()
    res = lab.exec(service, "pgbackrest", f"--stanza={STANZA}", "--type=full", "backup", user="postgres",
                   timeout=max(ev["czas_s"] * 5, 900.0), check=False)
    ctx.log.event("wycofanie", step, cele=[lab.name(service)], wynik="ok" if res.returncode == 0 else "blad",
                  parametry={"kod_wyjscia": res.returncode, "czas_s": round(time.time() - t0, 3),
                             "kopie_po": pgbackrest_info(lab, service)["kopie"]},
                  opis="kopia pełna zakończona" if res.returncode == 0 else "kopia pełna nieudana")


def _settle(lab: Lab, limit_s: float) -> dict:
    """Czeka na powrót do normy: replikacja streaming, łącze bez toksyn."""
    deadline = time.time() + limit_s
    status: dict = {}
    while True:
        try:
            st = replication_status(lab)
            status = {"replikacja": (st.get("replikacja") or {}).get("stan"),
                      "slot_aktywny": (st.get("slot") or {}).get("aktywny")}
        except Exception as e:  # noqa: BLE001
            status = {"blad_bazy": str(e).splitlines()[0][:200]}
        if status.get("replikacja") == "streaming" or time.time() > deadline:
            return status
        time.sleep(2.0)


def execute(ctx: RunContext, lab: Lab, plan: dict, args: argparse.Namespace) -> dict:
    lab.require("db-primary")
    lab.require("db-replica")
    link = require_link_normal(lab)
    wal = wal_location(lab)
    walgen.install(lab)
    ctx.log.event("znacznik", "stan_przed", cele=[lab.name("db-primary"), "vpn-link"],
                  parametry={"lacze": link, "wal": wal, "replikacja": replication_status(lab)},
                  opis="stan normalny przed zdarzeniami S7")
    sampler = Sampler(lab, ctx.dir / "obserwacje.jsonl", wal_dir=wal["katalog_wal"], co_s=args.probkowanie_s,
                      t0=ctx.t_start)
    sampler.sample_once()
    sampler.start()
    ctx.on_cleanup("probkowanie", sampler.stop)
    handlers = {"pik_zapisu": lambda ev: _burst(ctx, lab, ev, wal, sampler),
                "drgania_lacza": lambda ev: _link(ctx, lab, ev),
                "kopia_pelna": lambda ev: _backup(ctx, lab, ev)}
    for ev in plan["zdarzenia"]:
        ctx.sleep_until(ev["start_s"])
        handlers[ev["rodzaj"]](ev)
    ctx.sleep_until(plan["czas_s"])
    final = _settle(lab, SETTLE_S)
    restored = restore_link(lab)   # nic nie powinno zostać — to tylko gwarancja stanu normalnego
    link_after = require_link_normal(lab)
    primary_up = lab.running("db-primary")
    sampler.stop()
    ok = primary_up and final.get("replikacja") == "streaming"
    ctx.log.event("znacznik", "stan_po", cele=[lab.name("db-primary"), "vpn-link"],
                  parametry={"baza_glowna_dziala": primary_up, **final, "lacze": link_after,
                             "sprzatanie": restored}, wynik="ok" if ok else "blad",
                  opis="stan po zdarzeniach S7: bez awarii" if ok else "środowisko nie wróciło do normy")
    return {"wynik": "ok" if ok else "awaria", "kod": 0 if ok else 1,
            "opis": "zdarzenia niegroźne zakończone bez awarii" if ok else "po S7 środowisko nie wróciło do normy",
            "parametry": {"zdarzenia": len(plan["zdarzenia"]), "stan_koncowy": "normalny" if ok else "nienormalny",
                          **final}}
