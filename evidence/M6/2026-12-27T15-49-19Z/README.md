# M6 — próba całego audytu (27.12.2026)

> **Środowisko:** izolowane laboratorium (Docker w kontenerze, arm64), stos z `make demo`: 18 kontenerów, 5000 zamówień ·
> **Commit:** `1006b52` · Obok działały dwa laboratoria z przebiegami AI, więc czasy są raczej zawyżone niż zaniżone.

Sprawdziliśmy, czy scenariusz z [docs/M6-audyt.md](../../../docs/M6-audyt.md) da się przejść od początku do końca na jednym
stosie. Skrypt wklejał po kolei bloki poleceń z rozdziału 3 do dwóch terminali. Próba nie obejmuje mówienia ani pytań.

## Wynik

Każde polecenie zachowało się zgodnie ze scenariuszem. Kod wyjścia 1 w części D jest zamierzony: po uszkodzeniu danych suma
kontrolna ma się nie zgadzać.

| Część | Co wyszło |
|---|---|
| A, B | przegląd konfiguracji w 13,4 s: 42 zgodne, 5 odstępstw, 0 niezgodności ([wynik](../../US-33/2026-12-27T15-49-36Z/przeglad.md)) |
| C | 401 bez klucza, 201 z kluczem, zamówienie widoczne w bazie ośrodka zapasowego |
| D | S6 uszkodził 899 z 5000 zamówień; po `make restore` usługa wróciła w 7,9 s, a suma kontrolna znów się zgadza ([raport](../../RB-02/2026-12-27T15-49-58Z/report.json)) |
| E | AL-11 odpalił 85 s po odcięciu łącza i 4 min 22 s przed awarią bazy; AL-04 odpalił 30 s po AL-11 |
| F | przełączenie w 4,6 s, stary Edge zostaje w stanie MAINT ([raport](../../RB-01/2026-12-27T15-58-47Z/report.json)) |

Dwie rzeczy dopisaliśmy po próbie do scenariusza:

- zaraz po `make restore` ryzyko AI skoczyło na jedną ocenę (15 s) do 92%. AL-11 czeka minutę, więc się nie zapalił;
- po awarii Edge kafelek ryzyka spada do 36% i jest zielony, bo znikają sygnały, na których model pracuje.

Zrzuty D1: [AL-11](d1-al-11.png), [AL-02](d1-al-02.png), [po przełączeniu](d1-po-przelaczeniu.png). Pełne wyjście obu
terminali: `terminal-1.txt`, `terminal-2.txt`; alerty: `zdarzenia.txt`; ryzyko AI: `ryzyko.txt`; log scenariusza S1:
`wstrzykniecia-S1.jsonl`.

## Przebieg

| Początek (UTC) | Terminal | Polecenie | Kod wyjścia | Czas |
|---|---|---|---|---|
| 15:49:19 | 1 | `B=https://localhost:8443/api/v1; api() { curl -s -w '\nHTTP %{http_code}\n' --cacert secrets/pki/ca.crt -H "X-API-Key: $(cat secrets/api_key_loadgen)" -H 'Content-Type: application/json' "$@"; }` | 0 | 0,0 s |
| 15:49:19 | 1 | `make status` | 0 | 0,7 s |
| 15:49:23 | 1 | `make audit` | 0 | 13,4 s |
| 15:49:39 | 1 | `curl -s -o /dev/null -w 'HTTP %{http_code}\n' --cacert secrets/pki/ca.crt $B/orders` | 0 | 0,0 s |
| 15:49:42 | 1 | `api -d '{"customer_id": 1, "items": [{"sku": "BHP-0001", "quantity": 2}]}' $B/orders` | 0 | 0,0 s |
| 15:49:45 | 1 | `docker compose exec -T -u postgres db-replica psql -X -d orders -c "select id, status, total, created_at from orders order by id desc limit 1"` | 0 | 0,1 s |
| 15:49:49 | 1 | `make chaos S=S6` | 0 | 0,4 s |
| 15:49:52 | 1 | `python3 scripts/seed.py --verify` | 1 | 0,3 s |
| 15:49:55 | 1 | `L=$(ls -t chaos/runs/*-S6/wstrzykniecia.jsonl \| head -1); XID=$(grep -o '"xid":"[0-9]*"' "$L" \| tail -1 \| tr -dc 0-9); T=$(grep -o '"t_target":"[^"]*"' "$L" \| tail -1 \| cut -d'"' -f4); echo "xid=$XID czas=$T"` | 0 | 0,0 s |
| 15:49:58 | 1 | `make restore XID=$XID INCIDENT="$T"` | 0 | 12,6 s |
| 15:50:14 | 1 | `python3 scripts/seed.py --verify` | 0 | 0,4 s |
| 15:51:18 | 1 | `make chaos S=S1 ARGS="--seed 2000 --przed-s 60 --degradacja-s 300 420"` | 0 | 586,7 s |
| 15:58:47 | 2 | `make failover REASON="AL-02 EdgeSiteDown po S1"` | 0 | 5,0 s |
| 15:58:57 | 2 | `docker compose start app-primary && scripts/gateway.sh state` | 0 | 0,3 s |

Oś czasu od startu S1:

| Czas | Zdarzenie |
|---|---|
| 0:00 | start: `make chaos S=S1` |
| 1:00 | scenariusz odcina łącze między ośrodkami |
| 1:25 | AL-11 (ryzyko AI): warunek spełniony, czeka na potwierdzenie |
| 1:55 | AL-04 (opóźnienie replikacji): warunek spełniony, czeka na potwierdzenie |
| 2:25 | AL-11 (ryzyko AI): **aktywny** |
| 2:55 | AL-04 (opóźnienie replikacji): **aktywny** |
| 5:53 | AL-07 (archiwum WAL): warunek spełniony, czeka na potwierdzenie |
| 6:46 | **baza Edge staje** (brak miejsca na WAL) |
| 6:52 | AL-01 (usługa przez bramę): warunek spełniony, czeka na potwierdzenie |
| 6:52 | AL-02 (ośrodek Edge): warunek spełniony, czeka na potwierdzenie |
| 6:58 | AL-04 (opóźnienie replikacji): zgasł |
| 7:07 | AL-13 (błędy 5xx): warunek spełniony, czeka na potwierdzenie |
| 7:07 | AL-01 (usługa przez bramę): **aktywny** |
| 7:07 | AL-12 (czas odpowiedzi): warunek spełniony, czeka na potwierdzenie |
| 7:08 | AL-11 (ryzyko AI): zgasł |
| 7:22 | AL-02 (ośrodek Edge): **aktywny** |
| 7:28 | start: `make failover REASON="AL-02 EdgeSiteDown po S1"` |
| 7:33 | koniec: `make failover REASON="AL-02 EdgeSiteDown po S1"` |
| 7:38 | start: `docker compose start app-primary && scripts/gateway.sh state` |
| 7:39 | koniec: `docker compose start app-primary && scripts/gateway.sh state` |
| 7:44 | AL-01 (usługa przez bramę): zgasł |
| 9:06 | AL-12 (czas odpowiedzi): **aktywny** |
| 9:06 | AL-13 (błędy 5xx): **aktywny** |
| 9:46 | koniec: `make chaos S=S1` |
