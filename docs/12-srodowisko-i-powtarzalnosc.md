# 12. Środowisko, zależności i powtarzalność

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Cloud/DevOps · **Status:** wersja końcowa (M7)

> **Zakres:** określa go [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2). Elementy niezrealizowane (Should) i poza zakresem (Won't) są oznaczone w tekście.

## 1. Wymagania sprzętowe i systemowe

| Zasób | Minimum | Uwagi |
|---|---|---|
| CPU | 4 vCPU | x86_64 lub arm64. Na arm64 (Apple Silicon) sprawdzone w całości; obrazy amd64 przeszły [INT-02 w emulacji](../evidence/INT-02/README.md), ale na prawdziwym procesorze x86_64 nikt ich nie uruchomił |
| RAM | 16 GB, z czego ≥ 6 GB dla Dockera | limity pamięci: 3,9 GiB dla profili `core` i `monitoring`, 4,9 GiB ze wszystkimi (dokument 03, rozdział 11) |
| Dysk | 25 GB wolnego miejsca | obrazy, wolumeny, dane do trenowania AI |
| System | macOS 14+, Linux (np. Ubuntu 22.04+), Windows 11 z WSL2 | sprawdzone: macOS i Linux w kontenerze (INT-02); Windows 11 z WSL2 — niesprawdzony |

## 2. Oprogramowanie na hoście

| Narzędzie | Zastosowanie |
|---|---|
| Docker Desktop 4.x lub Docker Engine z Compose v2 | uruchamianie środowiska |
| Git, GNU Make, `bash` | repozytorium i polecenia projektu |
| Python 3.12+ (`python3`) | skrypty w `scripts/` i `chaos/` — tylko biblioteka standardowa; testy i CI używają Pythona 3.12 |
| `openssl`, `curl`, `jq` | lokalne PKI, skrypty powłoki, testy na działającym środowisku |
| `shasum` lub `sha256sum`; na Linuksie GNU coreutils (nie BusyBox) | sumy SHA-256 dowodów, `date` |
| `pytest`, `gitleaks` | `make test`, `make test-sec` (rozdział 6) |
| `pre-commit` | hook gitleaks przed commitem |
| biblioteki z `ai/requirements-dev.txt` | tylko `make ai-plot` i testy `ai/tests`; trening i ocena modelu działają w kontenerze |

## 3. Lista zależności

Zasada: każdy obraz jest przypięty w Compose do konkretnej wersji **i digestu** (`obraz:wersja@sha256:…`), także obraz bazowy w `FROM` plików Dockerfile — sprawdza to [`tests/infra/test_compose.py`](../tests/infra/test_compose.py). Bezpośrednie zależności Pythona mają dokładne wersje w plikach `requirements*.txt`; sumy SHA-256 ma tylko `ci/requirements.txt`, a zależności pośrednie w `app/` i `ai/` nie są przypięte. Aktualizacje wyłącznie przez pull request z zielonym CI.

| Komponent | Źródło | Wersja | Licencja | Uwagi |
|---|---|---|---|---|
| PostgreSQL | oficjalny obraz `postgres` + obraz własny z pgBackRest | 18.7 | PostgreSQL License | sumy kontrolne stron włączone przy inicjalizacji; obraz własny: `db/image/` (przeniesiony z PoC) |
| pgBackRest | pakiet z repozytorium PGDG | ≥ 2.60, **nieprzypięta** (27.12.2026: 2.60.2) | MIT | znane ograniczenie powtarzalności: `apt` instaluje wersję bieżącą w dniu budowania; budowanie `db/image/` sprawdza tylko minimum 2.60 (2.59.3 poprawiło generowanie podkluczy i soli szyfrowania) |
| SeaweedFS | oficjalny obraz `chrislusf/seaweedfs` | 4.54 | Apache 2.0 | brama S3, wersjonowanie, Object Lock — potwierdzone w PoC-2; API wewnętrzne tylko na loopback (ADR-011) |
| HAProxy | oficjalny obraz `haproxy` | 3.2.28 (LTS) | GPL v2 | |
| Toxiproxy | `ghcr.io/shopify/toxiproxy` | 2.13.0 | MIT | łącze `vpn-link`; konfiguracja proxy w `wan/vpn-link.json` |
| Python (obraz bazowy) | `python:3.12-slim` | 3.12.16 | PSF | aplikacja, `ai-predictor`, `rpo-probe` |
| FastAPI, Uvicorn | PyPI | 0.165.2, 0.54.0 | MIT, BSD | `app/requirements.txt` |
| psycopg 3, psycopg_pool | PyPI | 3.3.9, 3.3.3 | LGPL v3 | `app/requirements.txt` |
| prometheus-client | PyPI | 0.26.0 | Apache 2.0 | `app/` i `ai/` |
| NumPy, SciPy, scikit-learn, joblib | PyPI | 2.5.5, 1.18.1, 1.9.1, 1.6.0 | BSD | `ai/requirements.txt` |
| Prometheus | `prom/prometheus` | 3.16.0 | Apache 2.0 | z odbiorem remote-write |
| Grafana | `grafana/grafana` | 13.3.2 | AGPL v3 | dashboardy jako kod |
| Grafana Alloy | `grafana/alloy` | 1.22.0 | Apache 2.0 | zastępuje Promtail (koniec wsparcia 02.03.2026) |
| postgres_exporter | `quay.io/prometheuscommunity/postgres-exporter` | 0.21.1 | Apache 2.0 | |
| node_exporter | `prom/node-exporter` | 1.13.1 | Apache 2.0 | z textfile collector dla metryk kopii |
| blackbox_exporter | `prom/blackbox-exporter` | 0.30.0 | Apache 2.0 | |
| aws-cli | `amazon/aws-cli` | 2.42.1 | Apache 2.0 | jednorazowe kontenery: zakładanie bucketu i testy kopii |
| Docker-in-Docker | `docker`, wariant `dind` | 29.10.2 | Apache 2.0 | pusta maszyna w INT-02 |
| supercronic | binarium z GitHub Releases (`aptible/supercronic`) w obrazie `db/image/` | v0.2.52 | MIT | harmonogram kopii w `backup-scheduler` (US-22); suma SHA-256 binarium amd64 i arm64 sprawdzana przy budowaniu |
| gitleaks | oficjalne wydanie (CI), pre-commit (US-30) | 8.30.1 | MIT | skan sekretów; w CI binarium z kontrolą SHA-256 |
| ruff, pytest | PyPI | 0.17.6, 9.2.0 | MIT | lint i testy w CI; wersje i sumy SHA-256 w `ci/requirements.txt` (testy w `app/`: pytest 9.1.1) |
| Docker Compose w CI | oficjalne wydanie `docker/compose` | 5.3.1 | Apache 2.0 | wtyczka instalowana w zadaniu CI z kontrolą SHA-256 |
| `actions/checkout`, `actions/setup-python` | GitHub | v7.0.1, v7.1.0 | MIT | przypięte do pełnego SHA commita |

Z planu nie wdrożono: Loki i docker-socket-proxy (US-65), Alertmanager i Mailpit (US-67), Trivy lub Grype (US-69) — Should; Locust (US-53) — Won't, ruch tworzy `scripts/loadgen.py`; pip-audit — poza zakresem ADR-012.

## 4. Konfiguracja jako kod

Nic nie konfigurujemy ręcznie w interfejsach — każda zmiana trafia do repozytorium:

- `docker-compose.yml` — usługi, sieci (N01, N03–N10, N12, N13; N02 — Won't, N11 — niezrealizowana, Should), profile, limity, etykiety, sekrety; zgodność z dokumentem 03 sprawdza `tests/infra/test_compose.py`;
- `gateway/haproxy.cfg` — frontend, backendy, health-checki, ACL ścieżek, limity żądań;
- `db/` — obraz PostgreSQL z pgBackRest i supercronic (`image/`); `postgresql.conf`, `pg_hba` i konfiguracje pgBackRest (Edge, DR, weryfikator) oraz harmonogram kopii (`backup.crontab`) w `config/`; skrypty inicjalizacji, ról i slotu `dr_slot` (`init/`); start repliki, `backup-scheduler`, kopia i jej metryki, weryfikator (`scripts/`);
- `wan/vpn-link.json` — proxy łącza `vpn-link` (replikacja 15432, kopie 18333), wczytywane przy starcie Toxiproxy;
- `storage/` — tożsamości i uprawnienia bramy S3 SeaweedFS (`s3-identities.json` — szablon, z którego `scripts/init-secrets.sh` tworzy plik `-s3.config` z kluczami; flagi bramy są w `docker-compose.yml`) i skrypt tworzenia bucketu z wersjonowaniem i Object Lock (`create-bucket.sh`);
- `monitoring/` — `prometheus.yml`, reguły alertów z testami, provisioning Grafany (źródło danych i dashboard D1 w JSON), konfiguracja Alloy, moduły blackbox;
- `chaos/` — scenariusze awarii S1, S5, S6, S7 z logiem wstrzyknięć (`chaos/chaos.py`) i nakładka Compose scenariusza S1 (`chaos/compose.s1.yml`: pg_wal na osobnym wolumenie tmpfs); opis: [`chaos/README.md`](../chaos/README.md);
- `scripts/` — procedury DR (`failover.py`, `restore.py`, `verify_backup.py`), testy i pomiary (`dr_test.py`, `dr_report.py`, `config_review.py`), dane i ruch (`seed.py`, `loadgen.py`), brama (`gateway.sh`), sekrety i lokalne PKI (`init-secrets.sh`);
- `ai/` — kampania przebiegów (`lab/`), zbiór danych, cechy, trening i ocena (`feniks_ai/`), usługa predykcji (`predictor/`), model z kartą (`model/`).

## 5. Instrukcja uruchomienia

| Polecenie | Działanie |
|---|---|
| `make init` | tworzy brakujące sekrety (`secrets/`), lokalne CA i certyfikaty usług (`scripts/init-secrets.sh`), buduje obrazy |
| `make up` / `make down` | uruchamia profile `core` i `monitoring` (inne wskazuje `COMPOSE_PROFILES`) i zakłada bucket kopii / usuwa kontenery, wolumeny zostają |
| `make stop` / `make start` | zatrzymuje stos bez usuwania kontenerów / uruchamia go ponownie i czeka na gotowość (np. po restarcie Dockera). Pliki i profile Compose bierze z `.env`, który zapisują `make demo`, `make demo-m5` i `make test-dr` |
| `make seed` | ładuje dane syntetyczne (ziarno 42) i zapisuje złotą sumę kontrolną |
| `make status` | stan ośrodków, replikacji, ostatnich kopii i testu odtworzenia |
| `make backup TYPE=full` | kopia na żądanie (`full` lub `diff`) |
| `make verify` | RB-05: `pgbackrest verify` i test odtworzenia w `backup-verifier` z walidacją danych |
| `make failover REASON="…"` | RB-01 — przełączenie awaryjne |
| `make restore XID=<xid> [INCIDENT="…"]` albo `TARGET="…"` | RB-02 (PITR) z walidacją i podmianą bazy Edge |
| `make chaos S=S1` | scenariusz awarii S1, S5, S6 lub S7 (S2–S4 — Won't) z logiem wstrzyknięć; opcje scenariusza w `ARGS` |
| `make load [RPS=5] [CZAS=60]` | ruch syntetyczny przez bramę (`scripts/loadgen.py`), najwyżej 15 żądań/s |
| `make test` | testy pytest (FUN i automatyczne SEC) |
| `make test-dr T=DR-01 RUNS=3` | seria testów DR-01 lub DR-02 z raportami w `evidence/`; każdy przebieg usuwa wolumeny i stawia świeże środowisko z `rpo-probe` |
| `make test-sec` | testy SEC Must na żywym środowisku i SEC-06 → `evidence/SEC/<czas>` |
| `make audit` | US-33 — przegląd konfiguracji działającego środowiska ([dokument 15](15-przeglad-konfiguracji.md)) → `evidence/US-33/<czas>` |
| `make test-int02` | INT-02 w kontenerze z pustym Dockerem → `evidence/INT-02/<czas>` |
| `make dr-report` | statystyki RTO/RPO z przebiegów DR (min, mediana, p90, maks.) → `evidence/DR-analiza/<czas>` |
| `make demo` / `make demo-m5` | pokaz M3–M5 na jednym stosie (nakładka S1, 5000 zamówień) / sam M5 (pełne dane); oba **usuwają wolumeny** i włączają profile `ai` i `test` — [M3-M4-M5-demo.md](M3-M4-M5-demo.md), [M5-demo.md](M5-demo.md) |
| `make ai-collect [PLAN="S7 S1 …"]` | kampania przebiegów S1 i S7 (przed każdym nowe wolumeny ośrodków) i eksport danych (`make ai-export`) |
| `make ai-train`, `make ai-eval`, `make ai-plot EVIDENCE=…` | trening i ewaluacja (`ai/model`, `evidence/US-41/<czas>`); ocena gotowego modelu na nowych przebiegach (`evidence/US-52/<czas>`); wykresy ryzyka |

Listę wypisuje `make help`. Celów `failback`, `reset` i `rotate-secrets` nie ma — niezrealizowane (Should, US-61), a `switchover` (RB-01P) jest poza zakresem (Won't). Do stanu startowego wracamy przez `docker compose --profile '*' down -v`, `make up` i `make seed`; ręczną rotację sekretów opisuje [dokument 05](05-bezpieczenstwo.md). Profil `ai` uruchamia `ai-predictor`, `test` — sondę `rpo-probe`, a `backup-ops` — jednorazowy `backup-verifier`.

Pierwsze uruchomienie na czystej maszynie:

```bash
git clone https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI feniks
```

```bash
cd feniks && make init && make up && make seed
```

Po uruchomieniu: brama pod `https://localhost:8443` (certyfikat lokalnego CA `secrets/pki/ca.crt`; certyfikat bramy ma nazwy `gateway`, `localhost` i `feniks.test` oraz adres 127.0.0.1), Grafana pod `http://127.0.0.1:3000`, API Toxiproxy łącza `vpn-link` pod `http://127.0.0.1:8475`.

**Przebieg uruchomienia.** `make init && make up && make seed` uruchamia ośrodek Edge, Cloud/DR i monitoring — 16 usług profili `core` i `monitoring` — i ładuje dane startowe. Role PostgreSQL powstają przy inicjalizacji bazy głównej (`db/init/10-roles.sh`, US-29), slot `dr_slot` — z `db/init/30-replication.sql` (US-20). `make up` uruchamia najpierw magazyn kopii i zakłada w nim bucket z Object Lock (`storage/create-bucket.sh`, US-21), potem pozostałe usługi; czeka, aż wszystkie będą zdrowe (`docker compose up --wait` — `backup-scheduler` jest zdrowy po utworzeniu stanzy i pierwszej kopii pełnej, US-22) i aż replika będzie odbierać WAL strumieniowo. Pomiar 09.12.2026 (MacBook Air M4, Docker Desktop, obrazy już zbudowane): `make up` od pustych wolumenów 15,6 s, `make seed` 7,1 s.

- testy bez uruchamiania kontenerów: `make test` (`python -m pytest tests`, a gdy są zależności aplikacji — także testy w `app/`; testy Compose wymagają Docker CLI); walidację i testy uruchamia też CI (rozdział 6);
- katalog sekretów wskazuje zmienna `FENIKS_SECRETS_DIR` (domyślnie `./secrets`); oczekiwane pliki wymienia sekcja `secrets:` w `docker-compose.yml`. Nowe sekrety wymagają nowych wolumenów (`docker compose down -v`), bo hasła ról zapisuje baza przy inicjalizacji;
- stan bramy (serwery `edge` i `dr`) pokazuje i zmienia `scripts/gateway.sh` przez runtime API HAProxy — np. `scripts/gateway.sh maint edge` odgradza Edge, a stan MAINT przetrwa restart bramy (plik stanu, ADR-006).

**INT-02 — środowisko od zera (NFR-07).** [`tests/infra/int-02.sh`](../tests/infra/int-02.sh) klonuje repozytorium, wykonuje te same trzy polecenia i uruchamia INT-01, a po starcie i na końcu sprawdza, czy działają wszystkie usługi; limit 15 min obejmuje pobranie obrazów. Na hoście odmawia, gdy istnieje już środowisko `feniks`; z `--kontener` (`make test-int02`) działa w jednorazowym kontenerze z pustym Dockerem, a z `--platforma linux/amd64` używa obrazów na inny procesor (w emulacji Grafana potrzebuje więcej pamięci, więc dostaje wtedy wyższy limit). Wynik: [dokument 09, rozdział 10](09-plan-testow.md#10-wyniki-końcowe).

**Testy na działającym środowisku.** Do testów, które zaczynają od czystego środowiska, służy nakładka `tests/infra/make-test-secrets.sh` — przy każdym uruchomieniu daje świeży komplet sekretów (czyści tylko katalog, który sama utworzyła; musi on być ignorowany przez Git albo leżeć poza repozytorium). `tests/infra/lab/bootstrap.sh` niczego nie tworzy zastępczo: sprawdza role i slot, zakłada bucket docelowym `storage/create-bucket.sh` i czeka na gotowość stanzy i repliki. `tests/infra/check-env.sh` sprawdza na uruchomionych kontenerach etykiety, limity, porty, brak sekretów w `docker inspect`, izolację stref i API `vpn-link`, TLS w przepływach F07 i F08, replikację przez tunel oraz sterowanie łączem. `tests/infra/check-e2e.sh` to test INT-01 z [dokumentu 09](09-plan-testow.md): `/health/ready` przez bramę z weryfikacją certyfikatu, blokada ścieżek wewnętrznych (`/metrics`, `/docs`, `/lab/*`), stan serwerów w runtime API, odrzucenie żądań bez klucza API i ze złym kluczem, a potem zamówienie przez bramę → widoczne w replice (próg 5 s) → segment WAL z zamówieniem w S3 (próg 2 min) → `pgbackrest info` pokazuje kopię. `tests/infra/check-backup.sh` sprawdza kopie pgBackRest (US-22) i nadrabianie repliki z archiwum (US-20) — opis w [dokumencie 06](06-backup-i-dr.md), rozdział 5; skrypt robi kilka kopii pełnych i na ok. minutę wyłącza proxy `edge-pg`, więc nie uruchamiamy go w trakcie testów DR. Wyniki z 09.12.2026 (środowisko od zera): `check-env.sh` 75 PASS, 0 FAIL, 0 SKIP; `check-e2e.sh` 9 PASS, 0 FAIL, 0 SKIP — zamówienie w replice po 269 ms, segment WAL w S3 po 43 s; `check-backup.sh` 37 PASS, 0 FAIL, 0 SKIP (97 s) — [`evidence/M3/2026-12-09T22-18-42Z/`](../evidence/M3/2026-12-09T22-18-42Z/podsumowanie.md).

```bash
tests/infra/check-env.sh && tests/infra/check-e2e.sh && tests/infra/check-backup.sh
```

`make init` buduje obrazy aktywnych profili (bez `ai-predictor`). Po każdej zmianie `db/image/`, `app/` albo `ai/` obrazy trzeba przebudować (`docker compose --profile '*' build`): `feniks/postgres-pgbackrest:18.7`, `feniks/app:dev` i `feniks/ai-predictor:dev` mają stałe nazwy, więc bez tego Compose użyje obrazów zbudowanych wcześniej, np. z innej gałęzi.

**Dane syntetyczne (US-13).** `make seed` uruchamia `python3 scripts/seed.py --seed 42` z katalogu głównego repozytorium (Python 3.12+ na hoście, wyłącznie biblioteka standardowa). Skrypt generuje z ziarnem 42 dane historyczne: 2000 klientów firmowych, 500 produktów i 200 000 zamówień z okresu 01.12.2025–30.11.2026 (593 244 pozycje), ładuje je do bazy `orders` w `db-primary` w jednej transakcji (COPY) i ustawia sekwencje tożsamości za wygenerowanymi identyfikatorami, więc zamówienia z API nie kolidują z danymi. Ziarno, liczności, złotą sumę kontrolną i czas załadowania zapisuje w tabeli `seed_info` (skrypt odbiera do niej uprawnienia wszystkim rolom poza właścicielem, więc `app_rw` jej nie odczyta ani nie zmieni). Domyślnie łączy się poleceniem `docker compose exec -T -u postgres db-primary psql …` (gniazdo lokalne, metoda peer); inną instancję wskazuje opcja `--psql` albo zmienna `FENIKS_SEED_PSQL`. Na bazie z `seed_info` niczego nie dopisuje: liczy złotą sumę z bazy, porównuje ją z zapisaną i kończy się kodem 0, a przy niezgodności — kodem 1. Inne dane wymagają nowych wolumenów (`docker compose down -v`). Pomiar 09.12.2026 na kontenerze PostgreSQL 18.7 z limitami `db-primary` (1 CPU, 512 MiB), bez replikacji i archiwizacji WAL: generowanie 1,1 s, ładowanie 4,0–4,2 s (trzy przebiegi), złota suma z bazy 0,5 s; baza po załadowaniu ma 104 MB. Na pełnym środowisku (`make up`, z replikacją przez tunel i archiwizacją WAL do S3) ładowanie trwało 5,0 s, a całe `make seed` — 7 s; jedno załadowanie zapisuje ok. 139 MB WAL.

**Złota suma kontrolna** (FR-02) to SHA-256 kanonicznego eksportu danych historycznych: wyniku `COPY (SELECT … ORDER BY klucz) TO STDOUT` dla czterech tabel w sesji z ustalonymi `client_encoding`, `DateStyle`, `TimeZone` i `extra_float_digits` — tylko dla wygenerowanych wierszy (klienci i zamówienia o identyfikatorach do liczności z `seed_info`, pozycje tych zamówień, wszystkie produkty) i tylko dla kolumn, których API nie zmienia, czyli bez `orders.status` i `orders.updated_at`. Zmiana statusu zamówienia i nowe zamówienia z API sumy nie zmieniają; zmiana kwoty, klienta lub produktu albo usunięcie wiersza — tak (np. scenariusz S6). Zapytania i format: opis w [`scripts/seed.py`](../scripts/seed.py). Tę samą sumę skrypt liczy z danych w pamięci i po załadowaniu sprawdza, że jest równa sumie z bazy. Dla ziarna 42 i domyślnych liczności złota suma to `acae3e380763962be279e86e67b88eafc781d54295f397073bbe5c58a76c08cd` — wartości pilnuje test regresyjny w [`tests/seed/`](../tests/seed/), uruchamiany w CI. Powtarzalność bez bazy (FUN-05) oraz sprawdzenie innej instancji bez zapisu, np. odtworzonej z kopii (walidacja danych z [dokumentu 06](06-backup-i-dr.md), rozdział 5):

```bash
python3 scripts/seed.py --dry-run
```

```bash
python3 scripts/seed.py --verify --psql "docker exec -i -u postgres <kontener> psql -X -d orders"
```

**Scenariusze awarii (US-38).** Na środowisku uruchomionym jak wyżej działają S5, S6, S7 i wariant DR-04 scenariusza S1 (opcje i polecenia przywracania: [`chaos/README.md`](../chaos/README.md)); log każdego przebiegu trafia do `chaos/runs/<przebieg>/wstrzykniecia.jsonl` (katalog ignorowany przez Git). `make chaos` uruchamia `python3 chaos/chaos.py`; opcje scenariusza przekazuje zmienna `ARGS`:

```bash
make chaos S=S7 ARGS="--czas-s 600"
```

S1 do awarii wymaga świeżego środowiska (po `down -v`) z nakładką, która przenosi pg_wal bazy głównej na wolumen tmpfs 192 MiB. Zmienna `COMPOSE_FILE` sprawia, że nakładki używa każde kolejne polecenie `docker compose`, także w `make` i przy sprzątaniu; po niej środowisko uruchamia to samo `make up` co wyżej, ale bez `make seed`: S1 nie korzysta z danych startowych, a ich załadowanie zapisuje ok. 139 MB WAL, czyli większość tmpfs. Potem scenariusz:

```bash
export COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml
```

```bash
make chaos S=S1
```

Sprzątanie (usuwa kontenery i wolumeny, sekrety zostają):

```bash
docker compose --profile '*' down -v
```

## 6. CI/CD

CI działa w GitHub Actions — [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) — i uruchamia się przy każdym pull requeście (do dowolnej gałęzi bazowej, więc także dla PR-ów w stosie) oraz przy każdym pushu do `main`. Zielone CI jest częścią Definition of Done ([dokument 10, rozdział 5](10-backlog-i-harmonogram.md#5-definition-of-ready-i-definition-of-done)). Wszystkie zadania działają na `ubuntu-24.04` z Pythonem 3.12, równolegle, z limitem czasu 5–10 min.

| Zadanie (nazwa kontroli w PR) | Co sprawdza | Narzędzia |
|---|---|---|
| Lint (ruff) | `ruff check .` według [`ruff.toml`](../ruff.toml): reguły E, W, F, I, B, UP dla Pythona 3.12, linia do 120 znaków; bez katalogu `poc/` — zamrożonego kodu dowodów M2 (uzasadnienie w pliku) | ruff 0.17.6 |
| Testy i walidacja Compose | `docker compose --profile '*' config --quiet` bez plików sekretów; `pytest tests` — statyczne testy Compose, generatora sekretów, izolacji magazynu SEC-12, metryk kopii, przeglądu konfiguracji, generatora ruchu i regresji usterek (`tests/infra`), testy scenariuszy awarii (`tests/chaos`), generatora danych z FUN-05 (`tests/seed`) i test SEC-06 z gitleaks (`tests/security`); pominięty test to błąd ([`ci/sprawdz_pominiete.py`](../ci/sprawdz_pominiete.py)) | pytest 9.2.0, Docker Compose 5.3.1, gitleaks 8.30.1 |
| Testy aplikacji | `pytest` w `app/` — testy usługi zamówień na tymczasowym klastrze PostgreSQL z binariów obrazu runnera (PostgreSQL 16, bez osobnej bazy ani kontenera); pominięty test to błąd | zależności z `app/requirements-dev.txt` |
| Testy części AI | `pytest ai/tests` — etykiety, przyczynowość cech, eksport danych, końcowa ocena, zgodność modelu z kartą i progu z AL-11, odmowa modelu o złej sumie SHA-256; pominięty test to błąd | zależności z `ai/requirements-dev.txt` |
| Sekrety (gitleaks) | pełna historia sprawdzanego commita — dla PR to commit scalenia: historia gałęzi bazowej i wszystkie commity PR; sekrety maskowane w logu (logi są publiczne); każde znalezisko kończy zadanie błędem | gitleaks 8.30.1 |

Zasady:

- akcje tylko od GitHub, przypięte do pełnego SHA commita z wersją w komentarzu: `actions/checkout` v7.0.1, `actions/setup-python` v7.1.0 (część US-69);
- token z `permissions: contents: read` i `persist-credentials: false`; żadnych sekretów w CI;
- Compose i gitleaks pobieramy z oficjalnych wydań na GitHubie i przed uruchomieniem sprawdzamy SHA-256; Compose jest przypięty, bo obraz runnera ma inną wersję (2.38.2 w grudniu 2026), zmienianą bez zapowiedzi;
- narzędzia Pythona instalujemy z dokładnymi wersjami i sumami SHA-256 (`pip install --require-hashes -r ci/requirements.txt`);
- wersje narzędzi zmieniamy tylko przez pull request z zielonym CI; nowy push do PR anuluje poprzedni przebieg tego PR;
- zasada zespołu: zmiany do `main` przez pull request z zielonym CI (GitHub jej nie wymusza, bo gałąź nie ma włączonej ochrony).

Poza obecnym CI (zakres według [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2)):

| Element | Priorytet | Uwagi |
|---|---|---|
| skan obrazów (Trivy lub Grype) i budowa obrazów w CI | Should — US-69, niezrealizowane | obrazy budują `make init` i INT-02 |
| uruchomienie profilu `core` i smoke INT-01 | Won't — US-49 | |
| hadolint, yamllint, shellcheck, pip-audit, raporty JUnit jako artefakty, SBOM | poza zakresem ADR-012 | |

**Te same kontrole lokalnie** — z katalogu głównego repozytorium, Python 3.12+ i Docker z Compose v2 (testy Compose sprawdzone też na Compose 2.35):

```bash
python -m pip install --require-hashes -r ci/requirements.txt
```

```bash
ruff check .
```

```bash
docker compose --profile '*' config --quiet && python -m pytest tests -ra
```

Test SEC-06 (`tests/security`) potrzebuje gitleaks w `PATH` albo w zmiennej `GITLEAKS`; bez niego lokalnie jest pomijany. Hook pre-commit (US-30, konfiguracja w `.pre-commit-config.yaml`) instaluje w klonie repozytorium polecenie `pre-commit install`.

Testy aplikacji uruchamiamy w `app/`, w osobnym środowisku wirtualnym (`app/requirements-dev.txt` ma własną wersję pytest), z binariami PostgreSQL (domyślnie `/usr/lib/postgresql/*/bin`, inną ścieżkę wskazuje `FENIKS_TEST_PG_BIN`):

```bash
cd app && python -m pip install -r requirements-dev.txt && python -m pytest -ra
```

Testy części AI — z katalogu głównego, też w osobnym środowisku:

```bash
python -m pip install -r ai/requirements-dev.txt && python -m pytest ai/tests -ra
```

gitleaks w tej samej wersji co CI ([wydanie 8.30.1](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1); sumę archiwum porównujemy z `gitleaks_8.30.1_checksums.txt`) — skan jak w CI, czyli pełna historia bieżącego commita. Nie skanujemy w CI wszystkich gałęzi (`--all`, domyślne w gitleaks), żeby wynik PR zależał tylko od zmian, które scala; gałąź każdej osoby sprawdza jej własny PR:

```bash
gitleaks git --redact --verbose --log-opts="--full-history --diff-filter=tuxdb HEAD" .
```

Bez `--log-opts` gitleaks skanuje wszystkie gałęzie — tak sprawdziliśmy repozytorium przed włączeniem CI (08.12.2026): wszystkie gałęzie i pull requesty z GitHub (18 commitów, z `refs/pull/*`) oraz gałęzie lokalne — 0 znalezisk, więc plik `.gitleaks.toml` z wyjątkami nie jest potrzebny. Fałszywy alarm wolno dopisać do wyjątków tylko z komentarzem i po sprawdzeniu, że to nie sekret; prawdziwy sekret trzeba unieważnić (rotacja), a nie wyciszyć.

Składnię workflow sprawdza [actionlint](https://github.com/rhysd/actionlint) razem z shellcheck dla kroków `run`:

```bash
docker run --rm -v "$PWD:/repo:ro" --workdir /repo rhysd/actionlint:1.7.12@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667
```

## 7. Zasady powtarzalności

1. **Przypięte wersje** obrazów (digesty) i bezpośrednich zależności Pythona; wyjątki: pgBackRest i zależności pośrednie (rozdział 3).
2. **Ustalone ziarna** danych syntetycznych i treningu modelu; ziarno scenariusza awarii zapisuje log wstrzyknięć.
3. **Brak ręcznych kroków** — wszystko przez Makefile i pliki w repozytorium.
4. **Stan startowy na żądanie** — `down -v`, `make up` i `make seed` (rozdział 5).
5. **Dowody z sumami kontrolnymi** — wyniki testów w `evidence/` z plikami `SHA256SUMS`.
6. **Weryfikacja** — test INT-02 (środowisko od zera w ≤ 15 min), wykonany 27.12.2026 w kontenerze z pustym Dockerem, także na obrazach amd64 w emulacji.

## 8. Ograniczenia rozwiązania

| ID | Ograniczenie | Wpływ | Odpowiednik produkcyjny |
|---|---|---|---|
| L-01 | Jeden host Docker — ośrodki są logiczne, nie fizyczne | awaria hosta to awaria obu ośrodków | osobne lokalizacje (biuro i region chmury) |
| L-02 | Brama jest pojedynczym punktem awarii | awaria bramy zatrzymuje ruch mimo zdrowych ośrodków | redundantny load balancer lub DNS failover |
| L-03 | Replikacja asynchroniczna | przy nagłej awarii możliwa utrata ostatnich transakcji (RPO > 0) | replikacja synchroniczna przy niskim opóźnieniu WAN lub akceptacja ryzyka |
| L-04 | Przełączenie półautomatyczne | RTO całkowite zależy od reakcji operatora | automatyzacja z kworum i potwierdzeniem |
| L-05 | Symulacja WAN na poziomie TCP (Toxiproxy) | brak utraty pojedynczych pakietów IP, asymetrii tras, efektów MTU i NAT | testy na rzeczywistym łączu |
| L-06 | Dane i awarie syntetyczne | wyniki AI nie przenoszą się wprost na produkcję; awarie nagłe są nieprzewidywalne | trening na danych z eksploatacji |
| L-07 | Odgrodzenie realizuje operator z dostępem do Dockera | szerokie uprawnienia operatora (T-20) | fencing przez API chmury lub IPMI z wąskimi uprawnieniami |
| L-08 | Wspólny zegar hosta | upraszcza pomiary RTO/RPO | NTP w każdym ośrodku i korekta przesunięć |
| L-09 | Magazyn S3 na jednym węźle | brak redundancji samego magazynu kopii | usługa obiektowa z replikacją między strefami |
| L-10 | Mała baza (ok. 100 MB) | czasy odtworzenia rosną z rozmiarem danych; wyników nie ekstrapolujemy | testy na danych o docelowym rozmiarze |
| L-11 | Laptop jako platforma | ograniczone zasoby; uśpienie może zaburzyć zegar i pomiary | dedykowane serwery; w projekcie wyznaczona maszyna demonstracyjna |
