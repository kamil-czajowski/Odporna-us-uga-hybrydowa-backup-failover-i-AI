# 05. Mechanizmy bezpieczeństwa, tożsamość i logowanie

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.2 · **Data:** 09.12.2026 · **Właściciel:** Security Engineer · **Status:** w rozdziałach 3–7 opis wdrożenia sekretów i PKI, ról bazy, bucketu z Object Lock oraz testów SEC-06 i SEC-12 (US-16, US-21, US-29, US-30, US-54); otwarte decyzje Security w rozdziałach 3, 5, 6 i 7

> **Zakres po M2:** priorytety elementów opisanych w tym dokumencie określa [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2) (zaakceptowana przez zespół 07.12.2026). Elementy Won't nie będą realizowane — tutaj: mTLS między bramą a ośrodkami, `backup-maint` i jego klucz, przywracanie wersji obiektów kontem break-glass (US-55). Elementy Should powstaną dopiero po Must — tutaj: zakresy uprawnień kluczy API, hardening kontenerów, skan obrazów, centralne logi w Loki. Opis zaktualizujemy razem z implementacją obszaru, najpóźniej przed M5.

## 1. Zasady

1. **Obrona warstwowa** — każda warstwa (sieć, transport, tożsamość, dane, kopie) zakłada, że poprzednia może zawieść.
2. **Najmniejsze uprawnienia** — każda usługa ma własną tożsamość i dokładnie te prawa, których potrzebuje.
3. **Kopie są ostatnią linią obrony** — mają osobne poświadczenia, są szyfrowane i niezmienne; aplikacja nie ma do nich drogi.
4. **Zero sekretów w repozytorium** — sekrety generuje skrypt, a skan w CI to egzekwuje.
5. **Wszystko, co uprzywilejowane, zostawia ślad** — przełączenie, odtworzenie i zmiany danych są audytowane.

Wymagania SR-01…SR-12 i ich weryfikację opisuje [dokument 02](02-wymagania.md); zagrożenia, przed którymi chronią — [dokument 04](04-model-zagrozen.md).

## 2. Tożsamości i uprawnienia

### Tożsamości ludzkie

| Tożsamość | Kto | Uprawnienia | Uwierzytelnienie |
|---|---|---|---|
| Operator | członkowie zespołu | uruchamianie skryptów failover/restore/chaos na hoście, rola Grafany Editor | dostęp do hosta, hasło Grafany |
| Administrator Grafany | Lider, AI/Monitoring | konfiguracja Grafany (dashboardy i tak są provisionowane jako kod) | hasło z Docker secret |
| Obserwator | prowadzący, osoby na demonstracji | rola Grafany Viewer | osobne konto |
| Break-glass magazynu kopii | Security Engineer (w zastępstwie Lider) | pełne prawa w magazynie S3, w tym obejście blokady GOVERNANCE | poświadczenie przechowywane poza środowiskiem; każde użycie raportowane i kończy się rotacją |

### Tożsamości techniczne

| Tożsamość | Używa | Uprawnienia | Czego nie może |
|---|---|---|---|
| `app_rw` (PostgreSQL) | `app-primary`, `app-standby` | SELECT, INSERT, UPDATE w schemacie aplikacji | DELETE, TRUNCATE, DDL, replikacja |
| `replicator` (PostgreSQL) | `db-replica` | wyłącznie protokół replikacji | zapytania SQL do danych |
| `monitoring` (PostgreSQL) | postgres_exporter | rola `pg_monitor` (statystyki) | odczyt danych biznesowych |
| `dr_operator` (PostgreSQL) | skrypt failover | wyłącznie `pg_promote()` na replice | odczyt i zmiana danych |
| `postgres` (superuser) | pgBackRest, administracja | pełne — tylko przez lokalne gniazdo uniksowe | logowanie przez sieć |
| `pgbr-writer-edge` (S3) | pgBackRest w Edge | zapis, odczyt, lista w buckecie kopii | trwałe usunięcie lub nadpisanie wersji |
| `pgbr-writer-dr` (S3) | pgBackRest w DR po promocji | jak wyżej | jak wyżej; nieużywany przed przełączeniem |
| `pgbr-reader` (S3) | `db-replica` (archive-get), `backup-verifier`, skrypt restore | odczyt, lista | zapis, usuwanie |
| klucze API klientów | `loadgen`, `rpo-probe` | zakresy opisane w rozdziale 3 | wywołania spoza zakresu |

