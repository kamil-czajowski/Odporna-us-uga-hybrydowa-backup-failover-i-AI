"""US-13 — testy generatora danych syntetycznych (scripts/seed.py), bez bazy i bez Dockera.

Uruchomienie z katalogu głównego repozytorium:

    python -m pytest tests/seed -v
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
