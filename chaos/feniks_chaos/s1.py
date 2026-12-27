"""S1 — przerwa tunelu WAN → narastanie WAL w Edge → zapełnienie wolumenu WAL → awaria bazy.

Przebieg (dok. 08, §3.2–3.3):
1. ruch zapisu o natężeniu z planu (odcinki z losowym mnożnikiem) — faza przed awarią `przed_s`;
2. wstrzyknięcie: oba proxy łącza vpn-link (`dr-s3`, `edge-pg`) wyłączone przez API Toxiproxy;
   replika i repozytorium S3 tracą łączność, slot `dr_slot` i nieudana archiwizacja
   zatrzymują WAL w Edge;
3. degradacja: WAL rośnie, wolne miejsce na wolumenie WAL maleje — tempo bazowe = pojemność na
   nowy WAL / pozostały czas wylosowanej degradacji (5–20 min), przeliczane przy każdym kroku
   generatora, z mnożnikiem odcinka ruchu z planu;
4. awaria: zapis nowego segmentu WAL kończy się ENOSPC → PANIC bazy; czas do awarii liczymy od
   odcięcia łącza do linii PANIC w logu bazy (zegar serwera, UTC);
5. obserwacja po awarii (3 min), potem koniec. Łącze zostaje odcięte, a baza w stanie awarii —
   do decyzji operatora (polecenia przywracania w zdarzeniu `koniec` i w chaos/README.md).

Wymaga pg_wal na osobnym wolumenie o ograniczonym rozmiarze — nakładka `chaos/compose.s1.yml`
(tmpfs 192 MiB). Bez niej skrypt odmawia: zapełnianie dysku maszyny wirtualnej Dockera
dotknęłoby wszystkich kontenerów na hoście.

Wariant DR-04 (`--przerwa-s N`): to samo odcięcie łącza, ale na N sekund, ze stałym tempem
ruchu; po przywróceniu łącza skrypt mierzy, kiedy replika znów odbiera WAL i kiedy nadrobi
zaległość. Nie wymaga nakładki — odmawia, gdy przewidywany WAL przekroczyłby połowę wolnego miejsca.
"""
from __future__ import annotations

import argparse
import time
from collections.abc import Callable

from . import walgen
from .common import backup_status, replication_status, require_link_normal, require_replication, restore_link
from .injlog import parse_iso, utc_iso
from .lab import LINK_PROXIES, Lab, Refused
from .observe import LogFollower, Sampler, wal_location
from .parse import lsn_to_int, pg_setting_seconds
from .plan import MIB, multiplier_at, plan_s1, s1_base_rate
from .runner import RunContext

SEGMENT_BYTES = 16 * MIB
MIN_REMAINING_S = 15.0                 # dolna granica pozostałego czasu w sterowaniu tempem
FREE_MARKERS = (0.50, 0.25, 0.10)      # znaczniki wolnego miejsca (10% = próg reguły B0, dok. 08, §6)
LINK_TARGETS = [f"vpn-link/{p}" for p in LINK_PROXIES]


def add_arguments(p: argparse.ArgumentParser) -> None:
    p.add_argument("--degradacja-s", type=float, nargs=2, metavar=("MIN", "MAKS"), default=(300.0, 1200.0),
                   help="zakres czasu od odcięcia łącza do awarii [s] (domyślnie 300 1200 — dok. 08, §3.3)")
    p.add_argument("--przed-s", type=float, default=60.0,
                   help="ruch przed odcięciem łącza [s] (domyślnie 60; w przebiegu AI: faza normalna)")
    p.add_argument("--po-awarii-s", type=float, default=180.0,
                   help="obserwacja po awarii albo po przywróceniu łącza [s] (domyślnie 180)")
    p.add_argument("--przerwa-s", type=float, default=None,
                   help="wariant DR-04: łącze wraca po tylu sekundach, bez doprowadzania do awarii")
    p.add_argument("--tempo-kibs", type=float, default=128.0,
                   help="wariant DR-04: tempo bazowe ruchu zapisu [KiB/s] (domyślnie 128)")
    p.add_argument("--probkowanie-s", type=float, default=5.0, help="odstęp próbek obserwacji [s] (domyślnie 5)")
    p.add_argument("--maks-wolumen-wal-mib", type=float, default=1024.0,
                   help="największy dopuszczalny wolumen WAL dla wariantu do awarii [MiB] (domyślnie 1024)")


