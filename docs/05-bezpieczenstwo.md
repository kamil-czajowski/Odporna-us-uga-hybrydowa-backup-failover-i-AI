# 05. Mechanizmy bezpieczeństwa, tożsamość i logowanie

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Security Engineer · **Status:** wersja końcowa (M7), zgodna z przeglądem konfiguracji US-33 ([dokument 15](15-przeglad-konfiguracji.md)); ryzyka przyjęte opisuje [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium)

> **Zakres:** opis dotyczy tego, co działa w repozytorium. Zabezpieczenia z poziomu Should, których nie wdrożono (hardening kontenerów, skan obrazów, wymuszanie zakresów kluczy API, centralne logi, depozyt klucza sprawdzony testem DR-03), są oznaczone w tekście; elementy Won't określa [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2).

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
| Operator | członkowie zespołu | uruchamianie skryptów failover/restore/chaos na hoście | konto na hoście; nazwa operatora trafia do logu każdej operacji |
| Administrator Grafany | członkowie zespołu, osoba prowadząca pokaz | jedyne konto Grafany; dashboard i reguły pochodzą z kodu | losowe hasło z Docker secret |
| Break-glass magazynu kopii | Security Engineer (w zastępstwie Lider) | pełne prawa w magazynie S3, w tym obejście blokady GOVERNANCE | w laboratorium klucz w katalogu sekretów, używany przez `storage/create-bucket.sh` (ryzyko R-2 w ADR-013); w produkcji poza środowiskiem, z rotacją po każdym użyciu |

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
| klucze API klientów | `loadgen`, `rpo-probe` | wywołania API zamówień; zakresy są zapisane, ale nie wymuszane (rozdział 3) | usuwanie zamówień, ścieżki zablokowane na bramie |

Osobnych kont Editor i Viewer w Grafanie nie zakładamy: środowisko działa na jednym laptopie, a Grafana jest dostępna tylko z 127.0.0.1. W produkcji potrzebne byłoby logowanie przez dostawcę tożsamości firmy i podział ról.

## 3. Uwierzytelnianie i autoryzacja w usłudze zamówień

| Klient | Sekret z kluczem | Zakresy zapisane w bazie | Dostęp przez bramę |
|---|---|---|---|
| ruch klientów (`loadgen`) | `api_key_loadgen` | `orders:read`, `orders:write` | tak |
| sonda pomiarowa (`rpo-probe`) | `api_key_rpo_probe` | `probe:write` | tak |