## 3. Uwierzytelnianie i autoryzacja w usłudze zamówień

| Klient | Klucz API | Zakresy | Dostęp przez bramę |
|---|---|---|---|
| handlowcy i klienci B2B (`loadgen`) | `client-sales-*` | `orders:read`, `orders:write` | tak |
| raportowanie | `client-report-*` | `orders:read` | tak |
| sonda pomiarowa (`rpo-probe`) | `probe-*` | `probe:write` | tak |
| laboratoryjne wstrzykiwanie awarii | `lab-admin` | `lab:admin` | **nie** — brama blokuje `/lab/*`, a endpoint działa tylko z flagą `FENIKS_LAB_FAULTS=1` |

- Klucze mają 256 bitów entropii; w tabeli `api_keys` (US-12, [`db/init/21-api-keys.sql`](../db/init/21-api-keys.sql)) przechowujemy tylko skrót SHA-256 klucza, nazwę klienta, zakresy i datę unieważnienia (`revoked_at`). Przy tak losowych kluczach zwykły SHA-256 wystarcza. Usługa zamówień liczy skrót klucza z nagłówka `X-API-Key` i szuka go wśród kluczy nieunieważnionych — porównywane są skróty, nie klucze, więc czas odpowiedzi mógłby zdradzić najwyżej fragment skrótu, z którego klucza nie da się odtworzyć ([`app/feniks_app/security.py`](../app/feniks_app/security.py)). Klucze `loadgen` i `rpo-probe` (64 małe znaki szesnastkowe) oraz plik skrótów `api_key_hashes` (wiersz `<klient> <SHA-256 klucza> <zakresy po przecinku>`) generuje `scripts/init-secrets.sh` (rozdział 6). Tabelę wypełnia przy inicjalizacji bazy głównej [`db/init/22-api-keys.sh`](../db/init/22-api-keys.sh) z sekretu `api_key_hashes`, zamontowanego tylko w `db-primary`; replika dostaje tabelę przez replikację. Unieważnienie klucza (`revoked_at`) działa od następnego żądania.
- Brak klucza, zły albo unieważniony klucz → `401` z nagłówkiem `WWW-Authenticate: ApiKey` (US-12). Poprawny klucz bez zakresu → `403` i logowanie odmów z identyfikatorem klienta (nigdy z samym kluczem) — Should, US-60 (ADR-012); do tego czasu log dostępu zapisuje nazwę klienta i deklarowany zakres.
- API nie udostępnia usuwania zamówień — anulowanie jest zmianą statusu. Ogranicza to skutki przejęcia klucza lub błędu (T-10).
- Brama: limity żądań na klucz API (stick-table, próg dobrany do profilu z testu PERF-01), blokada ścieżek `/metrics`, `/lab/*` i `/docs` z zewnątrz, maskowanie nagłówka `X-API-Key` w logach.

## 4. Role i dostęp do bazy danych

Role tworzy skrypt [`db/init/10-roles.sh`](../db/init/10-roles.sh) (US-29), uruchamiany raz przy inicjalizacji bazy głównej, przed schematem `20-schema.sql`. Hasła czyta psql z plików sekretów (`/run/feniks/<rola>_password`) do zmiennych psql — nie trafiają do argumentów procesów ani do logu serwera (sesja wyłącza zapis treści poleceń, także przy błędzie); serwer zapisuje je jako SCRAM-SHA-256, co skrypt sprawdza na końcu. Uprawnienia (wyciąg ze skryptu):