def make_plan(seed: int, args: argparse.Namespace) -> dict:
    return plan_s1(seed, degradacja_s=args.degradacja_s, przed_s=args.przed_s, po_awarii_s=args.po_awarii_s,
                   przerwa_s=args.przerwa_s)


class RateController:
    """Tempo ruchu zapisu [B/s] w chwili t: tempo bazowe × mnożnik odcinka z planu.

    W wariancie do awarii, po odcięciu łącza, tempo bazowe jest przeliczane przy każdym kroku
    generatora (co kilka sekund) z bieżącej pojemności na nowy WAL i pozostałego czasu degradacji
    (`s1_base_rate`): mnożnik zmienia kształt ruchu, ale nie przesuwa awarii — nadwyżka zapisu
    z jednego odcinka obniża tempo w kolejnych krokach. Pojemność ma dolną granicę jednego
    segmentu, a pozostały czas — 15 s, więc po zaplanowanym czasie generator dopisuje co najmniej
    segment WAL na 15 s i awaria następuje tuż po planie, a nie nigdy.
    """

    def __init__(self, plan: dict, t0: float, base_bps: float, free_fn: Callable[[], float | None], *,
                 recompute: bool) -> None:
        self.plan = plan
        self.t0 = t0
        self.base = base_bps
        self.free_fn = free_fn
        self.recompute = recompute
        self.t_cut: float | None = None
        self._segment: float | None = None
        self.history: list[dict] = []

    def cut(self, t_cut: float) -> None:
        self.t_cut = t_cut
        self._segment = None           # przelicz tempo bazowe przy najbliższym kroku generatora

    def rate(self, t_abs: float) -> float:
        t = t_abs - self.t0
        starts = [s["od_s"] for s in self.plan["ruch"] if s["od_s"] <= t]
        segment = starts[-1] if starts else 0.0
        if self.recompute and self.t_cut is not None:
            capacity = self.free_fn()
            if capacity is not None:
                remaining = self.plan["degradacja_s"] - (t_abs - self.t_cut)
                self.base = s1_base_rate(max(capacity, SEGMENT_BYTES), remaining, min_remaining_s=MIN_REMAINING_S)
        if segment != self._segment:
            self._segment = segment
            self.history.append({"od_s": round(t, 3), "tempo_bazowe_bps": round(self.base, 1),
                                 "mnoznik": multiplier_at(self.plan["ruch"], t)})
        return self.base * multiplier_at(self.plan["ruch"], t)


def recovery(compose: str) -> list[str]:
    return [
        "łącze: python3 chaos/chaos.py przywroc-lacze — samo przywrócenie łącza nie naprawi bazy po PANIC "
        "(wolumen WAL pełny); replika może wtedy dociągnąć WAL dopiero po starcie bazy",
        f"laboratorium (zalecane): {compose} --profile '*' down -v — usuwa kontenery i wolumeny, także tmpfs "
        "z WAL; potem świeże środowisko i tests/infra/lab/bootstrap.sh",
        "DR: make failover REASON=\"S1\" — RB-01; RPO obejmuje WAL niewysłany od odcięcia łącza",
    ]


def _restore(ctx: RunContext, lab: Lab, step: str, opis: str) -> float:
    done = restore_link(lab)
    t = time.time()
    ctx.log.event("wycofanie", step, cele=LINK_TARGETS, ts=t, parametry=done, opis=opis)
    return t


