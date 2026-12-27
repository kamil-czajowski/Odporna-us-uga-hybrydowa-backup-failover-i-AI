# M7 — próba pokazu na obronę (27.12.2026)

> **Środowisko:** izolowane laboratorium (Docker w kontenerze, arm64), stos z `make demo`: 18 kontenerów, 5000 zamówień ·
> **Commit:** `5142641` · Obok działały dwa laboratoria z przebiegami AI, więc czasy są raczej zawyżone niż zaniżone.

Sprawdziliśmy, czy pokaz z [docs/M7-obrona.md](../../../docs/M7-obrona.md) mieści się w planie minut i czy alerty pojawiają się
na czas. Skrypt uruchamiał te same polecenia co na obronie i nagrywał D1. Scenariusz S1 szedł o porach z planu, a pokazy 2 i 3
zaraz po nim, bez przerw na mówienie. Próba nie obejmuje slajdów ani pytań.

## Wynik

| Pokaz | Co wyszło |
|---|---|
| 1. Model ostrzega | AL-11 odpalił 95 s po odcięciu łącza, AL-04 23 s po nim. Po Ctrl+C AL-04 zgasł w 13 s, a AL-11 w 33 s. Usługa działała cały czas, awarii nie było |
| 2. Ośrodek znika | AL-01 po 22 s, AL-02 po 37 s. Od awarii do działającej usługi 45,6 s, w tym skrypt 4,5 s ([raport](../../RB-01/2026-12-27T16-25-45Z/report.json)). Stary Edge zostaje w stanie MAINT |
| 3. Skradziony klucz | `make test-sec` w 9,7 s: 40 zaliczonych, 0 niezaliczonych, 1 pominięty; usunięcie kopii kluczem zapisu kończy się odmową ([wynik](../../SEC/2026-12-27T16-26-15Z/check-sec.txt)) |

Trzy pokazy zajęły maszynie niecałe 5 minut z 10, które daje plan obrony, więc zostaje czas na mówienie.

Dwie rzeczy poprawiliśmy po próbie w scenariuszu i na slajdach:

- wolne miejsce na WAL zaczęło spadać dopiero w 7. minucie (ze 112 na 96 MiB), czyli prawie 3 minuty po ostrzeżeniu modelu.
  W pokazie 1 pokazujemy więc zaległość replikacji i ryzyko, a nie zapełniający się dysk;
- po uruchomieniu starego Edge ryzyko AI wróciło do 92%, a AL-11 i AL-04 znów czekały na potwierdzenie. Stara baza nie ma już
  repliki, więc WAL odkłada się na jej dysku. Ruch obsługuje wtedy DR.

Kod wyjścia −2 w tabeli oznacza przerwanie przez Ctrl+C, zgodnie ze scenariuszem.

Zrzuty D1: [AL-11](d1-al-11.jpg), [AL-02](d1-al-02.jpg), [po przełączeniu](d1-po-przelaczeniu.jpg), [po powrocie starego Edge](d1-powrot-edge.jpg). Pełne wyjście obu terminali: `terminal-1.txt`, `terminal-2.txt`; alerty: `zdarzenia.txt`; ryzyko AI:
`ryzyko.txt`; logi scenariuszy: `wstrzykniecia-S1.jsonl`, `wstrzykniecia-S5.jsonl`.

## Przebieg

| Początek (UTC) | Terminal | Polecenie | Kod wyjścia | Czas |
|---|---|---|---|---|
| 16:16:59 | 1 | `make chaos S=S1 ARGS="--seed 2000 --przed-s 150 --degradacja-s 900 960"` | −2 | 450,1 s |
| 16:24:45 | 2 | `make status` | 0 | 0,7 s |
| 16:25:04 | 2 | `make chaos S=S5 ARGS="--po-awarii-s 5"` | 0 | 5,5 s |
| 16:25:45 | 2 | `make failover REASON="AL-02 EdgeSiteDown"` | 0 | 4,7 s |
| 16:26:02 | 2 | `docker compose start db-primary app-primary && scripts/gateway.sh state` | 0 | 0,4 s |
| 16:26:15 | 2 | `make test-sec` | 0 | 9,7 s |

Oś czasu od startu S1:

| Czas | Zdarzenie |
|---|---|
| 0:00 | start: `make chaos S=S1` |
| 2:30 | scenariusz odcina łącze między ośrodkami |
| 3:02 | AL-11 (ryzyko AI): warunek spełniony, czeka na potwierdzenie |
| 3:29 | AL-04 (opóźnienie replikacji): warunek spełniony, czeka na potwierdzenie |
| 4:05 | AL-11 (ryzyko AI): **aktywny** |
| 4:28 | AL-04 (opóźnienie replikacji): **aktywny** |
| 7:14 | AL-07 (archiwum WAL): warunek spełniony, czeka na potwierdzenie |
| 7:30 | Ctrl+C w terminalu 1 |
| 7:30 | łącze przywrócone |
| 7:30 | koniec: `make chaos S=S1` |
| 7:43 | AL-04 (opóźnienie replikacji): zgasł |
| 7:46 | start: `make status` |
| 7:46 | koniec: `make status` |
| 8:03 | AL-11 (ryzyko AI): zgasł |
| 8:05 | start: `make chaos S=S5` |
| 8:05 | **ośrodek Edge zatrzymany** (nagła awaria) |
| 8:10 | koniec: `make chaos S=S5` |
| 8:11 | AL-01 (usługa przez bramę): warunek spełniony, czeka na potwierdzenie |
| 8:11 | AL-02 (ośrodek Edge): warunek spełniony, czeka na potwierdzenie |
| 8:26 | AL-01 (usługa przez bramę): **aktywny** |
| 8:41 | AL-02 (ośrodek Edge): **aktywny** |
| 8:45 | start: `make failover REASON="AL-02 EdgeSiteDown"` |
| 8:50 | koniec: `make failover REASON="AL-02 EdgeSiteDown"` |
| 8:57 | AL-01 (usługa przez bramę): zgasł |
| 9:03 | start: `docker compose start db-primary app-primary && scripts/gateway.sh state` |
| 9:03 | koniec: `docker compose start db-primary app-primary && scripts/gateway.sh state` |
| 9:11 | AL-02 (ośrodek Edge): zgasł |
| 9:13 | AL-04 (opóźnienie replikacji): warunek spełniony, czeka na potwierdzenie |
| 9:16 | start: `make test-sec` |
| 9:25 | koniec: `make test-sec` |
| 9:33 | AL-11 (ryzyko AI): warunek spełniony, czeka na potwierdzenie |