```sql
CREATE ROLE app_rw LOGIN PASSWORD :'app_rw_password';
GRANT CONNECT ON DATABASE orders TO app_rw;
GRANT USAGE ON SCHEMA public TO app_rw;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO app_rw;  -- bez DELETE, TRUNCATE i DDL
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO app_rw;   -- tabele z 20-schema.sql
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO app_rw;

CREATE ROLE replicator LOGIN REPLICATION PASSWORD :'replicator_password';

CREATE ROLE monitoring LOGIN PASSWORD :'monitoring_password';
GRANT pg_monitor TO monitoring;

CREATE ROLE dr_operator LOGIN PASSWORD :'dr_operator_password';
\connect postgres
GRANT EXECUTE ON FUNCTION pg_promote(boolean, integer) TO dr_operator;   -- wyłącznie promocja repliki
```

`pg_promote()` jest obiektem bazy, więc uprawnienie nadajemy w bazie `postgres`, z którą łączy się `dr_operator` (jak w PoC-1) — nadane w bazie `orders` nie działa w bazie `postgres` (sprawdzone 09.12.2026: `permission denied for function pg_promote`). Wiersza `REVOKE INSERT, UPDATE ON api_clients` ze szkicu z M2 w skrypcie nie ma, bo schemat nie ma tabeli `api_clients` (rozdział 3). Skrypt sprawdzono 09.12.2026 w jednorazowym kontenerze z obrazem `feniks/postgres-pgbackrest:18.7`, z `db/init`, `postgresql.conf` i sekretami zamontowanymi jak w Compose (do `pg_hba.conf` Edge dodano na czas testu wiersze `hostssl` dla 127.0.0.1, żeby logować się z wnętrza kontenera): role i atrybuty, logowanie hasłami z sekretów przez TLS (`verify-full`), INSERT i UPDATE dozwolone, DELETE, TRUNCATE i DDL odrzucone, `monitoring` i `dr_operator` bez odczytu danych `orders`, `dr_operator` z prawem do `pg_promote()`, żadne hasło w logu kontenera.

Role tworzymy na bazie głównej — replikacja przenosi je na replikę, więc `dr_operator` istnieje w DR przed awarią.

Szkic `pg_hba.conf` (Edge; replika ma analogiczny z własnymi podsieciami):

```text
# TYPE      DATABASE     USER          ADDRESS                    METHOD
local       all          postgres                                 peer
local       postgres     dr_operator                              scram-sha-256
hostssl     orders       app_rw        <podsieć net-edge-data>    scram-sha-256
hostssl     postgres     monitoring    <podsieć net-edge-data>    scram-sha-256
hostssl     replication  replicator    <adres vpn-link w N05>     scram-sha-256
hostnossl   all          all           0.0.0.0/0                  reject
host        all          all           0.0.0.0/0                  reject
```

Na replice reguła dla `dr_operator` ma postać `hostssl postgres dr_operator <podsieć net-dr-data> scram-sha-256`: skrypt failover łączy się z kontenera operatora z `sslmode=verify-full`, a hasło nie opuszcza tego kontenera. Taką konfigurację sprawdził PoC-1 (testy PRIV-01…03: promocja — tak, baza `orders` — nie, `pg_authid` — nie); działającą wersję obu plików `pg_hba` zawiera katalog [`poc/poc1-replikacja/config/`](../poc/poc1-replikacja/config/).

Ustawienia serwera: `ssl = on`, `ssl_min_protocol_version = 'TLSv1.2'`, `password_encryption = scram-sha-256`, sumy kontrolne stron danych włączone przy inicjalizacji klastra.

Wyjątki od domyślnych uprawnień ustawiają skrypty, które tworzą tabele: na `api_keys` ([`db/init/21-api-keys.sql`](../db/init/21-api-keys.sql), US-12) `app_rw` ma tylko `SELECT` — skróty kluczy wczytuje przy inicjalizacji `db/init/22-api-keys.sh`; z tabeli `seed_info` (złota suma danych startowych, US-13) uprawnienia innych ról niż właściciel są odebrane.

