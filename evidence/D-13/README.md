# D-13 — `make restore` po S6 w środowisku `make demo`

Próba audytu M6, 27.12.2026, izolowane laboratorium (Docker w kontenerze, arm64). WAL bazy Edge leży na wolumenie
tmpfs 192 MiB z nakładki S1.

| Przebieg | Wersja skryptu | Wynik |
|---|---|---|
| `2026-12-27T13-10-15Z` | przed poprawką | odtworzenie i walidacja poprawne, podmiana przerwana: `No space left on device`. Odtworzona instancja miała w `pg_wal` 273 MB segmentów, z czego do startu potrzebny był jeden |
| `2026-12-27T13-15-10Z` | po poprawce, na stanie zostawionym przez poprzedni przebieg | usługa działa po 7,4 s, złota suma zgodna, brak zmian po incydencie, replika odbudowana, nowa pełna kopia. `pg_wal` nadal na tmpfs (zajęte 49 MB z 192 MB), więc S1 działa dalej |

Zwykły stos (`make up`, `make demo-m5`) nie był dotknięty: WAL leży tam na zwykłym dysku, a DR-02 przeszedł 6/6.
Test regresji: `tests/infra/test_usterki.py` (`test_d13_*`). Log bazy sprzed podmiany (500 KB) pominięto.
