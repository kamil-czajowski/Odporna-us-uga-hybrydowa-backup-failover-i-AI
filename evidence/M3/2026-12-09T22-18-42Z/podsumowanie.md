# M3 — środowisko od zera i pierwszy przepływ end-to-end (INT-01)

> **Przebieg:** 09.12.2026, 22:18–22:22 UTC · **Gałąź:** `feat/US-12-16-21-29-30-54-zabezpieczenia` @ `f4e5132` — ostatnia gałąź stosu #72 → #73 → #74 → #75 → #59 → `feat/US-13-17-19-brama-dane-makefile` → ta gałąź · **Start:** `docker compose --profile '*' down -v` i nowy katalog sekretów, więc wszystko od pustych wolumenów

Wynik: środowisko startuje trzema poleceniami (`make init`, `make up`, `make seed`). Wszystkie kontrole na działającym środowisku przeszły bez błędów i bez pominięć. Zamówienie złożone przez bramę z kluczem API było w replice w DR po 269 ms, a segment WAL z tym zamówieniem był w S3 po 43 s.

## Wyniki

| Krok | Wynik | Czas | Plik |
|---|---|---|---|
| `make init` — sekrety, lokalne CA i certyfikaty (`scripts/init-secrets.sh`), budowa obrazów | kod 0; obrazy z pamięci podręcznej Dockera | 2,7 s | `surowe/make-init.txt` |
| `make up` od pustych wolumenów | kod 0; bucket z Object Lock założony przed startem pozostałych usług, 16 usług działa, replikacja `streaming` | 15,6 s | `make-up.txt` |
| `make seed` | 2000 klientów, 500 produktów, 200 000 zamówień, 593 244 pozycje; złota suma `acae3e38…` zgodna z bazą | 7,1 s | `make-seed.txt` |
| `tests/infra/check-env.sh` | 75 PASS, 0 FAIL, 0 SKIP | 12,8 s | `check-env.txt` |
| `tests/infra/check-e2e.sh` — INT-01 i kontrole bramy | 9 PASS, 0 FAIL, 0 SKIP | 44,6 s | `check-e2e.txt` |
| `tests/infra/check-backup.sh` | 37 PASS, 0 FAIL, 0 SKIP | 96,9 s | `check-backup.txt` |
| `make status` | usługi działają, brama: `edge` UP, replikacja `streaming` z zaległością 0 B, stanza `ok` | 1,1 s | `status.txt` |
| zabezpieczenia — certyfikaty, prawa plików sekretów (bez treści), role, klucze API (bez skrótów), bucket | zgodne z dokumentem 05 (ustalenia niżej) | — | `zabezpieczenia.txt` |
| brama — odgrodzenie Edge przetrwa restart (ADR-006) | 200 → `maint edge` → 503 → restart bramy → nadal MAINT i 503 → `ready edge` → 200 po 1 s | — | `brama.txt` |
| PERF-02 — pamięć 16 kontenerów po danych i kontrolach | 1080 MiB (1,05 GiB); próg dokumentu 09: 6 GB | — | `perf-02.txt` |
| ruff, `docker compose --profile '*' config --quiet`, `pytest tests` z gitleaks dla SEC-06 | bez uwag; OK; 267 passed, 0 pominiętych | 7,9 s | `testy-statyczne.txt` |
| testy aplikacji (`app/tests`) na PostgreSQL 18.7 | 54 passed, 0 pominiętych | 2,5 s | `testy-aplikacji.txt` |
| gitleaks 8.30.1 na całej historii gałęzi | 71 commitów, brak znalezisk | 0,3 s | `gitleaks.txt` |

## INT-01 — przepływ end-to-end (dokument 09)

| Kontrola | Wynik |
|---|---|
| E1 | `/health/ready` przez bramę: 200, TLS zweryfikowany certyfikatem lokalnego CA |
| E2 | `/metrics`, `/docs` i `/lab/*` zablokowane na bramie (404) |
| E3 | runtime API: `edge` UP (główny), `dr` DOWN (zapasowy — baza DR jest repliką tylko do odczytu) |
| K1 | bez klucza API 401, ze złym kluczem 401, z kluczem `loadgen` 200 |
| I1 | `POST /api/v1/orders` przez bramę: 201, zamówienie 200001 |
| I2 | zamówienie 200001 widoczne w `db-replica` po 269 ms (próg 5000 ms) |
| I3 | `GET /api/v1/orders/200001` przez bramę: 200 |
| I4 | segment WAL `00000001000000000000000E` z zamówieniem w S3 po 43 s (próg 120 s; `archive_timeout` 60 s) |
| I5 | `pgbackrest info`: 1 kopia, `20261209-221903F`, stanza `ok` |