## 5. Ochrona kopii zapasowych

| Mechanizm | Realizacja | Zagrożenie | Test |
|---|---|---|---|
| Oddzielone poświadczenia | osobne klucze zapisu, odczytu i break-glass (rozdział 2); aplikacje bez kluczy i bez ścieżki sieciowej do magazynu | T-03, T-07 | SEC-02, SEC-03 |
| Niezmienność | bucket `feniks-pgbackrest` tworzony z wersjonowaniem i Object Lock (domyślna retencja GOVERNANCE, 7 dni) — zakłada go [`storage/create-bucket.sh`](../storage/create-bucket.sh); obejście blokady tylko kontem break-glass | T-03 | SEC-02 |
| Retencja pod Object Lock | `expire` wykonuje pgBackRest w `backup-scheduler` po każdej udanej kopii (`expire-auto=y`, `repo1-retention-full=3`) kluczem `pgbr-writer-edge`; w buckecie z wersjonowaniem i Object Lock tworzy tylko znaczniki usunięcia — zablokowanych wersji nie usunie żaden klucz pgBackRest (osobna usługa `backup-maint` z kluczem `pgbr-maint` — Won't, ADR-012; [dokument 06](06-backup-i-dr.md), rozdział 5) | T-03 | SEC-02 |
| Szyfrowanie po stronie klienta | `repo1-cipher-type=aes-256-cbc`; dane są szyfrowane, zanim opuszczą Edge; pgBackRest ≥ 2.60 (wydanie 2.59.3 poprawiło generowanie podkluczy i soli szyfrowania) | T-04, T-06 | SEC-10 |
| Depozyt klucza | hasło szyfrowania (≥ 40 losowych znaków) w `secrets/`, w menedżerze haseł zespołu oraz jako zapieczętowana kopia offline u Lidera | T-17 | DR-03 (odtworzenie z kluczem z depozytu) |
| Integralność | sumy kontrolne stron, `pgbackrest verify`, codzienny test odtworzenia z `pg_amcheck` i walidacją danych | T-13 | DR-06, SEC-05 |
| Izolacja API wewnętrznych magazynu | SeaweedFS: filer, master i wolumeny nasłuchują wyłącznie na 127.0.0.1; na zewnątrz tylko brama S3 przez HTTPS; Iceberg i Lance wyłączone (ADR-011) | T-22 | SEC-12: konfiguracja — [`tests/infra/test_sec12_magazyn.py`](../tests/infra/test_sec12_magazyn.py) (CI), działające środowisko — `tests/infra/check-env.sh` (G1–G3) |

**Uprawnienia w magazynie — wynik PoC-2 (23.11.2026).** SeaweedFS 4.54 nie pozwala wyrazić w uprawnieniach klucza osobnego zakazu usuwania (akcja `Write` obejmuje usuwanie), ale Object Lock i wersjonowanie działają zgodnie z założeniem: klucz zapisu (`Read`, `Write`, `List` na bucket) nie usuwa zablokowanych wersji i nie skraca retencji, także z nagłówkiem `x-amz-bypass-governance-retention`; usunięcie bez wersji tworzy tylko znacznik usunięcia; blokadę obchodzi wyłącznie tożsamość z akcją `Admin` (break-glass). Ten sam PoC wykazał jednak, że blokadę egzekwuje tylko brama S3 — wewnętrzne API filera pozwala usunąć zablokowane wersje bez uwierzytelnienia, jeśli jest osiągalne z sieci (zagrożenie T-22). Dlatego izolacja API wewnętrznych jest obowiązkowym elementem ochrony kopii (wiersz wyżej).

**Port gRPC bramy S3 (ustalenie 09.12.2026, US-54).** Poza bramą S3 (8333, HTTPS) na adresie `-s3.ip.bind` nasłuchuje też jej port gRPC — `-s3.port` + 10000, czyli 18333; SeaweedFS 4.54 nie pozwala go wyłączyć ani związać z innym adresem. W jednorazowym kontenerze z flagami z `docker-compose.yml` port był osiągalny z innego kontenera, a porty 8888, 9333, 8080, 18888, 19333 i 18080 — nie; zwykłe HTTP na 8333 brama odrzuca. Według kodu źródłowego SeaweedFS 4.54 (`weed/s3api/s3api_server_grpc.go`, `s3api_internal_lifecycle.go`) port obsługuje pamięć podręczną tożsamości (IamCache) i wewnętrzne usuwanie obiektów przez reguły cyklu życia (z kontrolą Object Lock), a każda metoda sprawdza `checkAdminAuth` — bez klucza podpisu w `security.toml` przyjmuje tylko klientów lokalnych (gniazdo uniksowe, loopback, własne adresy serwera); tego nie sprawdzaliśmy w praktyce. Port jest osiągalny z sieci magazynu — N06 (`db-replica`, `vpn-link`) i N09; z Edge nie, bo `vpn-link` prowadzi do magazynu tylko na port 8333. {{decyzja Security: akceptacja ryzyka z wpisem w ADR-011 albo zabezpieczenie gRPC (np. mTLS w `security.toml`)}}

## 6. Zarządzanie sekretami

Zasady:

- Sekrety trafiają do kontenerów wyłącznie jako pliki w `/run/secrets/` (mechanizm `secrets:` w Compose) — nie jako zmienne środowiskowe, które widać w `docker inspect`.
- `make init` ([`scripts/init-secrets.sh`](../scripts/init-secrets.sh)) generuje losowe sekrety (hasła — 64 znaki szesnastkowe) i certyfikaty; tworzy tylko brakujące pliki, istniejących nie nadpisuje. Katalog sekretów ma prawa 0700, pliki 0600 — poza plikami, które w kontenerach czytają procesy działające jako użytkownik inny niż root (np. usługa zamówień, uid 10001; HAProxy, uid 99): te mają 0644, bo Compose montuje sekret z pliku z uprawnieniami z hosta i na Linuksie plik 0600 byłby dla nich nieczytelny; przed innymi użytkownikami hosta chroni je katalog 0700. Pliki 0644 i ich czytelników wymienia komentarz przy zmiennej `PUBLIC` w skrypcie. Katalog `secrets/` i nazwy plików sekretów są w `.gitignore`; zamiast katalogu `secrets.example/` listę oczekiwanych plików podaje sekcja `secrets:` w `docker-compose.yml`.
- gitleaks działa jako hook pre-commit ([`.pre-commit-config.yaml`](../.pre-commit-config.yaml), ta sama wersja co w CI; instalacja: `pre-commit install`) i zadanie CI; test SEC-06 ([`tests/security/test_sec06_gitleaks.py`](../tests/security/test_sec06_gitleaks.py), w CI) sprawdza, że fałszywy sekret zostaje zablokowany w obu trybach, a plik bez sekretów przechodzi.
- Rotacja: `make rotate-secrets` (hasła bazy przez `ALTER ROLE`, nowe klucze S3 i unieważnienie starych, restart usług) — co sprint oraz po każdym incydencie lub podejrzeniu ujawnienia.

| Sekret | Używa | Przechowywanie | Rotacja |
|---|---|---|---|
| hasło `postgres` | bazy (tylko gniazdo lokalne) | Docker secret | na żądanie |
| hasło `app_rw` | aplikacje | Docker secret | co sprint |
| hasło `replicator` | `db-replica` | Docker secret | co sprint |
| hasło `monitoring` | exportery bazy | Docker secret | co sprint |
| hasło `dr_operator` | skrypt failover na hoście | `secrets/`, menedżer haseł zespołu | co sprint |
| klucze `pgbr-writer-edge`, `pgbr-writer-dr` | pgBackRest w Edge i w DR | Docker secret | co sprint |
| klucz `pgbr-reader` | replika, weryfikator, skrypt restore | Docker secret | co sprint |
| poświadczenie break-glass magazynu | wyłącznie konfiguracja i awarie | poza środowiskiem: menedżer haseł + koperta | po każdym użyciu |
| hasło szyfrowania kopii | pgBackRest | Docker secret + depozyt | bez rotacji w trakcie projektu (zmiana wymaga nowego repozytorium kopii) |
| klucz prywatny lokalnego CA | wyłącznie skrypt PKI | offline, poza repozytorium i kontenerami | raz na projekt |
| klucze prywatne certyfikatów usług | poszczególne usługi | Docker secret | co 90 dni lub po wycieku |
| klucze API klientów | `loadgen`, `rpo-probe` | Docker secret (w bazie tylko skróty) | co sprint |
| hasło administratora Grafany | `grafana` | Docker secret | co sprint |

**Gdzie są elementy (stan 09.12.2026).**

| Element | Pliki | Stan |
|---|---|---|
| sekrety, lokalne CA i certyfikaty usług (US-16, US-30) | `scripts/init-secrets.sh` (wywołuje go `make init`) → katalog `secrets/` lub `FENIKS_SECRETS_DIR`; klucz CA w `secrets/ca-private/` (Compose go nie montuje) | docelowe |
| tożsamości i uprawnienia S3 (US-21) | szablon `storage/s3-identities.json` → `secrets/s3_identities.json` (plik `-s3.config` bramy S3): `breakglass`, `pgbr-writer-edge`, `pgbr-writer-dr` (montowanie w `db-replica` — US-26), `pgbr-reader`; `pgbr-maint` — Won't (ADR-012) | docelowe |
| bucket z wersjonowaniem i Object Lock (US-21) | `storage/create-bucket.sh` (wywołuje go `make up` po starcie `object-storage`; także `tests/infra/lab/bootstrap.sh`) | docelowe |
| role PostgreSQL (US-29) | `db/init/10-roles.sh` | docelowe |
| blokada sekretów (US-30) | `.gitignore`, `.pre-commit-config.yaml`, zadanie CI „Sekrety (gitleaks)”, test SEC-06 | docelowe |
| izolacja API magazynu (US-54) | flagi `object-storage` w `docker-compose.yml`, test SEC-12 | docelowe |
| klucze API klientów (US-12) | `secrets/api_key_loadgen`, `secrets/api_key_rpo_probe`, `secrets/api_key_hashes` | docelowe: skróty wczytuje do tabeli `api_keys` `db/init/22-api-keys.sh` przy inicjalizacji bazy (US-12); pliki kluczy zamontuje Compose usługom `loadgen` i `rpo-probe`, gdy te powstaną |
| świeży komplet sekretów do testów | `tests/infra/make-test-secrets.sh` — czyści katalog, który sam utworzył, i wywołuje `scripts/init-secrets.sh` | tylko testy |
| oczekiwanie na stanzę i replikę po starcie | `tests/infra/lab/bootstrap.sh` — sprawdza role i slot, wywołuje `storage/create-bucket.sh`, czeka na `backup-scheduler` i streaming | tylko laboratorium |

Poświadczenie break-glass w laboratorium leży w katalogu sekretów (`breakglass_key`, `breakglass_secret`; żaden kontener poza magazynem — w `s3_identities.json` — go nie dostaje), a `storage/create-bucket.sh` używa go przy każdym wywołaniu: w SeaweedFS 4.54 tylko akcja `Admin` pozwala założyć bucket oraz odczytać i ustawić konfigurację Object Lock. Tabela wyżej przewiduje przechowywanie poza środowiskiem i rotację po każdym użyciu. {{decyzja Security: czy w laboratorium akceptujemy break-glass w katalogu sekretów i użycie przez `create-bucket.sh`, czy po założeniu bucketu przenosimy go poza środowisko (wtedy `scripts/init-secrets.sh` i `storage/create-bucket.sh` wymagają zmiany)}} Podobnie klucz prywatny CA: skrypt zostawia go w `secrets/ca-private/` (Compose go nie montuje, żaden kontener go nie dostaje), a tabela wyżej przewiduje przechowywanie offline. Skrypt działa bez tego klucza, dopóki nie musi wystawić certyfikatu (nowa usługa albo odnowienie). {{decyzja Security: czy klucz CA po `make init` przenosimy offline}} Rotacja sekretów (`make rotate-secrets`) jeszcze nie istnieje; ręcznie: usunąć plik sekretu (i plik pochodny — `s3_identities.json` albo `api_key_hashes` — jeśli skrypt o to prosi), uruchomić `scripts/init-secrets.sh` i zrestartować usługi, które go czytają; hasła ról bazy zapisuje baza przy inicjalizacji, więc nowe hasło wymaga też `ALTER ROLE` albo nowego wolumenu.

## 7. Ochrona transmisji i PKI

Lokalne CA i certyfikaty usług generuje [`scripts/init-secrets.sh`](../scripts/init-secrets.sh) (OpenSSL, klucze ECDSA P-256). Certyfikaty usług są ważne 90 dni, CA — 365 dni {{decyzja Security: okres ważności CA}}; alert AL-14 ostrzega 14 dni przed wygaśnięciem, a skrypt w tym samym progu wypisuje ostrzeżenie. Odnowienie: usunąć certyfikat (`secrets/pki/<usługa>.crt`) i uruchomić skrypt ponownie — powstaje nowy certyfikat dla tego samego klucza; potem restart usługi.

| Usługa | Certyfikat (SAN) | Ustawienia serwera | Weryfikacja po stronie klienta |
|---|---|---|---|
| `gateway` (frontend) | `gateway`, `localhost`, `feniks.test`, IP `127.0.0.1` | TLS ≥ 1.2, preferowany 1.3, HSTS | klienci ufają lokalnemu CA |
| `app-primary` | `app-primary` | TLS w Uvicorn (bez mTLS — Won't, ADR-012) | brama: `verify required` z plikiem CA |
| `app-standby` | `app-standby` | jak wyżej | jak wyżej |
| `db-primary` | `db-primary`, `edge-db.vpn` | `ssl = on`, TLS ≥ 1.2, w `pg_hba` tylko `hostssl` | `sslmode=verify-full` (aplikacja, replika, exporter) |
| `db-replica` | `db-replica` | jak wyżej | `sslmode=verify-full` |
| `object-storage` | `object-storage`, `dr-s3.vpn` | S3 wyłącznie przez HTTPS | pgBackRest `repo1-s3-verify-tls=y` z plikiem CA |
| Grafana, Mailpit, Locust | — | dostęp wyłącznie z 127.0.0.1 hosta | — |

## 8. Segmentacja sieci

Sieci N01–N13, przepływy F01–F17 i granice TB1–TB7 opisuje [dokument 03](03-architektura.md). Reguły wynikające z segmentacji:

- aplikacje nie mają ścieżki do magazynu kopii ani do tunelu WAN (SEC-03);
- Edge i DR łączą się wyłącznie przez proxy `vpn-link` (replikacja i kopie); brama łączy się z każdym ośrodkiem bezpośrednio (`inet-link` — Won't, ADR-012);
- z sieci klienta dostępny jest wyłącznie port 443 bramy (SEC-08);
- wszystkie sieci poza N01, N12 i N13 są `internal: true` — kontenery nie mają dostępu do Internetu.

## 9. Hardening kontenerów i łańcuch dostaw

| Poziom | Kontrola |
|---|---|
| Must | porty publikowane wyłącznie na 127.0.0.1 (brama 8443, Grafana 3000, Mailpit 8025, Locust 8089, API Toxiproxy `vpn-link` 8475) |
| Must | żaden kontener nie ma `privileged: true` ani zamontowanego `docker.sock`; agenty logów korzystają z `socket-proxy` tylko do odczytu |
| Must | wszystkie hasła domyślne zmienione, brak dostępu anonimowego (Grafana, magazyn S3) |
| Should | kontenery jako użytkownik nieuprzywilejowany, `read_only: true` z `tmpfs` na katalogi robocze, `cap_drop: [ALL]` (wyjątki uzasadnione w ADR), `no-new-privileges:true` |
| Should | limity pamięci i CPU dla każdej usługi |
| Should | obrazy przypięte do digestu, minimalne obrazy bazowe, skan Trivy lub Grype w CI z blokadą podatności krytycznych |
| Should | akcje GitHub przypięte do pełnego SHA commita, `permissions: contents: read`, brak sekretów w CI |
| Could | TLS dla telemetrii (mTLS między bramą a ośrodkami — Won't, ADR-012) |

## 10. Logowanie i audyt

| Źródło | Zdarzenia | Miejsce | Retencja (lab) |
|---|---|---|---|
| `gateway` | żądania (bez kluczy API), zmiany stanu serwerów UP/DOWN/MAINT | stdout → Alloy → Loki | 7 dni |
| aplikacje | żądania (metoda, ścieżka, status, czas, identyfikator klienta), błędy, odmowy 401/403 | Loki | 7 dni |
| PostgreSQL | `log_connections`, `log_disconnections`, `log_statement = 'mod'` (audyt zmian danych, potrzebny do wyznaczenia punktu odtworzenia), `log_min_duration_statement = 500ms`, błędy archiwizacji | Loki | 7 dni |
| pgBackRest | wyniki kopii, archive-push, verify, restore | Loki + metryki | 7 dni |
| SeaweedFS | żądania S3, odmowy dostępu | Loki | 7 dni |
| skrypty operatora | JSON: kto (użytkownik hosta), kiedy, co, parametry, wynik | Loki + `evidence/` | Loki 7 dni, `evidence/` trwale w Git |
| Alertmanager | alerty (firing, resolved) | Mailpit, Loki | 7 dni |
| CI | przebiegi zadań | GitHub Actions | zgodnie z GitHub |

- **Czas:** wszystkie kontenery korzystają z zegara hosta; znaczniki czasu w UTC (ISO 8601, milisekundy). Przed każdą serią testów DR sprawdzamy zgodność zegara (po uśpieniu laptopa maszyna wirtualna Dockera może się rozjechać). W produkcji każdy ośrodek synchronizuje czas przez NTP.
- **Ochrona logów:** Loki jest dostępne tylko w sieci zarządzania i przez Grafanę z rolami. Dowody z testów eksportujemy do `evidence/` z sumami SHA-256, a commit w Git utrwala ich integralność.

## 11. Zasady bezpiecznych testów

- Testy wyłącznie na własnej, izolowanej infrastrukturze laboratoryjnej; żadnych działań wobec systemów publicznych.
- Wyłącznie dane syntetyczne; żadnych danych osobowych ani prawdziwych poświadczeń.
- Skrypty awarii sprawdzają, że działają w projekcie `feniks` i wyłącznie na kontenerach z etykietą `feniks.lab=true`.
- Endpointy wstrzykiwania awarii w aplikacji są aktywne tylko z flagą `FENIKS_LAB_FAULTS=1` i niedostępne przez bramę.
- Sekrety testowe są generowane lokalnie i nigdy nie opuszczają maszyny.

## 12. Mapowanie na wymagania bezpieczeństwa tematu 07

| Wymaganie z katalogu | Mechanizmy | Weryfikacja |
|---|---|---|
| Zasada najmniejszych uprawnień | rozdziały 2–4, 8 (SR-03, SR-09) | SEC-01, SEC-03, SEC-04 |
| Oddzielone poświadczenia backupu | rozdział 5 (SR-04, SR-05) | SEC-02 |
| Test integralności kopii | rozdział 5 (SR-07), weryfikator kopii | DR-06, SEC-05 |
| Scenariusz awarii kontrolowanej | rozdział 11, scenariusze S1–S7 | DR-01…DR-05 |
