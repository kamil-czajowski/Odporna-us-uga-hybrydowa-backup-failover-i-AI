# 05. Mechanizmy bezpieczeństwa, tożsamość i logowanie

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.1 · **Data:** 23.11.2026 · **Właściciel:** Security Engineer · **Status:** do przeglądu M2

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
| `pgbr-maint` (S3) | `backup-maint` | odczyt, lista, znaczniki usunięcia (retencja) | usunięcie zablokowanych wersji, obejście blokady |
| klucze API klientów | `loadgen`, `rpo-probe` | zakresy opisane w rozdziale 3 | wywołania spoza zakresu |
| certyfikat klienta bramy | `gateway` | połączenie z ośrodkami (mTLS — Should) | — |

## 3. Uwierzytelnianie i autoryzacja w usłudze zamówień

| Klient | Klucz API | Zakresy | Dostęp przez bramę |
|---|---|---|---|
| handlowcy i klienci B2B (`loadgen`) | `client-sales-*` | `orders:read`, `orders:write` | tak |
| raportowanie | `client-report-*` | `orders:read` | tak |
| sonda pomiarowa (`rpo-probe`) | `probe-*` | `probe:write` | tak |
| laboratoryjne wstrzykiwanie awarii | `lab-admin` | `lab:admin` | **nie** — brama blokuje `/lab/*`, a endpoint działa tylko z flagą `FENIKS_LAB_FAULTS=1` |

- Klucze mają 256 bitów entropii; w tabeli `api_clients` przechowujemy tylko skrót SHA-256 i zakresy. Przy tak losowych kluczach zwykły SHA-256 wystarcza; porównanie odbywa się w czasie stałym.
- Brak klucza lub zły klucz → `401`; poprawny klucz bez zakresu → `403`. Każda odmowa jest logowana z identyfikatorem klienta (nigdy z samym kluczem).
- API nie udostępnia usuwania zamówień — anulowanie jest zmianą statusu. Ogranicza to skutki przejęcia klucza lub błędu (T-10).
- Brama: limity żądań na klucz API (stick-table, próg dobrany do profilu z testu PERF-01), blokada ścieżek `/metrics`, `/lab/*` i `/docs` z zewnątrz, maskowanie nagłówka `X-API-Key` w logach.

## 4. Role i dostęp do bazy danych

Szkic skryptu ról (`db/init/10-roles.sql`; skrypt inicjujący przekazuje hasła z Docker secrets jako zmienne psql):

```sql
CREATE ROLE app_rw LOGIN PASSWORD :'app_rw_password';
GRANT CONNECT ON DATABASE orders TO app_rw;
GRANT USAGE ON SCHEMA public TO app_rw;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO app_rw;  -- bez DELETE, TRUNCATE i DDL
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO app_rw;
REVOKE INSERT, UPDATE ON api_clients FROM app_rw;                       -- klucze zarządzane skryptem administracyjnym

CREATE ROLE replicator LOGIN REPLICATION PASSWORD :'replicator_password';

CREATE ROLE monitoring LOGIN PASSWORD :'monitoring_password';
GRANT pg_monitor TO monitoring;

CREATE ROLE dr_operator LOGIN PASSWORD :'dr_operator_password';
GRANT EXECUTE ON FUNCTION pg_promote(boolean, integer) TO dr_operator;   -- wyłącznie promocja repliki
```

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

## 5. Ochrona kopii zapasowych

| Mechanizm | Realizacja | Zagrożenie | Test |
|---|---|---|---|
| Oddzielone poświadczenia | osobne klucze zapisu, odczytu, utrzymania i break-glass (rozdział 2); aplikacje bez kluczy i bez ścieżki sieciowej do magazynu | T-03, T-07 | SEC-02, SEC-03 |
| Niezmienność | bucket `feniks-pgbackrest` tworzony z wersjonowaniem i Object Lock (domyślna retencja GOVERNANCE, 7 dni); obejście blokady tylko kontem break-glass | T-03 | SEC-02 |
| Retencja poza Edge | w Edge `expire-auto=n` — klucz zapisu nie usuwa; retencję (`repo1-retention-full=3`) wykonuje `backup-maint` w strefie kopii | T-03 | SEC-02 |
| Szyfrowanie po stronie klienta | `repo1-cipher-type=aes-256-cbc`; dane są szyfrowane, zanim opuszczą Edge; pgBackRest ≥ 2.60 (wydanie 2.59.3 poprawiło generowanie podkluczy i soli szyfrowania) | T-04, T-06 | SEC-10 |
| Depozyt klucza | hasło szyfrowania (≥ 40 losowych znaków) w `secrets/`, w menedżerze haseł zespołu oraz jako zapieczętowana kopia offline u Lidera | T-17 | DR-03 (odtworzenie z kluczem z depozytu) |
| Integralność | sumy kontrolne stron, `pgbackrest verify`, codzienny test odtworzenia z `pg_amcheck` i walidacją danych | T-13 | DR-06, SEC-05 |
| Izolacja API wewnętrznych magazynu | SeaweedFS: filer, master i wolumeny nasłuchują wyłącznie na 127.0.0.1; na zewnątrz tylko brama S3 przez HTTPS; Iceberg i Lance wyłączone (ADR-011) | T-22 | SEC-12 |

