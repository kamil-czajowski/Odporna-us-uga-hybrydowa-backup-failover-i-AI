#!/usr/bin/env python3
"""Punkt wejścia scenariuszy awarii FENIKS (US-38); docelowo wywołuje go `make chaos S=S1` (US-19).

    python3 chaos/chaos.py S1 [--seed N] [opcje]       # scenariusze S1, S5, S6, S7
    python3 chaos/chaos.py S7 --seed 7 --tylko-plan   # sam plan, bez dotykania środowiska
    python3 chaos/chaos.py przywroc-lacze             # łącze vpn-link do stanu normalnego
    python3 chaos/chaos.py waliduj chaos/runs/*/wstrzykniecia.jsonl

Opis scenariuszy, parametrów, schematu logu i poleceń przywracania: chaos/README.md.
"""
import sys
from pathlib import Path

if sys.version_info < (3, 12):  # noqa: UP036 — czytelny komunikat zamiast błędu składni na starszym Pythonie
    sys.exit("chaos.py wymaga Pythona 3.12+ (docs/12, rozdział 2)")

sys.path.insert(0, str(Path(__file__).resolve().parent))

from feniks_chaos.cli import main  # noqa: E402 — po ustawieniu ścieżki pakietu

if __name__ == "__main__":
    sys.exit(main())