Zakresów usługa jeszcze nie wymusza: każdy ważny klucz ma dostęp do wszystkich endpointów API (US-60, Should — niezrealizowane). Endpointów `/lab/*` i flagi `FENIKS_LAB_FAULTS` z pierwszego planu nie ma — awarie wstrzykuje się wyłącznie z hosta (`chaos/`, US-14 — Won't).

- Klucze mają 256 bitów entropii; w tabeli `api_keys` (US-12, [`db/init/21-api-keys.sql`](../db/init/21-api-keys.sql)) przechowujemy tylko skrót SHA-256 klucza, nazwę klienta, zakresy i datę unieważnienia (`revoked_at`). Przy tak losowych kluczach zwykły SHA-256 wystarcza. Usługa zamówień liczy skrót klucza z nagłówka `X-API-Key` i szuka go wśród kluczy nieunieważnionych — porównywane są skróty, nie klucze, więc czas odpowiedzi mógłby zdradzić najwyżej fragment skrótu, z którego klucza nie da się odtworzyć ([`app/feniks_app/security.py`](../app/feniks_app/security.py)). Klucze `loadgen` i `rpo-probe` (64 małe znaki szesnastkowe) oraz plik skrótów `api_key_hashes` (wiersz `<klient> <SHA-256 klucza> <zakresy po przecinku>`) generuje `scripts/init-secrets.sh` (rozdział 6). Tabelę wypełnia przy inicjalizacji bazy głównej [`db/init/22-api-keys.sh`](../db/init/22-api-keys.sh) z sekretu `api_key_hashes`, zamontowanego tylko w `db-primary`; replika dostaje tabelę przez replikację. Unieważnienie klucza (`revoked_at`) działa od następnego żądania.
- Brak klucza, zły albo unieważniony klucz → `401` z nagłówkiem `WWW-Authenticate: ApiKey` (US-12). Odpowiedź `403` dla klucza bez zakresu nie jest zrealizowana (US-60); log dostępu zapisuje nazwę klienta i deklarowany zakres, nigdy sam klucz.
- API nie udostępnia usuwania zamówień — anulowanie jest zmianą statusu. Ogranicza to skutki przejęcia klucza lub błędu (T-10).
- Brama: limit 200 żądań w 10 s na klucz API (stick-table, powyżej — `429`), ścieżki `/metrics`, `/lab`, `/docs` i `/redoc` zwracają z zewnątrz `404` (dostępny zostaje `/openapi.json` — opis API dla klientów, bez danych), a nagłówek `X-API-Key` nie trafia do logów (format `httplog` nie zapisuje nagłówków, a tablica limitów przechowuje skrót klucza).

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

Reguły dostępu z [`db/config/pg_hba-edge.conf`](../db/config/pg_hba-edge.conf) (bez komentarzy):

```text
# TYPE    DATABASE     USER         ADDRESS          METHOD
local     all          postgres                      peer
hostssl   postgres     healthcheck  127.0.0.1/32     scram-sha-256
hostssl   replication  replicator   10.207.5.10/32   scram-sha-256   # adres vpn-link w N05
hostssl   orders       app_rw       10.207.4.0/24    scram-sha-256   # net-edge-data
hostssl   postgres     monitoring   10.207.4.0/24    scram-sha-256
```

Połączenie, które nie pasuje do żadnej reguły (inna sieć, inna baza, bez TLS), PostgreSQL odrzuca — osobne wiersze `reject` nie są potrzebne. Roli `healthcheck` celowo nie ma: ten wiersz pozwala sprawdzić stan serwera (`pg_isready`), a zalogować się nim nie da. Plik repliki, [`pg_hba-dr.conf`](../db/config/pg_hba-dr.conf), ma te same reguły dla sieci `net-dr-data`, bez replikacji, za to z regułą `hostssl postgres dr_operator 10.207.8.0/24`: skrypt przełączenia łączy się z `sslmode=verify-full` i może tylko promować replikę. Zgodność reguł z tym opisem sprawdza `make audit`, a próby obejścia — test SEC-04.

Ustawienia serwera: `ssl = on`, `ssl_min_protocol_version = 'TLSv1.2'`, `password_encryption = scram-sha-256`, sumy kontrolne stron danych włączone przy inicjalizacji klastra.

Wyjątki od domyślnych uprawnień ustawiają skrypty, które tworzą tabele: na `api_keys` ([`db/init/21-api-keys.sql`](../db/init/21-api-keys.sql), US-12) `app_rw` ma tylko `SELECT` — skróty kluczy wczytuje przy inicjalizacji `db/init/22-api-keys.sh`; z tabeli `seed_info` (złota suma danych startowych, US-13) uprawnienia innych ról niż właściciel są odebrane.

## 5. Ochrona kopii zapasowych

| Mechanizm | Realizacja | Zagrożenie | Test |
|---|---|---|---|
| Oddzielone poświadczenia | osobne klucze zapisu, odczytu i break-glass (rozdział 2); aplikacje bez kluczy i bez ścieżki sieciowej do magazynu | T-03, T-07 | SEC-02, SEC-03, `make audit` (macierz sekretów) |
| Niezmienność | bucket `feniks-pgbackrest` tworzony z wersjonowaniem i Object Lock (domyślna retencja GOVERNANCE, 7 dni) — zakłada go [`storage/create-bucket.sh`](../storage/create-bucket.sh); obejście blokady tylko kontem break-glass. Klucz zapisu może ukryć kopie, ale nie zniszczy starszych wersji: bazę da się z nich odtworzyć ([dokument 06, rozdział 5](06-backup-i-dr.md#5-kopie-zapasowe)) | T-03 | SEC-02, [`kopia_po_ataku.py`](../tests/security/kopia_po_ataku.py) |
| Retencja pod Object Lock | `expire` wykonuje pgBackRest w `backup-scheduler` po każdej udanej kopii (`expire-auto=y`, `repo1-retention-full=3`) kluczem `pgbr-writer-edge`; w buckecie z wersjonowaniem i Object Lock tworzy tylko znaczniki usunięcia — zablokowanych wersji nie usunie żaden klucz pgBackRest (osobna usługa `backup-maint` z kluczem `pgbr-maint` — Won't, ADR-012; [dokument 06](06-backup-i-dr.md), rozdział 5) | T-03 | SEC-02 |
| Szyfrowanie po stronie klienta | `repo1-cipher-type=aes-256-cbc`; dane są szyfrowane, zanim opuszczą Edge; pgBackRest ≥ 2.60 (wydanie 2.59.3 poprawiło generowanie podkluczy i soli szyfrowania) | T-04, T-06 | SEC-10 |
| Depozyt klucza | hasło szyfrowania (64 losowe znaki) leży w `secrets/`; bez niego kopii nie da się odczytać, więc jego kopię trzeba przechowywać poza hostem. To zalecenie, nie wdrożony mechanizm: dowodu depozytu nie ma, a odtworzenie z kluczem z depozytu (DR-03) nie zostało wykonane | T-17 | DR-03 — niewykonany (US-62) |
| Integralność | sumy kontrolne stron, `pgbackrest verify` i test odtworzenia z `pg_amcheck` i złotą sumą na żądanie (`make verify`, RB-05); wynik i wiek testu widać na D1. Codziennego testu nie ma (US-63) | T-13 | RB-05 |
| Izolacja API wewnętrznych magazynu | SeaweedFS: filer, master i wolumeny nasłuchują wyłącznie na 127.0.0.1; na zewnątrz tylko brama S3 przez HTTPS; Iceberg i Lance wyłączone (ADR-011) | T-22 | SEC-12: konfiguracja — [`tests/infra/test_sec12_magazyn.py`](../tests/infra/test_sec12_magazyn.py) (CI), działające środowisko — `tests/infra/check-env.sh` (G1–G3) |

**Uprawnienia w magazynie — wynik PoC-2 (23.11.2026).** SeaweedFS 4.54 nie pozwala wyrazić w uprawnieniach klucza osobnego zakazu usuwania (akcja `Write` obejmuje usuwanie), ale Object Lock i wersjonowanie działają zgodnie z założeniem: klucz zapisu (`Read`, `Write`, `List` na bucket) nie usuwa zablokowanych wersji i nie skraca retencji, także z nagłówkiem `x-amz-bypass-governance-retention`; usunięcie bez wersji tworzy tylko znacznik usunięcia; blokadę obchodzi wyłącznie tożsamość z akcją `Admin` (break-glass). Ten sam PoC wykazał jednak, że blokadę egzekwuje tylko brama S3 — wewnętrzne API filera pozwala usunąć zablokowane wersje bez uwierzytelnienia, jeśli jest osiągalne z sieci (zagrożenie T-22). Dlatego izolacja API wewnętrznych jest obowiązkowym elementem ochrony kopii (wiersz wyżej).

**Port gRPC bramy S3 (ustalenie 09.12.2026, US-54).** Poza bramą S3 (8333, HTTPS) na adresie `-s3.ip.bind` nasłuchuje też jej port gRPC — `-s3.port` + 10000, czyli 18333; SeaweedFS 4.54 nie pozwala go wyłączyć ani związać z innym adresem. W jednorazowym kontenerze z flagami z `docker-compose.yml` port był osiągalny z innego kontenera, a porty 8888, 9333, 8080, 18888, 19333 i 18080 — nie; zwykłe HTTP na 8333 brama odrzuca. Według kodu źródłowego SeaweedFS 4.54 (`weed/s3api/s3api_server_grpc.go`, `s3api_internal_lifecycle.go`) port obsługuje pamięć podręczną tożsamości (IamCache) i wewnętrzne usuwanie obiektów przez reguły cyklu życia (z kontrolą Object Lock), a każda metoda sprawdza `checkAdminAuth` — bez klucza podpisu w `security.toml` przyjmuje tylko klientów lokalnych (gniazdo uniksowe, loopback, własne adresy serwera). **Sprawdzone na działającym środowisku 27.12.2026:** siedem wywołań administracyjnych z sieci magazynu kończy się kodem 16 (UNAUTHENTICATED), a to samo wywołanie z loopbacku kontenera przechodzi; kontrolę powtarza `make audit`. Port jest osiągalny z sieci magazynu — N06 (`db-replica`, `vpn-link`) i N09; z Edge nie, bo `vpn-link` prowadzi do magazynu tylko na port 8333. Ryzyko przyjęte w laboratorium: R-1 w [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium).

## 6. Zarządzanie sekretami

Zasady:

- Sekrety trafiają do kontenerów wyłącznie jako pliki w `/run/secrets/` (mechanizm `secrets:` w Compose) — nie jako zmienne środowiskowe, które widać w `docker inspect`.
- `make init` ([`scripts/init-secrets.sh`](../scripts/init-secrets.sh)) generuje losowe sekrety (hasła — 64 znaki szesnastkowe) i certyfikaty; tworzy tylko brakujące pliki, istniejących nie nadpisuje. Katalog sekretów ma prawa 0700, pliki 0600 — poza plikami, które w kontenerach czytają procesy działające jako użytkownik inny niż root (np. usługa zamówień, uid 10001; HAProxy, uid 99): te mają 0644, bo Compose montuje sekret z pliku z uprawnieniami z hosta i na Linuksie plik 0600 byłby dla nich nieczytelny; przed innymi użytkownikami hosta chroni je katalog 0700. Pliki 0644 i ich czytelników wymienia komentarz przy zmiennej `PUBLIC` w skrypcie. Katalog `secrets/` i nazwy plików sekretów są w `.gitignore`; zamiast katalogu `secrets.example/` listę oczekiwanych plików podaje sekcja `secrets:` w `docker-compose.yml`.
- gitleaks działa jako hook pre-commit ([`.pre-commit-config.yaml`](../.pre-commit-config.yaml), ta sama wersja co w CI; instalacja: `pre-commit install`) i zadanie CI; test SEC-06 ([`tests/security/test_sec06_gitleaks.py`](../tests/security/test_sec06_gitleaks.py), w CI) sprawdza, że fałszywy sekret zostaje zablokowany w obu trybach, a plik bez sekretów przechodzi.
- Rotacja jest ręczna (procedura pod tabelą); cel `make rotate-secrets` nie powstał (US-61, Should). Rotację wykonujemy po incydencie lub podejrzeniu ujawnienia; `make init` na nowej maszynie i tak tworzy własny komplet sekretów.

| Sekret | Używa | Przechowywanie | Rotacja |
|---|---|---|---|
| hasło `postgres` | bazy (tylko gniazdo lokalne) | Docker secret | po incydencie |
| hasło `app_rw` | aplikacje | Docker secret | po incydencie |
| hasło `replicator` | `db-replica` | Docker secret | po incydencie |
| hasło `monitoring` | exportery bazy | Docker secret | po incydencie |
| hasło `dr_operator` | skrypt failover na hoście | Docker secret w `db-primary` (nadanie hasła), plik na hoście | po incydencie |
| klucz `pgbr-writer-edge` | pgBackRest w Edge | Docker secret | po incydencie |
| klucz `pgbr-writer-dr` | pgBackRest w DR po promocji | plik na hoście; żaden działający kontener go nie dostaje | po incydencie |
| klucz `pgbr-reader` | replika, weryfikator, skrypt restore | Docker secret | po incydencie |
| poświadczenie break-glass magazynu | `storage/create-bucket.sh`, awarie | plik na hoście i `s3_identities.json` w magazynie (R-2) | po incydencie; w produkcji po każdym użyciu |
| hasło szyfrowania kopii | pgBackRest | Docker secret; kopia poza hostem — zalecenie | bez rotacji (zmiana wymaga nowego repozytorium kopii) |
| klucz prywatny lokalnego CA | wyłącznie skrypt PKI | `secrets/ca-private/`, poza repozytorium i kontenerami (R-3) | raz na projekt |
| klucze prywatne certyfikatów usług | poszczególne usługi | Docker secret | co 90 dni lub po wycieku |
| klucze API klientów | `loadgen` (na hoście), `rpo-probe` | plik i Docker secret; w bazie tylko skróty | po incydencie |
| hasło administratora Grafany | `grafana` | Docker secret | po incydencie |

**Gdzie są elementy.**

| Element | Pliki |
|---|---|
| sekrety, lokalne CA i certyfikaty usług (US-16, US-30) | `scripts/init-secrets.sh` (wywołuje go `make init`) → katalog `secrets/` lub `FENIKS_SECRETS_DIR`; klucz CA w `secrets/ca-private/` (Compose go nie montuje) |
| tożsamości i uprawnienia S3 (US-21) | szablon `storage/s3-identities.json` → `secrets/s3_identities.json` (plik `-s3.config` bramy S3): `breakglass`, `pgbr-writer-edge`, `pgbr-writer-dr` (użyty po promocji), `pgbr-reader`; `pgbr-maint` — Won't (ADR-012) |
| bucket z wersjonowaniem i Object Lock (US-21) | `storage/create-bucket.sh` (wywołuje go `make up` po starcie `object-storage`; także `tests/infra/lab/bootstrap.sh`) |
| role PostgreSQL (US-29) | `db/init/10-roles.sh` |
| blokada sekretów (US-30) | `.gitignore`, `.pre-commit-config.yaml`, zadanie CI „Sekrety (gitleaks)”, test SEC-06 |
| izolacja API magazynu (US-54) | flagi `object-storage` w `docker-compose.yml`, test SEC-12 |
| klucze API klientów (US-12) | `secrets/api_key_loadgen` (skrypty na hoście), `secrets/api_key_rpo_probe` (sekret usługi `rpo-probe`), `secrets/api_key_hashes` — skróty wczytuje do tabeli `api_keys` `db/init/22-api-keys.sh` przy inicjalizacji bazy |
| świeży komplet sekretów do testów | `tests/infra/make-test-secrets.sh` — czyści katalog, który sam utworzył, i wywołuje `scripts/init-secrets.sh` (tylko testy) |
| oczekiwanie na stanzę i replikę po starcie | `tests/infra/lab/bootstrap.sh` — sprawdza role i slot, wywołuje `storage/create-bucket.sh`, czeka na `backup-scheduler` i streaming (tylko laboratorium) |


Poświadczenie break-glass w laboratorium leży w katalogu sekretów (`breakglass_key`, `breakglass_secret`; żaden kontener poza magazynem — w `s3_identities.json` — go nie dostaje), a `storage/create-bucket.sh` używa go przy każdym wywołaniu: w SeaweedFS 4.54 tylko akcja `Admin` pozwala założyć bucket oraz odczytać i ustawić konfigurację Object Lock. Klucz prywatny CA zostaje w `secrets/ca-private/` (Compose go nie montuje) i jest potrzebny tylko do wystawienia lub odnowienia certyfikatu. Oba ryzyka są przyjęte w laboratorium — R-2 i R-3 w [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium), razem z opisem rozwiązania dla produkcji.

**Ręczna rotacja.** Usunąć plik sekretu (i plik pochodny — `s3_identities.json` albo `api_key_hashes` — jeśli skrypt o to prosi), uruchomić `scripts/init-secrets.sh` i zrestartować usługi, które go czytają. Hasła ról bazy zapisuje baza przy inicjalizacji, więc nowe hasło trzeba też ustawić w bazie. **Uwaga:** `log_statement = 'mod'` zapisuje w logu także `ALTER ROLE … PASSWORD`, więc hasło zmieniamy poleceniem `\password` w psql (wysyła gotowy skrót SCRAM) albo po `SET log_statement = 'none'` w tej samej sesji.

## 7. Ochrona transmisji i PKI

Lokalne CA i certyfikaty usług generuje [`scripts/init-secrets.sh`](../scripts/init-secrets.sh) (OpenSSL, klucze ECDSA P-256). Certyfikaty usług są ważne 90 dni, CA — 365 dni (R-4 w [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium)); skrypt ostrzega 14 dni przed wygaśnięciem, a terminy sprawdza też `make audit`. Alert AL-14 nie powstał (US-67, Should). Odnowienie: usunąć certyfikat (`secrets/pki/<usługa>.crt`) i uruchomić skrypt ponownie — powstaje nowy certyfikat dla tego samego klucza; potem restart usługi.

| Usługa | Certyfikat (SAN) | Ustawienia serwera | Weryfikacja po stronie klienta |
|---|---|---|---|
| `gateway` (frontend) | `gateway`, `localhost`, `feniks.test`, IP `127.0.0.1` | TLS ≥ 1.2, preferowany 1.3; bez portu HTTP. HSTS celowo nie ustawiamy: dla `localhost` przeglądarka przestałaby otwierać Grafanę pod `http://localhost:3000` | klienci ufają lokalnemu CA |
| `app-primary` | `app-primary` | TLS w Uvicorn (bez mTLS — Won't, ADR-012) | brama: `verify required` z plikiem CA |
| `app-standby` | `app-standby` | jak wyżej | jak wyżej |
| `db-primary` | `db-primary`, `edge-db.vpn` | `ssl = on`, TLS ≥ 1.2, w `pg_hba` tylko `hostssl` | `sslmode=verify-full` (aplikacja, replika, exporter) |
| `db-replica` | `db-replica` | jak wyżej | `sslmode=verify-full` |
| `object-storage` | `object-storage`, `dr-s3.vpn` | S3 wyłącznie przez HTTPS | pgBackRest `repo1-storage-verify-tls=y` z plikiem CA |
| Grafana | — | HTTP, dostęp wyłącznie z 127.0.0.1 hosta | — |
| telemetria (Alloy, exportery → Prometheus) | — | HTTP w sieciach `internal`; TLS — Won't (ADR-012) | — |

## 8. Segmentacja sieci

Sieci N01–N13, przepływy F01–F17 i granice TB1–TB7 opisuje [dokument 03](03-architektura.md). Reguły wynikające z segmentacji:

- aplikacje nie mają ścieżki do magazynu kopii ani do tunelu WAN — członkostwo w sieciach sprawdza `tests/infra/test_compose.py` (CI), a próby połączenia z obu kontenerów aplikacji — SEC-03 w `make test-sec`;
- Edge i DR łączą się wyłącznie przez proxy `vpn-link` (replikacja i kopie); brama łączy się z każdym ośrodkiem bezpośrednio (`inet-link` — Won't, ADR-012);
- z sieci klienta działa tylko port 443 bramy; port metryk 8404 odpowiada stamtąd `403`. Sondy `blackbox` i `rpo-probe` stoją w tej sieci, żeby mierzyć dostępność z perspektywy klienta, ale nasłuchują tylko w `net-mgmt` — tak samo agent `alloy`, podłączony do sieci danych obu ośrodków (usterka D-11, kontrola K-12);
- wszystkie sieci poza N01, N12 i N13 są `internal: true` — kontenery nie mają dostępu do Internetu.

## 9. Hardening kontenerów i łańcuch dostaw

| Poziom | Kontrola | Stan |
|---|---|---|
| Must | porty publikowane wyłącznie na 127.0.0.1 (brama 8443, Grafana 3000, API Toxiproxy `vpn-link` 8475) | działa |
| Must | żaden kontener nie ma `privileged: true`, dodatkowych uprawnień ani zamontowanego `docker.sock` (`socket-proxy` nie jest potrzebny, bo nie ma agenta logów) | działa |
| Must | wszystkie hasła domyślne zmienione, brak dostępu anonimowego (Grafana, magazyn S3) | działa |
| Should | limity pamięci i CPU dla każdej usługi | działa |
| Should | obrazy zewnętrzne i bazowe przypięte do digestu; akcje GitHub przypięte do pełnego SHA, `permissions: contents: read`, brak sekretów w CI | działa |
| Should | kontenery jako użytkownik nieuprzywilejowany, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges:true` | niewdrożone (US-31): obrazy zespołu i bazy działają bez roota, jako root działają 4 obrazy producentów — `alloy`, `blackbox`, `object-storage`, `vpn-link` |
| Should | skan obrazów (Trivy lub Grype) w CI z blokadą podatności krytycznych | niewdrożone (US-69) |
| Won't | TLS dla telemetrii, mTLS między bramą a ośrodkami | poza zakresem (ADR-012) |

Stan każdej kontroli sprawdza na działającym środowisku `make audit`.

## 10. Logowanie i audyt

| Źródło | Zdarzenia | Gdzie |
|---|---|---|
| `gateway` | żądania (bez kluczy API), zmiany stanu serwerów UP/DOWN/MAINT | log kontenera |
| aplikacje | żądania (metoda, ścieżka, status, czas, nazwa klienta), błędy, odmowy 401 | log kontenera |
| PostgreSQL | połączenia i rozłączenia, `log_statement = 'mod'` (ślad zmian danych, potrzebny do wyznaczenia punktu odtworzenia), zapytania dłuższe niż 500 ms, błędy archiwizacji; wartości parametrów ucięte do 48 znaków, więc skrót klucza API nie trafia do logu w całości | log kontenera |
| pgBackRest | wyniki kopii, archive-push, verify, restore | log kontenera; wiek kopii i wynik testu odtworzenia także jako metryki na D1 |
| skrypty operatora | kto (operator), kiedy, co, parametry, wynik (`timeline.jsonl`, `report.json`) | `evidence/` w Git, z sumami SHA-256 |
| alerty | stan i historia reguł AL-* | Prometheus (15 dni) i Grafana; testy DR eksportują `alerts.json` do `evidence/` |
| CI | przebiegi zadań | GitHub Actions |

- **Retencja:** logi kontenerów trzyma sterownik Dockera `json-file` — 3 pliki po 10 MB na usługę; `docker compose down` je usuwa. Testy DR i SEC zapisują potrzebne fragmenty w `evidence/`.
- **Czego nie ma:** centralnych logów (Loki — US-65, Should) i logu dostępu do S3. SeaweedFS 4.54 zapisuje żądania S3 tylko do zewnętrznego Fluentd, a odmowa (`403`) nie zostawia wiersza w logu kontenera. Próby naruszenia kopii widać więc w teście SEC-02 i po stronie klienta (pgBackRest), ale nie w magazynie — to częściowe odstępstwo od SR-10.
- **Czas:** wszystkie kontenery korzystają z zegara hosta; znaczniki czasu w UTC (ISO 8601, milisekundy). Przed każdą serią testów DR sprawdzamy zgodność zegara (po uśpieniu laptopa maszyna wirtualna Dockera może się rozjechać). W produkcji każdy ośrodek synchronizuje czas przez NTP.
- **Ochrona logów:** logi czyta osoba z dostępem do Dockera na hoście; sekretów w nich nie ma (sprawdza to `make audit`). Dowody w `evidence/` mają sumy SHA-256, a commit w Git utrwala ich integralność.

## 11. Zasady bezpiecznych testów

- Testy wyłącznie na własnej, izolowanej infrastrukturze laboratoryjnej; żadnych działań wobec systemów publicznych.
- Wyłącznie dane syntetyczne; żadnych danych osobowych ani prawdziwych poświadczeń.
- Skrypty awarii sprawdzają, że działają w projekcie `feniks` i wyłącznie na kontenerach z etykietą `feniks.lab=true`.
- Aplikacja nie ma endpointów do wstrzykiwania awarii; awarie wywołują wyłącznie skrypty na hoście.
- Sekrety testowe są generowane lokalnie i nigdy nie opuszczają maszyny.

## 12. Mapowanie na wymagania bezpieczeństwa tematu 07

| Wymaganie z katalogu | Mechanizmy | Weryfikacja |
|---|---|---|
| Zasada najmniejszych uprawnień | rozdziały 2–4, 8 (SR-03, SR-09) | SEC-01, SEC-04, FUN-03, `make audit` |
| Oddzielone poświadczenia backupu | rozdział 5 (SR-04, SR-05) | SEC-02, SEC-10, SEC-12 |
| Test integralności kopii | rozdział 5 (SR-07), `make verify` | RB-05, DR-02 |
| Scenariusz awarii kontrolowanej | rozdział 11, scenariusze S1, S5, S6, S7 | DR-01, DR-02, AI-02 |