def _wal_snapshot(sample: dict | None) -> dict:
    if not sample:
        return {}
    db = sample.get("baza") or {}
    return {"czas": sample.get("czas"), "wolumen": sample.get("wal"), "wal_bajty": db.get("wal_bajty"),
            "wal_pliki": db.get("wal_pliki"), "wal_przyszle_bajty": db.get("wal_przyszle_bajty"),
            "wal_do_odzysku_bajty": db.get("wal_do_odzysku_bajty"),
            "slot": db.get("slot"), "archiwizacja": db.get("archiwizacja"),
            "pamiec_kontenera": sample.get("pamiec_kontenera")}


def execute(ctx: RunContext, lab: Lab, plan: dict, args: argparse.Namespace) -> dict:
    lab.require("db-primary")
    lab.require("db-replica")
    link = require_link_normal(lab)
    wal = wal_location(lab)
    to_failure = plan["wariant"] == "do_awarii"
    size, free0 = wal["wal"]["rozmiar"], wal["wal"]["wolne"]
    if to_failure and (not wal["osobny_wolumen"] or size > args.maks_wolumen_wal_mib * MIB):
        raise Refused(f"pg_wal ({wal['katalog_wal']}, {size / MIB:.0f} MiB, montowanie {wal['wal']['montowanie']}) "
                      "nie leży na osobnym wolumenie o ograniczonym rozmiarze — uruchom świeże środowisko z nakładką "
                      "chaos/compose.s1.yml (chaos/README.md, „S1”)")
    repl = require_replication(lab)
    backups = backup_status(lab)
    settings = repl.get("ustawienia") or {}
    notes = []
    if to_failure:
        base = s1_base_rate(free0, plan["degradacja_s"])
        archive_timeout = pg_setting_seconds(settings.get("archive_timeout"))
        if backups["archiwizacja_wlaczona"] and archive_timeout:
            cap = free0 / SEGMENT_BYTES * archive_timeout
            if cap < plan["degradacja_s"]:
                notes.append(f"archive_timeout={archive_timeout:.0f} s zamyka segment WAL (16 MiB) co najmniej tak "
                             f"często — baza stanie wcześniej niż po planowanych {plan['degradacja_s']:.0f} s; "
                             f"samego wolnego miejsca starcza na ok. {cap:.0f} s")
    else:
        base = args.tempo_kibs * 1024.0
        peak = max(s["mnoznik"] for s in plan["ruch"])
        projected = base * peak * plan["przerwa_s"]
        if projected > 0.5 * free0:
            raise Refused(f"przewidywany WAL w czasie przerwy ({projected / MIB:.0f} MiB) przekracza połowę wolnego "
                          f"miejsca ({free0 / MIB:.0f} MiB) — skróć --przerwa-s albo zmniejsz --tempo-kibs")
    for note in notes:
        ctx.say("UWAGA: " + note)
    ctx.log.event("znacznik", "stan_przed", cele=[lab.name("db-primary"), lab.name("db-replica"), *LINK_TARGETS],
                  parametry={"wal": wal, "replikacja": repl, "kopie": backups, "lacze": link,
                             "tempo_bazowe_bps": round(base, 1), "uwagi": notes},
                  opis="stan przed S1: replikacja przez tunel, wolumen WAL, archiwizacja")

    walgen.install(lab)
    follower = LogFollower(lab, "db-primary", ctx.dir / "db-primary.log", since=utc_iso(ctx.t_start - 1.0))
    follower.start()
    ctx.on_cleanup("log_bazy", follower.stop)
    sampler: Sampler | None = None

    def free_now() -> float | None:
        # pojemność na nowy WAL: wolne miejsce + segmenty przygotowane zawczasu (baza zapisze je
        # przed utworzeniem nowych plików) + segmenty sprzed slotu i punktu kontrolnego (najbliższy
        # punkt kontrolny je zwolni), minus jeden segment — awaria następuje, gdy nie da się
        # utworzyć kolejnego pliku 16 MiB
        last = sampler.last if sampler else None
        free = ((last or {}).get("wal") or {}).get("wolne")
        db = (last or {}).get("baza")
        if free is None or not db:
            return None
        spare = (db.get("wal_przyszle_bajty") or 0) + (db.get("wal_do_odzysku_bajty") or 0)
        return max(free + spare - SEGMENT_BYTES, 0)

    ctl = RateController(plan, ctx.t_start, base, free_now, recompute=to_failure)
    gen = walgen.WalGenerator(lab, ctl.rate, name="ruch-s1")
    sampler = Sampler(lab, ctx.dir / "obserwacje.jsonl", wal_dir=wal["katalog_wal"], co_s=args.probkowanie_s,
                      t0=ctx.t_start, extra=lambda: {"generator": {"tempo_bps": round(gen.current_rate, 1),
                                                                   "wal_bajty": gen.bytes}})
    sampler.sample_once()
    sampler.start()
    ctx.on_cleanup("probkowanie", sampler.stop)
    gen_cleanup = ctx.on_cleanup("generator", lambda: gen.stop(terminate=True))
    gen.start()
    ctx.log.event("znacznik", "start_ruchu", cele=[f"{lab.name('db-primary')}/postgres"],
                  parametry={"tempo_bazowe_bps": round(base, 1), "krok_s": gen.krok_s,
                             "odcinki": len(plan["ruch"])},
                  opis="ruch zapisu (WAL) z natężeniem według planu")
    ctx.say(f"ruch zapisu: tempo bazowe {base / 1024:.0f} KiB/s; odcięcie łącza za {plan['przed_s']:.0f} s")

    if ctx.sleep_until(plan["przed_s"], check=lambda: gen.error is not None):
        raise RuntimeError(f"generator zapisu zatrzymał się przed odcięciem łącza: {gen.error}")

    sample = sampler.sample_once()
    free_cut = (sample.get("wal") or {}).get("wolne", free0)
    for proxy in LINK_PROXIES:
        lab.set_proxy_enabled(proxy, False)
    t_cut = time.time()
    link_cleanup = ctx.on_cleanup("lacze", lambda: _restore(ctx, lab, "przywrocenie_lacza_wan",
                                                           "sprzątanie: łącze vpn-link przywrócone"))
    ctl.cut(t_cut)
    ctx.log.event("wstrzykniecie", "odciecie_lacza_wan", cele=LINK_TARGETS, ts=t_cut,
                  parametry={"proxy_wylaczone": list(LINK_PROXIES), "wolumen_wal_bajty": size,
                             "wolne_bajty": free_cut, "wal_przed": _wal_snapshot(sample),
                             "planowana_degradacja_s": plan["degradacja_s"] if to_failure else None,
                             "planowana_przerwa_s": plan["przerwa_s"]},
                  opis="przerwa tunelu WAN: proxy dr-s3 i edge-pg wyłączone (API Toxiproxy)")
    detail = (f"planowana degradacja {plan['degradacja_s']:.0f} s" if to_failure
              else f"przerwa {plan['przerwa_s']:.0f} s")
    ctx.say(f"łącze WAN odcięte (dr-s3, edge-pg); {detail}")

    if not to_failure:
        return _dr04(ctx, lab, plan, gen, gen_cleanup, link_cleanup, t_cut, sampler)

    # ------------------------------------------------------------------ degradacja aż do awarii
    markers = list(FREE_MARKERS)
    deadline = ctx.t_start + plan["limit_s"]
    panic, stopped = None, None
    last_ok = sample
    while time.time() < deadline:
        if follower.panics:
            panic = follower.panics[0]
            break
        last = sampler.last
        if last and last.get("baza"):
            last_ok = last
        if last and last.get("wal"):
            while markers and last["wal"]["wolne"] < markers[0] * size:
                frac = markers.pop(0)
                ctx.log.event("znacznik", f"wolne_wal_ponizej_{round(frac * 100)}", cele=[lab.name("db-primary")],
                              ts=parse_iso(last["czas"]), parametry=_wal_snapshot(last),
                              opis=f"wolne miejsce na wolumenie WAL < {frac:.0%}")
                ctx.say(f"wolne miejsce WAL < {frac:.0%} ({last['wal']['wolne'] / MIB:.1f} MiB)")
        if not gen.is_alive() or (last and last.get("baza") is None):
            st = lab.state("db-primary") or {}
            if not st.get("Running"):
                follower.ended.wait(5.0)   # linia PANIC mogła jeszcze nie dotrzeć
                if follower.panics:
                    panic = follower.panics[0]
                else:
                    stopped = st
                break
        time.sleep(1.0)

    if panic is None and stopped is None:
        ctx.log.event("blad", "brak_awarii", cele=[lab.name("db-primary")], wynik="brak_awarii",
                      parametry={"limit_s": plan["limit_s"], "ostatnia_probka": _wal_snapshot(sampler.last),
                                 "generator": gen.summary()},
                      opis="limit czasu minął bez awarii — łącze zostanie przywrócone")
        return {"wynik": "brak_awarii", "kod": 1, "opis": "wolumen WAL nie zapełnił się w limicie czasu",
                "parametry": {"generator": gen.summary(), "tempo": ctl.history}}

    gen.stop()
    gen_cleanup.disarm()
    link_cleanup.disarm()          # stan awarii zostaje do decyzji operatora
    if panic is not None:
        t_fail = panic["czas"] or time.time()
        ctx.log.event("awaria", "panic_wal_pelny", cele=[lab.name("db-primary")], ts=t_fail, wynik="awaria",
                      parametry={"czas_do_awarii_s": round(t_fail - t_cut, 3),
                                 "planowana_degradacja_s": plan["degradacja_s"], "linia_panic": panic["linia"],
                                 "linia_enospc": follower.enospc[0]["linia"] if follower.enospc else None,
                                 "wolumen_wal_bajty": size, "ostatnia_probka": _wal_snapshot(last_ok),
                                 "generator": gen.summary()},
                      opis="PANIC bazy Edge: brak miejsca na nowy segment WAL (czas z logu bazy)")
        ctx.say(f"AWARIA: PANIC po {t_fail - t_cut:.1f} s od odcięcia łącza — {panic['linia'][:120]}")
    else:
        t_fail = time.time()
        ctx.log.event("awaria", "baza_zatrzymana_bez_panic", cele=[lab.name("db-primary")], ts=t_fail, wynik="awaria",
                      parametry={"czas_do_awarii_s": round(t_fail - t_cut, 3), "kontener": stopped,
                                 "ostatnia_probka": _wal_snapshot(last_ok), "generator": gen.summary()},
                      opis="kontener db-primary zatrzymany bez PANIC w logu (sprawdź OOM) — inna przyczyna niż ENOSPC")

    ctx.sleep_until(t_fail - ctx.t_start + plan["po_awarii_s"])
    sampler.stop()
    state = lab.state("db-primary") or {}
    mem = [s.get("pamiec_kontenera") or {} for s in sampler.samples]
    summary = {
        "kontener": {k: state.get(k) for k in ("Status", "Running", "ExitCode", "OOMKilled", "FinishedAt")},
        "panic_liczba": len(follower.panics),
        "panic_pierwsza": follower.panics[0]["linia"] if follower.panics else None,
        "oom_kill_cgroup": max((m.get("oom_kill") or 0 for m in mem), default=None),
        "pamiec_szczyt_bajty": max((m.get("szczyt") or 0 for m in mem), default=None),
        "shmem_maks_bajty": max((m.get("shmem") or 0 for m in mem), default=None),
        "linie_logu_bazy": follower.lines,
        "tempo": ctl.history,
    }
    ctx.log.event("znacznik", "stan_po_awarii", cele=[lab.name("db-primary")], parametry=summary,
                  opis="stan bazy Edge po awarii (OOM wykluczony, gdy OOMKilled=false i oom_kill=0)")
    ok = panic is not None and not state.get("OOMKilled") and not summary["oom_kill_cgroup"]
    compose = lab.compose_cmd("db-primary")
    return {"wynik": "awaria" if ok else "blad", "kod": 0 if ok else 1,
            "opis": "S1 zakończony awarią bazy (PANIC, wolumen WAL pełny); stan awarii do decyzji operatora"
            if ok else "awaria inna niż oczekiwana (bez PANIC albo OOM)",
            "parametry": {"czas_do_awarii_s": round(t_fail - t_cut, 3), "planowana_degradacja_s": plan["degradacja_s"],
                          "wolumen_wal_bajty": size, "oom": bool(state.get("OOMKilled") or summary["oom_kill_cgroup"]),
                          "stan_koncowy": "baza Edge po PANIC (wolumen WAL pełny), łącze vpn-link odcięte",
                          "przywracanie": recovery(compose)}}


