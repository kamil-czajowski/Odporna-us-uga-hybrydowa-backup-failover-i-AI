# 02. Wymagania i macierz zgodności

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Lider/architekt · **Status:** wersja końcowa (M7); priorytety według [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2), stan spełnienia wymagań — [rozdział 10](#10-stan-spełnienia-wymagań-m7)

## 1. Źródła wymagań

1. **Katalog tematów PZBI, temat 07** — problem, architektura referencyjna, MVP, wymagania bezpieczeństwa, zastosowanie AI/ML, kryteria odbioru.
2. **Plan realizacji przedmiotu** — wspólny standard techniczny (pkt 5), model sprintów (pkt 6), ocena (pkt 8), pakiet dokumentacji (pkt 9), efekty uczenia się (pkt 11), bezpieczne warunki demonstracji.
3. **Potrzeby biznesowe ACME** — [karta projektu](01-karta-projektu.md), uproszczona analiza wpływu na biznes.

Priorytety według MoSCoW: **Must** (MVP, warunek zaliczenia), **Should** (planowane, istotne dla oceny), **Could** (rozszerzenie po MVP), **Won't** (usunięte z planu). Priorytety i kryteria akceptacji zaktualizowaliśmy po M2 ([ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2)).

## 2. Wymagania funkcjonalne (FR)

| ID | Wymaganie | Priorytet | Kryterium akceptacji |
|---|---|---|---|
| FR-01 | Usługa zamówień udostępnia REST API: tworzenie, odczyt, listę i zmianę statusu zamówień; bez fizycznego usuwania (anulowanie to zmiana statusu) | Must | testy FUN-01…FUN-04 przechodzą; specyfikacja OpenAPI generowana automatycznie |
| FR-02 | Generator danych syntetycznych (klienci, produkty, zamówienia) z ustalonym ziarnem oraz „złota suma kontrolna” danych historycznych | Must | FUN-05: dwa uruchomienia z ziarnem 42 dają identyczną sumę kontrolną |
| FR-03 | Ciągła replikacja bazy Edge → Cloud/DR (strumieniowa, asynchroniczna, hot standby, TLS) | Must | INT-01: zamówienie widoczne w replice w ≤ 5 s; opóźnienie replikacji na dashboardzie |
| FR-04 | Kopie pełne i różnicowe według harmonogramu oraz ciągła archiwizacja WAL (`archive_timeout` = 60 s) do magazynu S3 w Cloud/DR | Must | `pgbackrest info` pokazuje kopie; wiek ostatniego zarchiwizowanego WAL ≤ 2 min |
| FR-05 | Odtworzenie bazy z kopii do nowej instancji, także do punktu w czasie (PITR) — skrypt i runbook RB-02 (odtworzenie katastroficzne RB-03: Should) | Must | DR-02 zaliczony (DR-03: Should) |
| FR-06 | Przełączenie awaryjne: odgrodzenie Edge, promocja repliki, przełączenie bramy — skrypt i runbook RB-01 | Must | DR-01 zaliczony we wszystkich przebiegach (co najmniej 3, docelowo 5) |
| FR-07 | Planowy powrót do Edge (failback) z RPO = 0 — runbook RB-04 | Should | DR-05 zaliczony |
| FR-08 | Monitoring obu ośrodków i dashboard „Ciągłość działania” | Must | dashboard pokazuje aktywny ośrodek, opóźnienie replikacji, wiek kopii, wynik testu odtworzenia i ryzyko AI |
| FR-09 | Alerty reaktywne: AL-01, AL-02, AL-04, AL-07 i reguły bazowe B0 (AL-12, AL-13); pozostałe reguły i powiadomienia przez Alertmanager — Should; AL-10 — Won't | Must | MON-01: każdy alert z zakresu Must aktywuje się w zakładanym czasie |
| FR-10 | Moduł AI wyznacza co 15 s ryzyko awarii (0–1) i generuje alert predykcyjny AL-11 | Must | testy AI-01 i AI-02 wykonane i opisane (AI-03: Should) |
| FR-11 | Narzędzia pomiaru RTO/RPO: zapisy kontrolne, sonda dostępności, raport JSON | Must | raport generowany automatycznie po każdym teście DR |
| FR-12 | Kontrolowane awarie S1, S5, S6, S7 uruchamiane skryptami, wyłącznie w laboratorium (S2–S4: Won't) | Must | każdy scenariusz powtarzalny, z logiem wstrzyknięcia |

## 3. Wymagania bezpieczeństwa (SR)

| ID | Wymaganie | Priorytet | Kryterium akceptacji |
|---|---|---|---|
| SR-01 | Szyfrowanie transmisji (TLS ≥ 1.2 z weryfikacją certyfikatu) na każdym przepływie przekraczającym granicę zaufania | Must | SEC-04 (SEC-11: Should); tabela przepływów w dokumencie 03 |
| SR-02 | Uwierzytelnianie: klucze API (klienci; zakresy uprawnień — Should), SCRAM-SHA-256 (baza), klucze dostępowe S3, konta Grafany bez dostępu anonimowego | Must | SEC-01 |
| SR-03 | Najmniejsze uprawnienia: osobne role bazy (`app_rw` bez DELETE i DDL, `replicator`, `monitoring`, `dr_operator`), osobne klucze S3; kontenery bez roota — Should (US-31) | Must | SEC-01, SEC-04; przegląd konfiguracji (US-33) |
| SR-04 | Oddzielone poświadczenia backupu: osobne klucze zapisu i odczytu oraz konto awaryjne (break-glass); aplikacje nie mają dostępu do magazynu kopii; hasło szyfrowania kopii przechowywane osobno | Must | SEC-02, SEC-03 |
| SR-05 | Niezmienność kopii: wersjonowanie i Object Lock (tryb GOVERNANCE, 7 dni); obejście blokady wyłącznie kontem break-glass | Must | SEC-02 |
| SR-06 | Szyfrowanie kopii po stronie klienta (AES-256 w pgBackRest) oraz depozyt klucza | Must | SEC-10 (DR-03 z kluczem z depozytu: Should) |
| SR-07 | Integralność kopii: sumy kontrolne stron danych, `pgbackrest verify`, test odtworzenia z walidacją danych na żądanie (RB-05); codzienny automatyczny test — Should | Must | RB-05 (DR-06, SEC-05: Should) |
| SR-08 | Zarządzanie sekretami: Docker secrets, brak sekretów w repozytorium (gitleaks w pre-commit i CI), procedura rotacji | Must | SEC-06 |
| SR-09 | Segmentacja: osobne sieci dla stref, ruch Edge↔DR wyłącznie przez `vpn-link`, macierz dozwolonych przepływów | Must | kontrole segmentacji w `tests/infra/`, SEC-03, SEC-08 |
| SR-10 | Logowanie i audyt: ślad działań operatora, logi połączeń i zmian w bazie, logi dostępu do S3; centralne logi z obu ośrodków (Loki) — Should | Must | każdy raport testu DR zawiera ślad audytowy |
| SR-11 | Ochrona przed split-brain: odgrodzenie Edge przed promocją, utrwalony stan MAINT w bramie | Must | SEC-09 |
| SR-12 | Hardening i łańcuch dostaw: przypięte wersje (digesty) obrazów, skan podatności, akcje CI przypięte do SHA, interfejsy zarządcze tylko na 127.0.0.1 | Should (porty zarządcze: Must) | SEC-07, SEC-08 |

## 4. Wymagania niefunkcjonalne (NFR)

| ID | Wymaganie | Priorytet | Kryterium akceptacji |
|---|---|---|---|
| NFR-01 | RTO awarii ośrodka Edge ≤ 5 min (całkowite), ≤ 60 s (część techniczna procedury) | Must | DR-01: mediana i maksimum w celu |
| NFR-02 | RPO awarii ośrodka Edge ≤ 30 s | Must | DR-01 |
| NFR-03 | RTO odtworzenia z kopii (PITR) ≤ 30 min | Must | DR-02 |
| NFR-04 | RPO odtworzenia z kopii ≤ 5 min dla danych sprzed incydentu | Must | DR-02 (DR-03: Should) |
| NFR-05 | Wykrycie niedostępności (alert) ≤ 60 s od awarii | Must | MON-01 |
| NFR-06 | Jakość AI: czułość zdarzeniowa ≥ 0,8 dla awarii narastających; mediana wyprzedzenia ≥ 5 min i o ≥ 2 min lepsza od metody progowej B0; ≤ 2 fałszywe alarmy na 24 h; precyzja na poziomie okien ≥ 0,7 | Must (pomiar), Should (osiągnięcie celów) | AI-01, AI-02 (AI-03: Should) |
| NFR-07 | Powtarzalność: uruchomienie na czystej maszynie poleceniami `make init` i `make up` w ≤ 15 min (z pobraniem obrazów); konfiguracja jako kod; przypięte wersje | Must | INT-02 na najsłabszym laptopie zespołu przed M6 |
| NFR-08 | Zasoby: działanie na laptopie z 16 GB RAM (Docker ≥ 6 GB, 4 vCPU) | Must | PERF-02 (pomiar `docker stats`) w M3 |
| NFR-09 | Wyłącznie dane syntetyczne; testy tylko w izolowanym laboratorium | Must | przegląd konfiguracji (US-33) |
| NFR-10 | Wydajność bazowa: p95 czasu odpowiedzi ≤ 300 ms przy 20 żądaniach/s, błędy < 0,1% | Won't | PERF-01 (Won't) |

## 5. Macierz śledzenia (wymaganie → komponent → test → odbiór)

| Wymaganie | Komponenty (dokument 03) | Testy (dokument 09) | Odbiór |
|---|---|---|---|
| FR-01 | `app-primary`, `app-standby` | FUN-01…FUN-04, INT-01 | M3 |
| FR-02 | generator `scripts/seed.py` (`make seed`) | FUN-05 | M3 |
| FR-03 | `db-primary`, `db-replica`, `vpn-link` | INT-01 (DR-04: Should) | M3 |
| FR-04 | `db-primary` (pgBackRest), `backup-scheduler`, `object-storage` | INT-01 (DR-06: Should) | M3 |
| FR-05 | pgBackRest, skrypt restore, `object-storage` | DR-02 (DR-03: Should) | M5 |
| FR-06 | `gateway`, `db-replica`, `app-standby`, skrypt failover | DR-01 | M5 (PoC: M2) |
| FR-07 | — (skrypt failback nie powstał, US-27) | DR-05 (Should) | — |
| FR-08 | Prometheus, Grafana, Alloy, exportery (Loki: Should) | MON-01 (MON-02: Should) | M4 |
| FR-09 | Prometheus, Grafana (Alertmanager, Mailpit: Should) | MON-01 | M4 |
| FR-10 | `ai-predictor`, Prometheus | AI-01, AI-02 (AI-03: Should) | M4 |
| FR-11 | `rpo-probe` | DR-01, DR-02 | M5 |
| FR-12 | skrypty chaos, `vpn-link` | DR-01, DR-02, AI-02 (DR-04: Should) | M4 |
| SR-01 | przepływy F01–F17 | SEC-04 (SEC-11: Should) | M3 |
| SR-02 | `gateway`/aplikacje, PostgreSQL, S3, Grafana | SEC-01 | M3 |
| SR-03 | PostgreSQL, S3, definicje kontenerów | SEC-01, SEC-04 | M3/M5 |
| SR-04 | `object-storage`, pgBackRest, `backup-verifier` | SEC-02, SEC-03 | M3 |
| SR-05 | `object-storage` | SEC-02 | M3 |
| SR-06 | pgBackRest | SEC-10 (DR-03: Should) | M3 |
| SR-07 | pgBackRest, skrypt RB-05, `backup-verifier` (na żądanie; codzienny harmonogram: Should), PostgreSQL | RB-05 (DR-06, SEC-05: Should) | M5 |
| SR-08 | `secrets/`, CI | SEC-06 | M3 |
| SR-09 | sieci Compose N01–N13 (bez N02 i N11) | `test_compose.py`, `check-env.sh`, SEC-03, SEC-08 | M3 |
| SR-10 | skrypty operatora, log PostgreSQL (logu dostępu do S3 nie ma; Loki: Should) | DR-01, DR-02 (ślad audytu) | M4 |
| SR-11 | `gateway`, skrypt failover | SEC-09 | M5 |
| SR-12 | obrazy, CI | przegląd US-33 (SEC-07, SEC-08: Should) | M6 |
| NFR-01 | cały łańcuch przełączenia | DR-01 | M5 |
| NFR-02 | replikacja | DR-01 | M5 |
| NFR-03 | pgBackRest | DR-02 | M5 |
| NFR-04 | archiwizacja WAL | DR-02 (DR-03: Should) | M5 |
| NFR-05 | blackbox, reguły alertów | MON-01 | M4 |
| NFR-06 | `ai-predictor` | AI-01, AI-02 (AI-03: Should) | M4/M5 |
| NFR-07 | repozytorium, Makefile, Compose | INT-02 | M6 |
| NFR-08 | limity zasobów w Compose | PERF-02 | M3 |
| NFR-09 | całość | przegląd US-33 | M6 |
| NFR-10 | — | PERF-01 (Won't) | — |

## 6. Zgodność z tematem 07 (katalog projektów)

| Element katalogu | Realizacja w projekcie | Opis | Dowód |
|---|---|---|---|
| Problem i cel: ciągłość usługi na zasobach lokalnych i chmurowych | ACME: usługa w Edge, środowisko zapasowe w Cloud/DR | 01, 03 | demonstracje M3 i M7 |
| Architektura: usługa lokalna ↔ replikacja/backup → środowisko zapasowe → monitoring i predykcja awarii | `app-primary`/`db-primary` ↔ replikacja i pgBackRest → `db-replica`/`app-standby` i S3 → Prometheus/Grafana i `ai-predictor` | 03 | diagramy, demonstracja |
| MVP: backup i odtworzenie | pgBackRest, runbook RB-02 (RB-03: Should) | 06 | DR-02 |
| MVP: test przełączenia lub alternatywnej instancji | runbook RB-01 | 06 | DR-01 |
| MVP: monitoring | Prometheus, Grafana, alerty (Loki: Should) | 07 | MON-01 |
| MVP: dokumentacja RTO/RPO na podstawie pomiarów | `rpo-probe`, metodyka pomiaru, tabela wyników | 06 | raporty z testów DR |
| Bezpieczeństwo: zasada najmniejszych uprawnień | SR-03, SR-09 | 05 | SEC-01, SEC-03, SEC-04, przegląd US-33 |
| Bezpieczeństwo: oddzielone poświadczenia backupu | SR-04 | 05 | SEC-02 |
| Bezpieczeństwo: test integralności kopii | SR-07 | 05, 06 | RB-05 (DR-06, SEC-05: Should) |
| Bezpieczeństwo: scenariusz awarii kontrolowanej | FR-12, scenariusze S1, S5, S6, S7 | 06, 08, 09 | DR-01, DR-02 |
| AI/ML: wczesne ostrzeganie o pogarszających się metrykach dostępności | FR-10, model M1 z metodą bazową B0 | 08 | AI-01, AI-02 |
| Odbiór: dwa testy odtworzenia/przełączenia | DR-01 i DR-02, co najmniej po 3 (docelowo po 5) powtórzenia | 09 | raporty |
| Odbiór: zmierzone czasy | RTO/RPO z `rpo-probe` | 06 | tabela wyników |
| Odbiór: opis ograniczeń | L-01…L-11 oraz ograniczenia modelu | 12, 08 | — |
| Odbiór: alert predykcyjny | AL-11 | 07, 08 | AI-02 |
| Rozszerzenia: IaC, automatyzacja reakcji, raport porównawczy, dashboard jakości detekcji | niezrealizowane: raport RPO a opóźnienie WAN (Should, US-71); US-50, US-28, US-43 — Won't (ADR-012) | 10, 11 | — |

## 7. Zgodność ze wspólnym standardem technicznym (pkt 5 planu)

| Wymóg standardu | Realizacja |
|---|---|
| **Hybrydowość:** min. dwa logicznie oddzielone komponenty (lokalny/Edge i chmurowy lub jego symulacja) | ośrodki Edge i Cloud/DR w osobnych sieciach, dane między nimi przechodzą wyłącznie przez symulowane łącze WAN (`vpn-link`); magazyn S3 jako usługa chmurowa |
| **Bezpieczeństwo:** ochrona transmisji | TLS na przepływach międzystrefowych; wyjątki: telemetria w sieci wewnętrznej (Won't, ADR-012) i interfejsy operatora na 127.0.0.1 (SR-01) |
| **Bezpieczeństwo:** uwierzytelnianie | klucze API, SCRAM-SHA-256, klucze S3, konto administratora Grafany (SR-02) |
| **Bezpieczeństwo:** kontrola uprawnień | role bazy, polityki kluczy S3 (SR-03, SR-04); wymuszanie zakresów kluczy API — niezrealizowane (Should, US-60) |
| **Bezpieczeństwo:** zarządzanie sekretami | Docker secrets, gitleaks, ręczna procedura rotacji (SR-08); depozyt hasła szyfrowania kopii to zalecenie bez dowodu wykonania (SR-06) |
| **Bezpieczeństwo:** logi | ślad audytu operatora i logi usług (SR-10); centralne logi w Loki — niezrealizowane (Should, US-65) |
| **Bezpieczeństwo:** podstawowa analiza ryzyka | [04. Model zagrożeń](04-model-zagrozen.md) |
| **Telemetria:** centralne zbieranie z więcej niż jednego źródła | Prometheus zbiera metryki z Edge, DR, bramy i sond; stan kopii w S3 pochodzi z `pgbackrest info` |
| **Telemetria:** prezentacja statusu | dashboard „Ciągłość działania” |
| **Telemetria:** co najmniej jeden przypadek wykrycia incydentu/anomalii | alerty reaktywne i alert predykcyjny AI, m.in. w [próbie S1 z 11.12.2026](../evidence/M4/2026-12-11-proba-demo-S1/README.md); test wykrycia uszkodzenia kopii SEC-05 — niezrealizowany (Should, US-64) |
| **AI/ML:** uzasadniona metoda, dane uczące/testowe, metryka jakości, porównanie z prostą metodą bazową | HistGradientBoosting kontra progi (B0); podział według przebiegów; PR-AUC, czułość zdarzeniowa, wyprzedzenie, fałszywe alarmy na dobę |
| **Powtarzalność:** repozytorium, instrukcja uruchomienia, konfiguracja jako kod lub skrypty, testy, opis ograniczeń | repozytorium Git, Makefile, Compose i pliki konfiguracyjne, testy pytest i DR, [dokument 12](12-srodowisko-i-powtarzalnosc.md) |

## 8. Pokrycie kryteriów oceny (pkt 8 planu)

| Kryterium (punkty) | Co w projekcie odpowiada za punkty |
|---|---|
| Działający prototyp i integracja (35) | przepływ end-to-end: klient → brama → Edge → replikacja i kopie → DR; przełączenie i odtworzenie na żywo; uruchomienie trzema poleceniami (`make init`, `make up`, `make seed`) |
| Cyberbezpieczeństwo i testy (25) | model zagrożeń, wymagania SR-01…SR-12, testy SEC z dowodami (7 w zakresie Must; z pozycji Should częściowo SEC-08), przegląd konfiguracji (US-33), testy DR |
| AI/ML i monitoring (15) | dashboard, alerty, model z ewaluacją względem metody bazowej B0, alert predykcyjny |
| Dokumentacja techniczna (15) | ten pakiet, dziennik decyzji, raporty z testów |
| Prezentacja i obrona (10) | scenariusz demonstracji (10 min), nagranie zapasowe (US-09, na M7), uzasadnione decyzje (ADR) |

Warunki dodatkowe z planu: działające minimalne MVP, udział w obronie i udokumentowany wkład każdej osoby — zapewniamy je przez priorytety MoSCoW, przypisania zadań w GitHub i [deklaracje wkładu](szablony/deklaracja-wkladu.md).

## 9. Efekty uczenia się (pkt 11 planu)

| Efekt | Jak projekt go realizuje |
|---|---|
| PZBI_W1 — proces prowadzenia i dokumentowania projektu | backlog, sprinty powiązane z odbiorami, dziennik decyzji, raporty postępu, historia Git |
| PZBI_U1 — integracja chmury, IoT/Edge i AI/ML | ośrodek Edge, środowisko Cloud/DR, moduł predykcji awarii |
| PZBI_U2 — dokumentacja techniczna i diagramy | pakiet `docs/`, diagramy Mermaid wersjonowane razem z kodem |
| PZBI_K1 — współpraca, odpowiedzialność za obszar, obrona decyzji | role z zastępcami, RACI, ADR, deklaracje wkładu |

## 10. Stan spełnienia wymagań (M7)

Stan na 27.12.2026, ustalony na podstawie testów, katalogów `evidence/` i przeglądu konfiguracji ([dokument 15](15-przeglad-konfiguracji.md) — kontrole K-01…K-47). Wyniki liczbowe podaje [dokument 09, rozdział 10](09-plan-testow.md#10-wyniki-końcowe).

Z 34 wymagań 28 jest spełnionych (zastrzeżenia podaje tabela), 4 są spełnione częściowo (SR-06, SR-10, SR-12, NFR-06), jedno jest niezrealizowane (FR-07, Should), a jedno poza zakresem (NFR-10, Won't). Braki w części Must to dowód depozytu klucza szyfrowania (SR-06) i log dostępu do S3 (SR-10); do wykonania zostaje też INT-02 na najsłabszym laptopie zespołu (NFR-07).

| ID | Stan | Uzasadnienie i dowód |
|---|---|---|
| FR-01 | spełnione | FUN-01…FUN-04 w [`app/tests/`](../app/tests/) (CI); specyfikację OpenAPI generuje FastAPI; usuwanie odrzuca też baza (K-22) |
| FR-02 | spełnione | FUN-05 w [`tests/seed/test_seed.py`](../tests/seed/test_seed.py) (CI); dane w bazie zgodne ze złotą sumą (K-45) |
| FR-03 | spełnione | INT-01 ([M3](../evidence/M3/2026-12-09T22-18-42Z/podsumowanie.md)); opóźnienie repliki i zaległość slotu na D1. Test przerwy łącza DR-04 niewykonany (Should, US-46) |
| FR-04 | spełnione | harmonogram, kopia pełna i różnicowa, archiwizacja WAL: [US-20 i US-22](../evidence/US-20-22/2026-12-08T21-37-08Z/podsumowanie.md); segment WAL w S3 w limicie 2 min: INT-01 ([M3](../evidence/M3/2026-12-09T22-18-42Z/podsumowanie.md)) |
| FR-05 | spełnione | DR-02 zaliczony we wszystkich przebiegach z 12.12 i 27.12.2026 ([`evidence/DR-02/`](../evidence/DR-02/)). RB-03 i DR-03 niezrealizowane (Should, US-62) |
| FR-06 | spełnione | DR-01 zaliczony we wszystkich przebiegach z 12.12 i 27.12.2026 ([`evidence/DR-01/`](../evidence/DR-01/)) |
| FR-07 | niezrealizowane (Should) | RB-04, `make failback` i DR-05 nie powstały (US-27); projekt procedury: [dokument 06](06-backup-i-dr.md#rb-04-planowy-powrót-do-edge-make-failback) |
| FR-08 | spełnione | D1 ma dane dla pięciu elementów z kryterium (K-41). Wiek kopii i wynik testu odtworzenia dodano 27.12.2026, po usterce D-07 ([dokument 09, rozdział 9](09-plan-testow.md#9-lista-usterek-i-działań-korygujących)) |
| FR-09 | spełnione w zakresie Must | sześć reguł Must zadziałało w [próbie S1](../evidence/M4/2026-12-11-proba-demo-S1/README.md), wszystkie są wczytane bez błędów (K-39). Alerty widać w Grafanie i Prometheusie; powiadomień nie ma (Alertmanager: Should, US-67) |
| FR-10 | spełnione | ocena ryzyka co 15 s; AI-01, AI-02 i AI-03 wykonane na nowych przebiegach: [US-52](../evidence/US-52/2026-12-27T17-22-51Z/README.md) |
| FR-11 | spełnione | `rpo-probe` i `report.json` w każdym przebiegu DR-01 i DR-02; statystyki: [`evidence/DR-analiza/`](../evidence/DR-analiza/) |
| FR-12 | spełnione | S1, S5, S6 i S7 z logiem wstrzyknięć: [US-38](../evidence/US-38/2026-12-08T21-54-38Z/podsumowanie.md) |
| SR-01 | spełnione poza telemetrią | SEC-04, K-35, K-36. Bez TLS działa telemetria Alloy → Prometheus w sieci wewnętrznej (Won't, ADR-012; K-42) oraz interfejsy operatora, dostępne tylko z 127.0.0.1 (przepływ F16). SEC-11 niewykonany (Should, US-64) |
| SR-02 | spełnione | SEC-01, K-25, K-26, K-28, K-38. W Grafanie jest tylko konto administratora. Zakresów kluczy API usługa nie wymusza (Should, US-60) |
| SR-03 | spełnione | role i klucze: SEC-01, SEC-04, K-20…K-24, K-31. Kontenery bez roota to Should (US-31): cztery obrazy producentów działają jako root (K-09) |
| SR-04 | spełnione | SEC-02, K-13…K-15, K-31. Zastrzeżenie: w laboratorium poświadczenie break-glass leży w katalogu sekretów — ryzyko R-2 w [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium) (proponowana) |
| SR-05 | spełnione | SEC-02, K-30, K-33; [odtworzenie po ukryciu wszystkich kopii](../evidence/SEC/2026-12-27T17-02-43Z-kopia-po-ataku/README.md) |
| SR-06 | spełnione częściowo | szyfrowanie: SEC-10, K-32. Depozyt klucza nie ma dowodu wykonania, a DR-03 nie wykonano (Should, US-62) |
| SR-07 | spełnione | sumy kontrolne stron: K-27; `pgbackrest verify` i odtworzenie z walidacją na żądanie: [`evidence/RB-05/`](../evidence/RB-05/). Codzienny test (DR-06) i SEC-05 niezrealizowane (Should, US-63, US-64) |
| SR-08 | spełnione | SEC-06 ([test](../tests/security/test_sec06_gitleaks.py), CI), K-16…K-19. Rotacja jest procedurą ręczną ([dokument 05, rozdział 6](05-bezpieczenstwo.md#6-zarządzanie-sekretami)); `make rotate-secrets` nie powstał (Should, US-61) |
| SR-09 | spełnione | [`test_compose.py`](../tests/infra/test_compose.py) (CI), [`check-env.sh`](../tests/infra/check-env.sh), SEC-03 (z kontenerów aplikacji), SEC-08 (K-06, K-12), K-11, K-37 |
| SR-10 | spełnione częściowo | ślad operatora (K-44) i log zmian w bazie (K-29) są. Brakuje logu dostępu do S3 (K-34) i centralnych logów w Loki (K-43; Should, US-65) |
| SR-11 | spełnione | SEC-09 w każdym przebiegu DR-01 ([`evidence/DR-01/`](../evidence/DR-01/)) |
| SR-12 | spełnione częściowo | porty tylko na 127.0.0.1 (część Must: K-05, K-06), obrazy przypięte do digestów (K-01…K-03), akcje CI do SHA. Brakuje skanu obrazów (Should, US-69) i hardeningu kontenerów (Should, US-31; K-10) |
| NFR-01 | spełnione | DR-01, czas całkowity i techniczny ([dokument 06, rozdział 10](06-backup-i-dr.md#10-wyniki-pomiarów)) |
| NFR-02 | spełnione | DR-01, nagła awaria. Gdy awarię poprzedza długa przerwa łącza WAN, strata przekracza cel ([dokument 06, rozdział 10](06-backup-i-dr.md#10-wyniki-pomiarów)) |
| NFR-03 | spełnione | DR-02 ([dokument 06, rozdział 10](06-backup-i-dr.md#10-wyniki-pomiarów)) |
| NFR-04 | spełnione | DR-02 ([dokument 06, rozdział 10](06-backup-i-dr.md#10-wyniki-pomiarów)). DR-03 niewykonany (Should, US-62) |
| NFR-05 | spełnione | AL-01 i AL-02 w limicie 60 s od awarii w [próbie S1](../evidence/M4/2026-12-11-proba-demo-S1/README.md); AL-02 także w każdym przebiegu DR-01 |
| NFR-06 | spełnione częściowo | pomiar (Must) wykonany na nowych przebiegach. Spełnione: czułość (3/3) i przewaga nad B0 (3 min 50 s). Niespełnione: mediana wyprzedzenia (4 min 45 s zamiast 5 min), fałszywe alarmy (5 w 3,5 h) i precyzja okien (0,43). Po poprawce D-12 fałszywych alarmów na tych danych nie ma, a precyzja wynosi 1,00 ([dokument 08, rozdział 10.1](08-ai-ml.md#101-ocena-końcowa-na-nowych-przebiegach-us-52)) |
| NFR-07 | spełnione na czystym Dockerze (arm64) | INT-02 ([`evidence/INT-02/`](../evidence/INT-02/)). Obrazy amd64 przeszły ten sam test w emulacji. Do wykonania przed M6: INT-02 na najsłabszym laptopie zespołu |
| NFR-08 | spełnione | PERF-02 ([M3](../evidence/M3/2026-12-09T22-18-42Z/perf-02.txt)), K-08 |
| NFR-09 | spełnione | K-45, K-46, K-11 |
| NFR-10 | poza zakresem | PERF-01 — Won't (ADR-012) |