**Uprawnienia w magazynie — wynik PoC-2 (23.11.2026).** SeaweedFS 4.54 nie pozwala wyrazić w uprawnieniach klucza osobnego zakazu usuwania (akcja `Write` obejmuje usuwanie), ale Object Lock i wersjonowanie działają zgodnie z założeniem: klucz zapisu (`Read`, `Write`, `List` na bucket) nie usuwa zablokowanych wersji i nie skraca retencji, także z nagłówkiem `x-amz-bypass-governance-retention`; usunięcie bez wersji tworzy tylko znacznik usunięcia; blokadę obchodzi wyłącznie tożsamość z akcją `Admin` (break-glass). Ten sam PoC wykazał jednak, że blokadę egzekwuje tylko brama S3 — wewnętrzne API filera pozwala usunąć zablokowane wersje bez uwierzytelnienia, jeśli jest osiągalne z sieci (zagrożenie T-22). Dlatego izolacja API wewnętrznych jest obowiązkowym elementem ochrony kopii (wiersz wyżej).

## 6. Zarządzanie sekretami

Zasady:

- Sekrety trafiają do kontenerów wyłącznie jako pliki w `/run/secrets/` (mechanizm `secrets:` w Compose) — nie jako zmienne środowiskowe, które widać w `docker inspect`.
- `make init` generuje losowe sekrety (≥ 32 znaki) i certyfikaty; pliki mają uprawnienia 600. Katalog `secrets/` jest w `.gitignore`, w repozytorium jest tylko `secrets.example/` z nazwami plików.
- gitleaks działa jako hook pre-commit i zadanie CI; test SEC-06 sprawdza, że fałszywy sekret zostaje zablokowany.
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
| klucz `pgbr-maint` | `backup-maint` | Docker secret | co sprint |
| poświadczenie break-glass magazynu | wyłącznie konfiguracja i awarie | poza środowiskiem: menedżer haseł + koperta | po każdym użyciu |
| hasło szyfrowania kopii | pgBackRest | Docker secret + depozyt | bez rotacji w trakcie projektu (zmiana wymaga nowego repozytorium kopii) |
| klucz prywatny lokalnego CA | wyłącznie skrypt PKI | offline, poza repozytorium i kontenerami | raz na projekt |
| klucze prywatne certyfikatów usług | poszczególne usługi | Docker secret | co 90 dni lub po wycieku |
| klucze API klientów | `loadgen`, `rpo-probe` | Docker secret (w bazie tylko skróty) | co sprint |
| hasło administratora Grafany | `grafana` | Docker secret | co sprint |

## 7. Ochrona transmisji i PKI

Lokalne CA generuje skrypt `scripts/pki/` (OpenSSL lub step CLI). Certyfikaty usług są ważne 90 dni; alert AL-14 ostrzega 14 dni przed wygaśnięciem.

| Usługa | Certyfikat (SAN) | Ustawienia serwera | Weryfikacja po stronie klienta |
|---|---|---|---|
| `gateway` (frontend) | `localhost`, `feniks.test` | TLS ≥ 1.2, preferowany 1.3, HSTS | klienci ufają lokalnemu CA |
| `app-primary` | `app-primary`, `edge-app.inet` | TLS w Uvicorn; mTLS — wymagany certyfikat klienta bramy (Should) | brama: `verify required` z plikiem CA |
| `app-standby` | `app-standby` | jak wyżej | jak wyżej |
| `db-primary` | `db-primary`, `edge-db.vpn` | `ssl = on`, TLS ≥ 1.2, w `pg_hba` tylko `hostssl` | `sslmode=verify-full` (aplikacja, replika, exporter) |
| `db-replica` | `db-replica` | jak wyżej | `sslmode=verify-full` |
| `object-storage` | `object-storage`, `dr-s3.vpn` | S3 wyłącznie przez HTTPS | pgBackRest `repo1-s3-verify-tls=y` z plikiem CA |
| Grafana, Mailpit, Locust | — | dostęp wyłącznie z 127.0.0.1 hosta | — |

## 8. Segmentacja sieci

Sieci N01–N13, przepływy F01–F17 i granice TB1–TB7 opisuje [dokument 03](03-architektura.md). Reguły wynikające z segmentacji:

- aplikacje nie mają ścieżki do magazynu kopii ani do tunelu WAN (SEC-03);
- Edge i DR łączą się wyłącznie przez proxy `vpn-link` (replikacja i kopie) i `inet-link` (ruch użytkowników);
- z sieci klienta dostępny jest wyłącznie port 443 bramy (SEC-08);
- wszystkie sieci poza N01, N12 i N13 są `internal: true` — kontenery nie mają dostępu do Internetu.

## 9. Hardening kontenerów i łańcuch dostaw

| Poziom | Kontrola |
|---|---|
| Must | porty publikowane wyłącznie na 127.0.0.1 (brama 8443, Grafana 3000, Mailpit 8025, Locust 8089, API Toxiproxy 8474/8475) |
| Must | żaden kontener nie ma `privileged: true` ani zamontowanego `docker.sock`; agenty logów korzystają z `socket-proxy` tylko do odczytu |
| Must | wszystkie hasła domyślne zmienione, brak dostępu anonimowego (Grafana, magazyn S3) |
| Should | kontenery jako użytkownik nieuprzywilejowany, `read_only: true` z `tmpfs` na katalogi robocze, `cap_drop: [ALL]` (wyjątki uzasadnione w ADR), `no-new-privileges:true` |
| Should | limity pamięci i CPU dla każdej usługi |
| Should | obrazy przypięte do digestu, minimalne obrazy bazowe, skan Trivy lub Grype w CI z blokadą podatności krytycznych |
| Should | akcje GitHub przypięte do pełnego SHA commita, `permissions: contents: read`, brak sekretów w CI |
| Could | mTLS między bramą a ośrodkami, TLS dla telemetrii |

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
