# Przegląd konfiguracji (US-33)

Wykonano 2026-12-27T15:34:50.711Z na działającym środowisku, commit `1006b52a29a28d9e09a2a66a73a71566a3eae821`: 20 zgodnych, 4 znanych odstępstw, 23 niezgodnych. Skrypt: `scripts/config_review.py` (`make audit`); omówienie: `docs/15-przeglad-konfiguracji.md`.

## Obrazy i wersje

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-01 | obrazy zewnętrzne przypięte do wersji i digestu | SR-12, NFR-07 | zgodne | 11 usług, 9 obrazów |
| K-02 | działające kontenery pochodzą z przypiętych obrazów | SR-12 | zgodne | digest obrazu = digest z Compose |
| K-03 | obrazy bazowe w Dockerfile przypięte do digestu | SR-12 | zgodne | 3 obrazy bazowe: ai/Dockerfile, app/Dockerfile, db/image/Dockerfile |

## Kontenery i porty

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-04 | żaden kontener nie jest uprzywilejowany i nie widzi docker.sock ani przestrzeni hosta | SR-03, T-20 | NIEZGODNE | obcy |
| K-05 | porty na hoście: tylko brama, Grafana i API łącza, tylko na 127.0.0.1 | SR-12, T-14 | NIEZGODNE | gateway 127.0.0.1:8443, grafana 127.0.0.1:3000, obcy 0.0.0.0:9999, vpn-link 127.0.0.1:8475 |
| K-06 | porty niedostępne z sieci lokalnej (SEC-08, część hosta) | SR-09, SR-12 | NIEZGODNE | otwarte: 9999 |
| K-07 | limit pamięci i CPU na każdym kontenerze | SR-12 | NIEZGODNE | obcy |
| K-08 | zużycie pamięci mieści się w 6 GB (PERF-02) | NFR-08 | zgodne | 1.28 GB w 16 kontenerach |
| K-09 | procesy główne bez uprawnień roota | SR-03 (Should, US-31) | NIEZGODNE | root w 5 z 16: alloy, blackbox, obcy, object-storage, vpn-link |
| K-10 | cap_drop: ALL i no-new-privileges | SR-12 (Should, US-31) | odstępstwo | nieustawione w 16 z 16 kontenerów |
| K-11 | sieci bez wyjścia do Internetu poza trzema z portami na hoście | SR-09, NFR-09 | zgodne | 8 z 11 sieci internal; pozostałe: net-chaos, net-client, net-ops |
| K-12 | z sieci klienta dostępna jest tylko brama, a sondy i Alloy tylko z sieci monitoringu (SEC-08, część sieciowa) | SR-09, SR-12 | NIEZGODNE | otwarte porty 1–20000 z net-client: gateway:443, gateway:8404, obcy:80; zbędne: obcy:80 |

## Sekrety i poświadczenia

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-13 | każdy kontener dostaje tylko swoje sekrety (macierz z dokumentu 05) | SR-03, SR-04 | NIEZGODNE | obcy: nadmiar ['api_key_hashes', 'breakglass_key'], brak [] |
| K-14 | klucz CA, break-glass, klucz zapisu DR i klucz klienta nie trafiają do żadnego kontenera | SR-04, SR-08 | NIEZGODNE | zamontowane: ['breakglass_key'], brak pliku: [] |
| K-15 | aplikacje, brama i monitoring bez kluczy do magazynu kopii | SR-04, T-03 | zgodne | klucze kopii mają tylko: backup-scheduler, db-primary, db-replica |
| K-16 | wartości sekretów nie widać w docker inspect | SR-08 | NIEZGODNE | app_rw_password |
| K-17 | wartości sekretów i skrótów kluczy nie ma w logach kontenerów | SR-08 | NIEZGODNE | obcy: api_key_hashes |
| K-18 | wartości sekretów nie ma w plikach repozytorium | SR-08, T-05 | zgodne | szukano 40 wartości w 665 plikach |
| K-19 | katalog sekretów 0700, pliki 0600 lub 0644 | SR-08 | NIEZGODNE | secrets 755 |

