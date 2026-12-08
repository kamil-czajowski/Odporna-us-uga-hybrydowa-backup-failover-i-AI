"""Wiersz poleceń scenariuszy awarii: `python3 chaos/chaos.py <S1|S5|S6|S7> [opcje]`.

Kody wyjścia: 0 — scenariusz przebiegł zgodnie z planem (S1, S5: awaria osiągnięta; S6: dane
uszkodzone; S7 i wariant DR-04: bez awarii), 1 — błąd albo wynik inny niż oczekiwany,
2 — odmowa (środowisko nie spełnia warunków, nic nie zmieniono) lub błędne opcje,
130 — przerwane przez operatora (wstrzyknięcia wycofane).
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import secrets
import signal
import sys
from pathlib import Path

from . import __version__, s1, s5, s6, s7
from .common import restore_link
from .injlog import MAX_SEED, validate_file
from .lab import Lab, Refused
from .runner import RunContext

SCENARIOS = {"S1": s1, "S5": s5, "S6": s6, "S7": s7}
TITLES = {
    "S1": "przerwa tunelu WAN → zapełnienie wolumenu WAL → awaria bazy Edge (wariant DR-04: --przerwa-s)",
    "S5": "nagła awaria ośrodka Edge: docker kill app-primary i db-primary",
    "S6": "uszkodzenie logiczne: nadpisanie i usunięcie części zamówień kontem administracyjnym",
    "S7": "zdarzenia niegroźne: piki zapisu, kopia pełna, chwilowe drgania łącza",
}
DEFAULT_RUNS = Path(__file__).resolve().parents[1] / "runs"


def _seed(text: str) -> int:
    value = int(text)
    if not 0 <= value <= MAX_SEED:
        raise argparse.ArgumentTypeError("ziarno musi być liczbą całkowitą z zakresu 0…2^63−1")
    return value


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="chaos.py", description="Scenariusze awarii FENIKS (US-38) z logiem wstrzyknięć "
                                "(JSON Lines). Opis: chaos/README.md.")
    p.add_argument("--version", action="version", version=f"feniks-chaos {__version__}")
    sub = p.add_subparsers(dest="polecenie", required=True, metavar="{S1,S5,S6,S7,przywroc-lacze,waliduj}")
    for sid, module in SCENARIOS.items():
        sp = sub.add_parser(sid, aliases=[sid.lower()], help=TITLES[sid], description=TITLES[sid])
        sp.add_argument("--seed", type=_seed, default=None,
                        help="ziarno planu (domyślnie losowe; zapisane w logu — ten sam plan: to samo ziarno)")
        sp.add_argument("--katalog", type=Path, default=None,
                        help=f"katalog przebiegów (domyślnie $FENIKS_CHAOS_RUNS albo {DEFAULT_RUNS})")
        sp.add_argument("--tylko-plan", action="store_true",
                        help="wypisz plan (JSON) i zakończ — bez dotykania środowiska")
        sp.add_argument("--cicho", action="store_true", help="bez komunikatów na konsoli (log wstrzyknięć bez zmian)")
        module.add_arguments(sp)
    sp = sub.add_parser("przywroc-lacze", help="włącz oba proxy vpn-link i usuń toksyny scenariuszy (chaos-*)")
    sp.add_argument("--wszystkie-toksyny", action="store_true", help="usuń wszystkie toksyny, nie tylko chaos-*")
    sp = sub.add_parser("waliduj", help="sprawdź zgodność logu wstrzyknięć ze schematem feniks-chaos/1")
    sp.add_argument("pliki", nargs="+", type=Path)
    return p


def _validate(paths: list[Path]) -> int:
    bad = 0
    for path in paths:
        events, errors = validate_file(path)
        if errors:
            bad += 1
            print(f"BŁĄD  {path}: " + "; ".join(errors[:10]))
        else:
            print(f"OK    {path}: {len(events)} zdarzeń, wynik: {events[-1]['wynik']}")
    return 1 if bad else 0


def _on_sigterm(signum, frame):  # noqa: ARG001 — sygnatura obsługi sygnału
    raise KeyboardInterrupt


def _operator() -> str:
    """Operator do logu: $FENIKS_OPERATOR, inaczej użytkownik systemu. getpass.getuser() zgłasza wyjątek,
    gdy UID nie ma wpisu w /etc/passwd i nie ustawiono LOGNAME ani USER (np. kontener uruchomiony z -u);
    wtedy „nieznany” — brak nazwy nie może przerwać przebiegu przed wpisem `start`."""
    try:
        return os.environ.get("FENIKS_OPERATOR") or getpass.getuser()
    except (KeyError, OSError):  # Python 3.12: KeyError, od 3.13: OSError
        return "nieznany"


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.polecenie == "waliduj":
        return _validate(args.pliki)
    if args.polecenie == "przywroc-lacze":
        try:
            lab = Lab()
            lab.check_vpn_link()
            done = restore_link(lab, all_toxics=args.wszystkie_toksyny)
        except Refused as e:
            print(f"ODMOWA: {e}", file=sys.stderr)
            return 2
        print(json.dumps(done, ensure_ascii=False))
        return 0

    sid = args.polecenie.upper()
    module = SCENARIOS[sid]
    seed = args.seed if args.seed is not None else secrets.randbelow(2**31)
    try:
        plan = module.make_plan(seed, args)
    except ValueError as e:
        print(f"BŁĄD opcji: {e}", file=sys.stderr)
        return 2
    if args.tylko_plan:
        print(json.dumps({"scenariusz": sid, "ziarno": seed, "plan": plan}, ensure_ascii=False, indent=2))
        return 0

    runs_dir = args.katalog or Path(os.environ.get("FENIKS_CHAOS_RUNS") or DEFAULT_RUNS)
    ctx = RunContext(sid, seed, runs_dir, quiet=args.cicho)
    options = {k: v for k, v in vars(args).items() if k not in ("polecenie", "katalog", "cicho", "tylko_plan")}
    ctx.log.event("start", "start", parametry={
        "plan": plan, "opcje": options, "operator": _operator(),
        "wersja": __version__, "python": platform.python_version(), "katalog": ctx.dir.name},
        opis=TITLES[sid])
    ctx.say(f"przebieg {ctx.run_id}, ziarno {seed} — log: {ctx.log.path}")
    previous = signal.signal(signal.SIGTERM, _on_sigterm)   # SIGTERM jak Ctrl+C: sprzątanie i wpis w logu
    try:
        code = _run(ctx, module, plan, args)
    finally:
        signal.signal(signal.SIGTERM, previous)
    last = ctx.log.events[-1]
    ctx.say(f"koniec: {last['wynik']} — {last['opis']} (katalog: {ctx.dir})")
    for line in last["parametry"].get("przywracanie") or []:
        ctx.say(f"  przywracanie: {line}")
    return code


def _run(ctx: RunContext, module, plan: dict, args: argparse.Namespace) -> int:
    """Wykonuje scenariusz; każde zakończenie (wynik, odmowa, przerwanie, błąd) sprząta i kończy
    log zdarzeniem `koniec`. Zwraca kod wyjścia."""
    try:
        lab = Lab()
        result = module.execute(ctx, lab, plan, args)
        errors = ctx.run_cleanups()
        ctx.log.event("koniec", "koniec", wynik=result["wynik"],
                      parametry={**result.get("parametry", {}), "bledy_sprzatania": errors}, opis=result["opis"])
        return result["kod"] if not errors else 1
    except Refused as e:
        errors = ctx.run_cleanups()
        ctx.log.event("koniec", "koniec", wynik="odmowa", parametry={"przyczyna": str(e), "bledy_sprzatania": errors},
                      opis="środowisko nie spełnia warunków scenariusza — nic nie zmieniono")
        ctx.say(f"ODMOWA: {e}")
        return 2
    except KeyboardInterrupt:
        ctx.say("przerwano — wycofuję wstrzyknięcia")
        errors = ctx.run_cleanups()
        ctx.log.event("koniec", "koniec", wynik="przerwane", parametry={"bledy_sprzatania": errors},
                      opis="przerwane przez operatora — wstrzyknięcia wycofane")
        return 130
    except Exception as e:  # noqa: BLE001 — każdy błąd kończy przebieg wpisem w logu i sprzątaniem
        ctx.log.event("blad", "wyjatek", wynik="blad", parametry={"typ": type(e).__name__, "komunikat": str(e)[:2000]},
                      opis="nieoczekiwany błąd scenariusza")
        ctx.say(f"BŁĄD: {type(e).__name__}: {e}")
        errors = ctx.run_cleanups()
        ctx.log.event("koniec", "koniec", wynik="blad", parametry={"bledy_sprzatania": errors},
                      opis="błąd — wycofano wstrzyknięcia, które dało się wycofać")
        return 1
