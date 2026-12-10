"""US-48 — w CI pominięty test jest błędem.

Testy pomijają się same, gdy brakuje narzędzi: testy Compose (`tests/infra`) bez Docker CLI
z Compose v2, testy aplikacji (`app/tests`) bez binariów PostgreSQL. Lokalnie to wygodne, ale w CI
dałoby zielony wynik bez sprawdzenia czegokolwiek. Skrypt czyta raporty JUnit z pytest
(`--junitxml`) i kończy się kodem 1, gdy którykolwiek test został pominięty albo raport nie zawiera
żadnego testu. Oczekiwana porażka (`xfail`) nie jest pominięciem — test się wykonał.

Użycie: python ci/sprawdz_pominiete.py RAPORT.xml [RAPORT.xml ...]
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET


def sprawdz(sciezka: str) -> bool:
    przypadki = list(ET.parse(sciezka).getroot().iter("testcase"))
    pominiete = [
        (przypadek, skip)
        for przypadek in przypadki
        if (skip := przypadek.find("skipped")) is not None and skip.get("type") != "pytest.xfail"
    ]
    print(f"{sciezka}: testów {len(przypadki)}, pominiętych {len(pominiete)}")
    for przypadek, skip in pominiete:
        print(f"  pominięty: {przypadek.get('classname')}::{przypadek.get('name')} — {skip.get('message')}")
    if not przypadki:
        print("  raport nie zawiera żadnego testu")
    return bool(przypadki) and not pominiete


def main(sciezki: list[str]) -> int:
    if not sciezki:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    wyniki = [sprawdz(s) for s in sciezki]  # lista, nie all(...): raport ma powstać dla każdego pliku
    if all(wyniki):
        return 0
    print("BŁĄD: w CI każdy zebrany test musi się wykonać (brak narzędzia w CI to błąd konfiguracji CI).")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