def _dr04(ctx: RunContext, lab: Lab, plan: dict, gen: walgen.WalGenerator, gen_cleanup, link_cleanup,
          t_cut: float, sampler: Sampler) -> dict:
    """Wariant DR-04: przerwa łącza na `przerwa_s`, potem przywrócenie i pomiar nadrabiania."""
    t_end = t_cut + plan["przerwa_s"]
    while time.time() < t_end:
        if gen.error or not lab.running("db-primary"):
            raise RuntimeError(f"baza lub generator przestały działać w czasie przerwy: {gen.error}")
        time.sleep(min(1.0, max(t_end - time.time(), 0.0)))
    before = replication_status(lab)
    t_restore = _restore(ctx, lab, "przywrocenie_lacza_wan", "koniec przerwy łącza WAN (wariant DR-04)")
    link_cleanup.disarm()
    target = lsn_to_int(replication_status(lab)["lsn"])
    retained = (before.get("slot") or {}).get("zatrzymany_wal_bajty")
    ctx.say(f"łącze przywrócone po {t_restore - t_cut:.1f} s; WAL zatrzymany przez slot: "
            f"{(retained or 0) / MIB:.1f} MiB — czekam, aż replika nadrobi")
    t_streaming = t_caught_up = None
    deadline = t_restore + max(plan["po_awarii_s"], 60.0)
    while time.time() < deadline and t_caught_up is None:
        st = replication_status(lab)
        repl = st.get("replikacja") or {}
        if repl.get("stan") == "streaming" and t_streaming is None:
            t_streaming = time.time()
            ctx.log.event("znacznik", "replika_polaczona", cele=[lab.name("db-replica")], ts=t_streaming,
                          parametry={"po_przywroceniu_s": round(t_streaming - t_restore, 3)},
                          opis="replika znów odbiera WAL (streaming)")
        replayed = lsn_to_int(repl.get("odtworzone_lsn"))
        if replayed is not None and target is not None and replayed >= target:
            t_caught_up = time.time()
            ctx.log.event("znacznik", "replika_nadrobila", cele=[lab.name("db-replica")], ts=t_caught_up,
                          parametry={"po_przywroceniu_s": round(t_caught_up - t_restore, 3),
                                     "zatrzymany_wal_bajty": retained},
                          opis="replika odtworzyła cały WAL sprzed przywrócenia łącza")
        time.sleep(1.0)
    remaining = t_restore + plan["po_awarii_s"] - time.time()
    if remaining > 0:
        time.sleep(remaining)
    gen.stop()
    gen_cleanup.disarm()
    sampler.stop()
    ok = t_caught_up is not None
    return {"wynik": "ok" if ok else "blad", "kod": 0 if ok else 1,
            "opis": "przerwa łącza bez awarii; replika nadrobiła zaległość" if ok
            else "replika nie nadrobiła zaległości w czasie obserwacji",
            "parametry": {"czas_przerwy_s": round(t_restore - t_cut, 3), "zatrzymany_wal_bajty": retained,
                          "polaczenie_po_s": round(t_streaming - t_restore, 3) if t_streaming else None,
                          "nadrobienie_po_s": round(t_caught_up - t_restore, 3) if t_caught_up else None,
                          "generator": gen.summary(), "stan_koncowy": "normalny" if ok else "replika opóźniona"}}
