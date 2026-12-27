# SEC-02: atak na prawdziwą kopię i odtworzenie bazy (27.12.2026)

> **Środowisko:** izolowane laboratorium (Docker w kontenerze, arm64), świeży stos z `make up`, 5000 zamówień ·
> **Commit:** `731429f` · **Polecenie:** `python3 tests/security/kopia_po_ataku.py --srodowisko-do-wyrzucenia --alert`

Object Lock nie pozwala usunąć starych wersji plików kopii. Klucz zapisu z przejętego serwera może je jednak ukryć.
Sprawdziliśmy, czy po takim ataku da się odtworzyć bazę.

| Krok | Wynik |
|---|---|
| przed atakiem | pgBackRest widzi 1 kopię pełną, w magazynie są 24 wersje plików |
| atak kluczem `pgbr-writer-edge`: nadpisany `backup.info`, usunięty cały katalog kopii | pgBackRest nie widzi żadnej kopii; w magazynie jest 26 wersji, czyli nic nie zniknęło |
| zwykłe odtworzenie | nieudane: `no backup set found to restore` |
| odtworzenie z `--repo-target-time` kluczem `pgbr-reader` | udane w 1,2 s; złota suma i `pg_amcheck` zgodne, 5000 z 5000 zamówień |
| wykrycie | AL-07 zapalił się 7 min 10 s po ataku |

Pierwsza kopia pełna powstała przed załadowaniem zamówień, więc odtworzenie potrzebowało też dziennika WAL. On również był ukryty.

**Czego test nie obejmuje:** naprawy repozytorium po ataku (US-55, poza zakresem), dużej bazy (ta ma ok. 30 MB) i ukrycia samych
kopii. AL-07 zadziałał, bo zniknęło też archiwum WAL; gdyby zostało, o braku kopii mówiłby tylko ich wiek na D1.

Pliki: `report.json` — wynik i liczby, `timeline.jsonl` — kroki z czasem, `info-*.txt` — lista kopii przed atakiem, po nim
i w stanie sprzed ataku, `restore-*.log` — oba odtworzenia.
