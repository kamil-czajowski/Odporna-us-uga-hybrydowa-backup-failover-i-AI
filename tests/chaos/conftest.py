"""US-38 — testy jednostkowe scenariuszy awarii (chaos/feniks_chaos), bez Dockera.

Uruchomienie z katalogu głównego repozytorium:

    python -m pytest tests/chaos -v
"""
from __future__ import annotations

import sys
from pathlib import Path

CHAOS = Path(__file__).resolve().parents[2] / "chaos"
if str(CHAOS) not in sys.path:
    sys.path.insert(0, str(CHAOS))