## Ustalenia

- **Certyfikaty.** Certyfikat bramy ma nazwy `gateway`, `localhost`, `feniks.test` i adres 127.0.0.1, ważność 90 dni (do 09.03.2027); CA — 365 dni. Wszystkie 6 certyfikatów usług przechodzi `openssl verify` z lokalnym CA.
- **Prawa plików sekretów.** Katalog sekretów i jego podkatalogi mają 0700. Pliki czytane przez usługi bez roota (aplikacje — uid 10001, HAProxy — uid 99, eksportery i Grafana) mają 0644, bo Compose montuje sekrety plikowe z prawami z hosta; na hoście chroni je katalog 0700. Pozostałe pliki mają 0600. Listę plików 0644 potwierdza Security (dokument 05, rozdział 6).
- **Role PostgreSQL** (`db/init/10-roles.sh`). Są 4 role, żadna nie jest superużytkownikiem, `REPLICATION` ma tylko `replicator`. `app_rw` nie ma `DELETE` na `orders` ani `INSERT` na `api_keys` (na `api_keys` tylko `SELECT`). `dr_operator` ma `EXECUTE` na `pg_promote()` w bazie `postgres`.
- **Klucze API** (US-12). W tabeli `api_keys` są 2 klucze, żaden nie jest unieważniony: `loadgen` (`orders:read`, `orders:write`) i `rpo-probe` (`probe:write`). Baza przechowuje tylko skróty SHA-256; zakresów usługa jeszcze nie wymusza (US-60, Should).
- **Bucket kopii.** `feniks-pgbackrest`: wersjonowanie `Enabled`, Object Lock GOVERNANCE 7 dni. Ponowne `storage/create-bucket.sh` sprawdza ustawienia i niczego nie zmienia.
- **Rozmiar danych.** Baza `orders` po `make seed` ma 104 MB.
- **Brak sekretów w dowodach.** Żadna z 67 wartości z katalogu sekretów (każdy wiersz pliku od 16 znaków, bez certyfikatów) nie występuje w plikach tego katalogu.

## Jak powtórzyć

Z katalogu głównego repozytorium. `make init` nie zmienia istniejących sekretów; nowe sekrety wymagają nowych wolumenów, bo hasła ról zapisuje baza przy inicjalizacji.

```bash
docker compose --profile '*' down -v     # usuwa dane laboratorium
make init && make up && make seed
tests/infra/check-env.sh && tests/infra/check-e2e.sh && tests/infra/check-backup.sh
make status
```

`check-backup.sh` zmienia stan laboratorium (kilka kopii pełnych, minuta bez proxy `edge-pg`) — nie uruchamiamy go w trakcie testów DR.

## Środowisko

macOS 27.0.1 (arm64), Docker Desktop: Docker 29.7.2, Compose 5.3.1, 10 CPU i 7,75 GiB pamięci dla Dockera. Narzędzia na hoście: Python 3.13.12, ruff 0.17.6, pytest 9.2.0; gitleaks 8.30.1 z obrazu `zricethezav/gitleaks:v8.30.1`.

## Pliki

| Plik | Zawartość |
|---|---|
| `make-up.txt`, `make-seed.txt` | wyjście `make up` i `make seed` z czasem i kodem wyjścia |
| `check-env.txt`, `check-e2e.txt`, `check-backup.txt` | pełne wyjście trzech kontroli |
| `status.txt` | `make status` po kontrolach |
| `zabezpieczenia.txt` | certyfikaty, prawa plików sekretów, role i uprawnienia, klucze API, bucket |
| `brama.txt` | odgrodzenie Edge, restart bramy i powrót |
| `perf-02.txt` | `docker stats` 16 kontenerów i suma |
| `testy-statyczne.txt`, `testy-aplikacji.txt`, `gitleaks.txt` | kontrole jak w CI |
| `surowe/` | `down -v` przed startem, `make init`, log przebiegu z czasami |
| `SHA256SUMS` | sumy SHA-256 wszystkich plików powyżej |
