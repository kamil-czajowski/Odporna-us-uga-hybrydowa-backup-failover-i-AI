# Przegląd konfiguracji (US-33)

Wykonano 2026-12-27T15:33:57.223Z na działającym środowisku, commit `1006b52a29a28d9e09a2a66a73a71566a3eae821`: 39 zgodnych, 5 znanych odstępstw, 3 niezgodnych. Skrypt: `scripts/config_review.py` (`make audit`); omówienie: `docs/15-przeglad-konfiguracji.md`.

## Obrazy i wersje

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-01 | obrazy zewnętrzne przypięte do wersji i digestu | SR-12, NFR-07 | zgodne | 11 usług, 9 obrazów |
| K-02 | działające kontenery pochodzą z przypiętych obrazów | SR-12 | zgodne | digest obrazu = digest z Compose |
| K-03 | obrazy bazowe w Dockerfile przypięte do digestu | SR-12 | zgodne | 3 obrazy bazowe: ai/Dockerfile, app/Dockerfile, db/image/Dockerfile |

## Kontenery i porty

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-04 | żaden kontener nie jest uprzywilejowany i nie widzi docker.sock ani przestrzeni hosta | SR-03, T-20 | zgodne | 14 kontenerów |
| K-05 | porty na hoście: tylko brama, Grafana i API łącza, tylko na 127.0.0.1 | SR-12, T-14 | zgodne | gateway 127.0.0.1:8443, grafana 127.0.0.1:3000, vpn-link 127.0.0.1:8475 |
| K-06 | porty niedostępne z sieci lokalnej (SEC-08, część hosta) | SR-09, SR-12 | zgodne | 3000, 8443, 8475 zamknięte na interfejsie sieciowym, na 127.0.0.1 otwarte |
| K-07 | limit pamięci i CPU na każdym kontenerze | SR-12 | zgodne | suma limitów pamięci 3.8 GiB |
| K-08 | zużycie pamięci mieści się w 6 GB (PERF-02) | NFR-08 | zgodne | 1.23 GB w 14 kontenerach |
| K-09 | procesy główne bez uprawnień roota | SR-03 (Should, US-31) | odstępstwo | root w 3 z 14: alloy, object-storage, vpn-link |
| K-10 | cap_drop: ALL i no-new-privileges | SR-12 (Should, US-31) | odstępstwo | nieustawione w 14 z 14 kontenerów |
| K-11 | sieci bez wyjścia do Internetu poza trzema z portami na hoście | SR-09, NFR-09 | zgodne | 8 z 11 sieci internal; pozostałe: net-chaos, net-client, net-ops |
| K-12 | z sieci klienta dostępna jest tylko brama, a sondy i Alloy tylko z sieci monitoringu (SEC-08, część sieciowa) | SR-09, SR-12 | zgodne | otwarte porty 1–20000 z net-client: gateway:443, gateway:8404 |

## Sekrety i poświadczenia

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-13 | każdy kontener dostaje tylko swoje sekrety (macierz z dokumentu 05) | SR-03, SR-04 | zgodne | 14 kontenerów, 41 montowań |
| K-14 | klucz CA, break-glass, klucz zapisu DR i klucz klienta nie trafiają do żadnego kontenera | SR-04, SR-08 | zgodne | 6 plików tylko na hoście |
| K-15 | aplikacje, brama i monitoring bez kluczy do magazynu kopii | SR-04, T-03 | zgodne | klucze kopii mają tylko: backup-scheduler, db-primary, db-replica |
| K-16 | wartości sekretów nie widać w docker inspect | SR-08 | zgodne | szukano 40 wartości z 25 plików |
| K-17 | wartości sekretów i skrótów kluczy nie ma w logach kontenerów | SR-08 | zgodne | szukano 40 wartości w 3571 wierszach z 14 kontenerów |
| K-18 | wartości sekretów nie ma w plikach repozytorium | SR-08, T-05 | zgodne | szukano 40 wartości w 665 plikach |
| K-19 | katalog sekretów 0700, pliki 0600 lub 0644 | SR-08 | zgodne | 36 plików i katalogów |