## Baza danych

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-20 | role mają tylko potrzebne atrybuty; superużytkownikiem jest wyłącznie postgres | SR-03 | NIEZGODNE | app_rw: dr_operator: monitoring:createdb+pg_monitor postgres:super+createrole+createdb+replication+bypassrls replicator:replication |
| K-21 | app_rw: SELECT, INSERT, UPDATE i nic więcej | SR-03 | NIEZGODNE | {"orders": "DELETE,INSERT,SELECT,UPDATE"} |
| K-22 | app_rw nie usunie danych ani nie zmieni schematu; DELETE w API → 405 (FUN-03) | FR-01, SR-03, T-10 | NIEZGODNE | dozwolone: DELETE |
| K-23 | monitoring, dr_operator i replicator nie czytają zamówień | SR-03 | NIEZGODNE | dr_operator |
| K-24 | promocję repliki może wykonać tylko dr_operator | SR-03, SR-11 | NIEZGODNE | EXECUTE na pg_promote: dr_operator,monitoring |
| K-25 | db-primary: pg_hba wpuszcza z sieci wyłącznie przez TLS i SCRAM | SR-01, SR-02 | zgodne | 5 reguł; sieć: hostssl + SCRAM, superużytkownik tylko przez gniazdo |
| K-26 | db-replica: pg_hba wpuszcza z sieci wyłącznie przez TLS i SCRAM | SR-01, SR-02 | zgodne | 5 reguł; sieć: hostssl + SCRAM, superużytkownik tylko przez gniazdo |
| K-27 | TLS, sumy kontrolne stron, archiwizacja i log zmian ustawione jak w dokumentach 05 i 06 | SR-01, SR-07, SR-10 | NIEZGODNE | db-primary log_statement=none |
| K-28 | hasła ról przechowywane jako SCRAM-SHA-256 | SR-02 | zgodne | 5/5 haseł jako SCRAM-SHA-256 |
| K-29 | zmiana danych zostawia ślad w logu bazy | SR-10, T-10, T-12 | NIEZGODNE | brak wpisu |

## Magazyn kopii

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-30 | bucket: wersjonowanie i Object Lock GOVERNANCE 7 dni | SR-05, T-03 | zgodne | create-bucket: bucket feniks-pgbackrest: wersjonowanie Enabled, Object Lock GOVERNANCE 7 dni |
| K-31 | osobne klucze zapisu, odczytu i break-glass | SR-04 | zgodne | 4 tożsamości; Admin tylko break-glass, klucze pgBackRest ograniczone do bucketu |
| K-32 | repozytorium kopii sprawne i szyfrowane | SR-06, SR-07, FR-04 | zgodne | 1 kopii, szyfr aes-256-cbc, ostatnia 20261227-153206F sprzed 0.0 h |
| K-33 | port gRPC bramy S3 odrzuca wywołania administracyjne z sieci | SR-05, T-22 | zgodne | 7 metod bez uprawnień → odmowa (16), z loopbacku działa |
| K-34 | magazyn zapisuje w logu każdy dostęp do S3 | SR-10 | odstępstwo | żądanie odrzucone z kodem 403 nie zostawia śladu: SeaweedFS 4.54 wysyła log dostępu tylko do Fluentd (-s3.auditLogConfig); operacje na kopiach zapisuje pgBackRest |

## Certyfikaty i TLS

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-35 | certyfikaty usług: lokalne CA, P-256, ważność do 90 dni | SR-01 | zgodne | 6 certyfikatów usług z lokalnego CA, P-256, ≤ 90 dni, najkrótszy ważny jeszcze 89 dni |
| K-36 | serwery przyjmują TLS 1.2 i nowszy, starszy odrzucają | SR-01, T-04 | zgodne | TLS 1.2+ z weryfikacją nazwy, TLS 1.1 odrzucone: gateway, app-primary, app-standby, object-storage, db-primary, db-replica |

## Brama i monitoring

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-37 | metryki bramy niedostępne z sieci klienta | SR-09, T-14 | zgodne | HTTP/1.1 403 Forbidden |
| K-38 | Grafana: bez dostępu anonimowego i bez hasła domyślnego | SR-02, T-14 | NIEZGODNE | anonimowo 401, hasło wygenerowane 200, konta: admin, obcy |
| K-39 | reguły alertów Must wczytane i bez błędów | FR-09, NFR-05 | zgodne | 8 reguł: AL-01, AL-02, AL-04, AL-07, AL-11, AL-12, AL-13, AL-16 |
| K-40 | Prometheus zbiera metryki ze wszystkich działających usług | FR-08 | NIEZGODNE | 16 celów, nie działają: pg-exporter-dr (dr) |
| K-41 | dashboard D1 ma dane dla pięciu elementów z FR-08 | FR-08 | NIEZGODNE | bez danych: opóźnienie replikacji, ryzyko AI — uruchom make verify i profil ai |
| K-42 | telemetria przez TLS i z uwierzytelnieniem | SR-01 (Could) | odstępstwo | Alloy → Prometheus zwykłym HTTP, tylko w wewnętrznej sieci net-mgmt |
| K-43 | logi w centralnym magazynie | SR-10 (Should, US-65) | odstępstwo | logi w Dockerze (3 × 10 MB na usługę), eksport do evidence/ w testach DR |

## Ślad audytu i dane

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-44 | procedury DR zapisują kto, kiedy, co i z jakim wynikiem | SR-10, T-12 | zgodne | 33 dzienników, 254 zdarzeń; 2 z tego środowiska, reszta z repozytorium |
| K-45 | dane w bazie pochodzą z generatora (złota suma kontrolna) | NFR-09 | zgodne | złota suma kontrolna: acae3e380763962be279e86e67b88eafc781d54295f397073bbe5c58a76c08cd |
| K-46 | schemat nie przechowuje danych osobowych | NFR-09 | NIEZGODNE | customers.email |

## Kompletność środowiska

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-47 | działają wszystkie usługi włączonych profili | FR-08, NFR-07 | NIEZGODNE | pg-exporter-dr: zatrzymana |
