"""Polecenia części AI (make ai-collect, ai-export, ai-train, ai-eval, ai-plot).

  python -m feniks_ai export --prometheus URL KATALOG…   # dane.json dla każdego zakończonego przebiegu
  python -m feniks_ai train  KATALOG… [--model ai/model] [--evidence evidence/US-41/<czas>]
  python -m feniks_ai final  KATALOG… --evidence KATALOG    # końcowa ocena gotowego modelu (US-52)
  python -m feniks_ai plot   --evidence KATALOG            # wykres ryzyka dla testowych przebiegów S1
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from .dataset import export_run, find_runs
from .prom import Prometheus


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="feniks_ai")
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export", help="eksport przebiegów z Prometheusa (US-39)")
    ex.add_argument("--prometheus", default="http://prometheus:9090")
    ex.add_argument("--nadpisz", action="store_true", help="eksportuj ponownie także przebiegi z dane.json")
    ex.add_argument("katalogi", nargs="+", type=Path)
    tr = sub.add_parser("train", help="trening i ewaluacja B0 oraz M1 (US-40, US-41)")
    tr.add_argument("katalogi", nargs="+", type=Path)
    tr.add_argument("--model", type=Path, default=Path("ai/model"))
    tr.add_argument("--evidence", type=Path, default=None)
    fi = sub.add_parser("final", help="ocena gotowego modelu na nowych przebiegach, bez treningu (US-52)")
    fi.add_argument("katalogi", nargs="+", type=Path)
    fi.add_argument("--model", type=Path, default=Path("ai/model"))
    fi.add_argument("--evidence", type=Path, required=True)
    fi.add_argument("--odtworzenie", action="store_true",
                    help="w czasie przebiegów działała inna wersja modelu — bez alertów na żywo")
    pl = sub.add_parser("plot", help="wykresy ryzyka z katalogu dowodów")
    pl.add_argument("--evidence", type=Path, required=True)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    log = logging.getLogger("feniks_ai")

    if args.cmd == "export":
        prom = Prometheus(args.prometheus)
        n = 0
        for root in args.katalogi:
            for d in find_runs(root):
                if (d / "dane.json").exists() and not args.nadpisz:
                    continue
                try:
                    export_run(d, prom)
                    n += 1
                    log.info("eksport: %s", d)
                except RuntimeError as e:
                    log.warning("pominięto %s: %s", d, e)
        log.info("wyeksportowano %d przebiegów", n)
        return 0
    if args.cmd == "train":
        from .train import run_training
        ev = args.evidence or Path("evidence/US-41") / datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")
        res = run_training(args.katalogi, args.model, ev)
        log.info("model: %s (sha256 %s), dowody: %s", args.model, res["card"]["integralnosc"]["sha256"], ev)
        return 0
    if args.cmd == "final":
        from .final_eval import run_final_evaluation
        w = run_final_evaluation(args.katalogi, args.model, args.evidence, odtworzenie=args.odtworzenie)
        log.info("oceniono %d przebiegów (pominięte: %s), dowody: %s", len(w["przebiegi"]),
                 ", ".join(w["pominiete"]) or "brak", args.evidence)
        return 0
    if args.cmd == "plot":
        from .report import plot_runs
        for png in plot_runs(args.evidence):
            log.info("wykres: %s", png)
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