## Baza danych

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-20 | role mają tylko potrzebne atrybuty; superużytkownikiem jest wyłącznie postgres | SR-03 | zgodne | app_rw: dr_operator: monitoring:pg_monitor postgres:super+createrole+createdb+replication+bypassrls replicator:replication |
| K-21 | app_rw: SELECT, INSERT, UPDATE i nic więcej | SR-03 | zgodne | 7 tabel; api_keys tylko SELECT, seed_info bez dostępu |
| K-22 | app_rw nie usunie danych ani nie zmieni schematu; DELETE w API → 405 (FUN-03) | FR-01, SR-03, T-10 | zgodne | odmowa: DELETE, TRUNCATE, DROP, CREATE, zmiana kluczy API; API 405 |
| K-23 | monitoring, dr_operator i replicator nie czytają zamówień | SR-03 | zgodne | SELECT na orders: odmowa dla wszystkich trzech ról |
| K-24 | promocję repliki może wykonać tylko dr_operator | SR-03, SR-11 | zgodne | EXECUTE na pg_promote: dr_operator |
| K-25 | db-primary: pg_hba wpuszcza z sieci wyłącznie przez TLS i SCRAM | SR-01, SR-02 | zgodne | 5 reguł; sieć: hostssl + SCRAM, superużytkownik tylko przez gniazdo |
| K-26 | db-replica: pg_hba wpuszcza z sieci wyłącznie przez TLS i SCRAM | SR-01, SR-02 | zgodne | 5 reguł; sieć: hostssl + SCRAM, superużytkownik tylko przez gniazdo |
| K-27 | TLS, sumy kontrolne stron, archiwizacja i log zmian ustawione jak w dokumentach 05 i 06 | SR-01, SR-07, SR-10 | zgodne | 11 ustawień na obu bazach |
| K-28 | hasła ról przechowywane jako SCRAM-SHA-256 | SR-02 | zgodne | 5/5 haseł jako SCRAM-SHA-256 |
| K-29 | zmiana danych zostawia ślad w logu bazy | SR-10, T-10, T-12 | zgodne | UPDATE widoczny w logu z czasem, rolą i bazą |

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
| K-38 | Grafana: bez dostępu anonimowego i bez hasła domyślnego | SR-02, T-14 | zgodne | anonimowo 401, hasło wygenerowane 200, konta: admin |
| K-39 | reguły alertów Must wczytane i bez błędów | FR-09, NFR-05 | zgodne | 8 reguł: AL-01, AL-02, AL-04, AL-07, AL-11, AL-12, AL-13, AL-16 |
| K-40 | Prometheus zbiera metryki ze wszystkich działających usług | FR-08 | NIEZGODNE | 16 celów, nie działają: blackbox (dr), blackbox (edge), blackbox (global), blackbox-exporter (mgmt), pg-exporter-dr (dr) |
| K-41 | dashboard D1 ma dane dla pięciu elementów z FR-08 | FR-08 | NIEZGODNE | bez danych: opóźnienie replikacji, ryzyko AI — uruchom make verify i profil ai |
| K-42 | telemetria przez TLS i z uwierzytelnieniem | SR-01 (Could) | odstępstwo | Alloy → Prometheus zwykłym HTTP, tylko w wewnętrznej sieci net-mgmt |
| K-43 | logi w centralnym magazynie | SR-10 (Should, US-65) | odstępstwo | logi w Dockerze (3 × 10 MB na usługę), eksport do evidence/ w testach DR |

## Ślad audytu i dane

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-44 | procedury DR zapisują kto, kiedy, co i z jakim wynikiem | SR-10, T-12 | zgodne | 33 dzienników, 254 zdarzeń; 2 z tego środowiska, reszta z repozytorium |
| K-45 | dane w bazie pochodzą z generatora (złota suma kontrolna) | NFR-09 | zgodne | złota suma kontrolna: acae3e380763962be279e86e67b88eafc781d54295f397073bbe5c58a76c08cd |
| K-46 | schemat nie przechowuje danych osobowych | NFR-09 | zgodne | brak kolumn z danymi kontaktowymi; klienci to firmy z generatora |

## Kompletność środowiska

| ID | Kontrola | Wymaganie | Wynik | Szczegóły |
|---|---|---|---|---|
| K-47 | działają wszystkie usługi włączonych profili | FR-08, NFR-07 | NIEZGODNE | blackbox: zatrzymana, pg-exporter-dr: zatrzymana |
