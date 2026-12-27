# 10. Backlog, odpowiedzialności i harmonogram

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Lider/architekt (Bartek Wadas) · **Status:** wersja końcowa (M7)

Dokument pokazuje stan zadań na 27.12.2026, ustalony na podstawie kodu i katalogów `evidence/`. Bieżący stan prowadzą **GitHub Issues**: [lista zadań](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues) (US-n to zgłoszenie #n) i [kamienie milowe](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/milestones) M2–M7; do planowania sprintów służy [tablica GitHub Projects](https://github.com/users/kamil-czajowski/projects/1). W chwili pisania większość zgłoszeń jest jeszcze otwarta i czeka na zamknięcie po odbiorze.

## 1. Role i macierz RACI

Skróty ról: **LA** — Lider/architekt (Bartek Wadas), **DO** — Cloud/DevOps (Kamil Czajowski), **SE** — Security Engineer (Krzysztof Sypniewski), **AM** — AI/Monitoring (Mateusz Niejadlik). R — wykonuje, A — odpowiada za wynik, C — konsultowany, I — informowany.

| Obszar | LA | DO | SE | AM |
|---|---|---|---|---|
| Backlog, harmonogram, kontakt z prowadzącym | A/R | C | C | C |
| Architektura i diagramy | A/R | C | C | C |
| Usługa zamówień i brama | A/R | C | C | I |
| Infrastruktura Compose, sieci, WAN | A | R | C | I |
| Replikacja, kopie, failover i failback | A | R | C | C |
| Model zagrożeń, IAM, sekrety, TLS | C | C | A/R | I |
| Magazyn kopii, integralność, PITR | C | C | A/R | I |
| Monitoring i dashboardy | C | C | C | A/R |
| Reguły alertów | C | C | R | A |
| AI: dane, model, ewaluacja | C | C | I | A/R |
| Scenariusze awarii (chaos) | C | A/R | C | C |
| Testy DR i pomiary RTO/RPO | A | R | R | R |
| Testy bezpieczeństwa | C | C | A/R | I |
| CI/CD | C | A/R | C | I |
| Dokumentacja końcowa i prezentacja | A/R | R | R | R |

## 2. Kamienie milowe i terminy

Zgodnie z planem przedmiotu artefakty udostępniamy **48 h przed spotkaniem**.

| Odbiór | Spotkanie | Zakres odbioru | Udostępnienie artefaktów | Co pokazujemy |
|---|---|---|---|---|
| M2 | 29.11.2026 (w planie przedmiotu: 27.11.2026, 18:30–20:45) | diagram, przepływ danych, model zagrożeń, backlog + dowód wykonalności | **25.11.2026, 18:30** | dokumentacja (01–13), wyniki PoC, raport postępu |
| M3 | 11.12.2026, 17:45–20:45 | działające środowisko i pierwszy przepływ end-to-end | 09.12.2026, 17:45 | `make up`, zamówienie przez bramę, replikacja, WAL i kopia w S3, TLS |
| M4 | 12.12.2026, 11:15–14:15 | działająca analityka, alert, metryki jakości | 10.12.2026, 11:15 | dashboard D1, alert reaktywny, rosnące ryzyko AI w scenariuszu S1, wstępna tabela B0/M1 |
| M5 | 15.01.2027, 17:45–20:45 | plan i dowody testów, lista poprawek | 13.01.2027, 17:45 | wyniki DR-01/DR-02 (co najmniej po 3 przebiegi), testy SEC, lista usterek |
| M6 | 16.01.2027, 08:00–11:00, sala PN 4p | odbiór prototypu, przegląd konfiguracji | 14.01.2027, 08:00 | pełna demonstracja na maszynie demonstracyjnej, [checklista konfiguracji](15-przeglad-konfiguracji.md) |
| M7 | 31.01.2027, 08:00–11:00 | finalne repozytorium, dokumentacja, prezentacja | 29.01.2027, 08:00 | obrona: 5 min koncepcja, 10 min demo, 7 min pytania |

**Uwaga planistyczna:** M3 i M4 oraz M5 i M6 przypadają dzień po dniu, a terminy udostępnienia artefaktów M4 i M6 wypadają **przed** spotkaniami M3 i M5. Dlatego:

- tor AI/monitoring biegł równolegle z infrastrukturą, od Sprintu 0 (na danych syntetycznych);
- po M2 zakres ograniczyła [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2);
- **zamrożenie funkcji: 10.01.2027** — potem tylko poprawki usterek i dokumentacja.

## 3. Harmonogram

```mermaid
gantt
    title Harmonogram projektu FENIKS 2026/2027
    dateFormat YYYY-MM-DD
    axisFormat %d.%m
    section Sprint 0
    Organizacja, karta, repozytorium             :s0a, 2026-10-16, 2026-10-23
    Architektura, model zagrożeń, backlog        :s0b, 2026-11-16, 2026-11-25
    PoC replikacji, kopii S3 i AI                :s0c, 2026-11-20, 2026-11-25
    M2 przegląd architektury i ryzyka            :milestone, m2, 2026-11-29, 0d
    section Sprint 1 i 2
    Środowisko, sieci, TLS, brama                :s1a, 2026-11-29, 2026-12-08
    Replikacja i pgBackRest                      :s1b, 2026-11-29, 2026-12-08
    Monitoring i AI, tor równoległy              :s2a, 2026-11-29, 2026-12-09
    M3 środowisko i przepływ end-to-end          :milestone, m3, 2026-12-11, 0d
    M4 analityka, alert, metryki jakości         :milestone, m4, 2026-12-12, 0d
    section Sprint 3
    Failover, PITR, weryfikator kopii            :s3a, 2026-12-13, 2026-12-23
    Przerwa świąteczna                           :s3h, 2026-12-24, 2027-01-01
    Testy DR i bezpieczeństwa, pomiary           :s3b, 2027-01-02, 2027-01-10
    Poprawki i przegląd konfiguracji             :s3c, 2027-01-10, 2027-01-13
    M5 testy i odporność                         :milestone, m5, 2027-01-15, 0d
    section Sprint 4 i 5
    M6 audyt techniczny                          :milestone, m6, 2027-01-16, 0d
    Dokumentacja końcowa i prezentacja           :s5a, 2027-01-17, 2027-01-28
    Próba generalna obrony                       :s5b, 2027-01-28, 2027-01-29
    M7 obrona projektu                           :milestone, m7, 2027-01-31, 0d
```

Wykres pokazuje plan. Testy DR-01, DR-02 i SEC wykonano wcześniej: pierwsze dowody są z 12.12.2026, a INT-02 i przegląd konfiguracji — z 27.12.2026.

| Sprint | Okres | Cel sprintu | Odbiór |
|---|---|---|---|
| Sprint 0 | 16.10–29.11.2026 | zatwierdzona koncepcja: karta, architektura, model zagrożeń, backlog, PoC, raport postępu | M2 |
| Sprint 1 | 29.11–11.12.2026 | działające środowisko hybrydowe i pierwszy przepływ end-to-end | M3 |
| Sprint 2 | równolegle do Sprintu 1, do 12.12.2026 | monitoring, alerty, model AI z pierwszą ewaluacją | M4 |
| Sprint 3 | 12.12.2026–15.01.2027 | procedury failover i PITR, kampania testów DR i SEC, pomiary, poprawki | M5 |
| Sprint 4 | 15–16.01.2027 | odbiór prototypu i przegląd konfiguracji | M6 |
| Sprint 5 | 16–31.01.2027 | dokumentacja końcowa, prezentacja, próba generalna | M7 |

## 4. Backlog

Priorytety według [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2): **M** — Must, **S** — Should, **W** — Won't. Szacunek w story points (SP, skala Fibonacciego). Zadania US-60…US-70 to części Should wydzielone z zadań Must (numer w nawiasie); ich punkty mieszczą się w szacunku zadania źródłowego.

**Stan:** „zrealizowane” — wynik jest w repozytorium; „częściowo” — powstała tylko wymieniona część; „niezrealizowane” — zadanie Should, które nie powstało; „poza zakresem” — Won't.

### E0 — Organizacja i dokumentacja

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-01 | Karta projektu, repozytorium, tablica GitHub Projects | M | 2 | LA | M2 | zrealizowane |
| US-02 | Architektura: diagram logiczny, przepływy, granice zaufania, wykaz komponentów | M | 3 | LA | M2 | zrealizowane |
| US-03 | Model zagrożeń STRIDE i analiza ryzyka | M | 5 | SE | M2 | zrealizowane |
| US-04 | Backlog z odpowiedzialnościami i harmonogramem | M | 2 | LA | M2 | zrealizowane |
| US-05 | Dowód wykonalności: replikacja z promocją, kopia do S3 z odtworzeniem i blokadą usuwania ([wyniki](13-dowod-wykonalnosci.md)) | M | 5 | DO | M2 | zrealizowane |
| US-06 | Asynchroniczny raport postępu (październik–listopad) | M | 1 | LA | M2 | zrealizowane ([raport](14-raport-postepu.md)) |
| US-07 | Dziennik decyzji (ADR) aktualizowany co sprint | M | 1 | LA | ciągle | zrealizowane |
| US-08 | Dokumentacja końcowa i deklaracje wkładu | M | 5 | LA | M7 | w odbiorze M7: dokumentacja gotowa, deklaracje wkładu czekają na podpisy |
| US-09 | Prezentacja (22 min), scenariusz demonstracji, nagranie zapasowe | M | 5 | LA | M7 | w odbiorze M7: [scenariusz](M7-obrona.md), [slajdy](../prezentacja/) i nagranie zapasowe gotowe; próba zespołu z zegarem przed obroną |

### E1 — Usługa zamówień

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-10 | API zamówień (bez usuwania, statusy, walidacja, OpenAPI) | M | 5 | LA | M3 | zrealizowane |
| US-11 | `/health/live`, `/health/ready` (kontrola zapisywalności bazy), `/metrics` | M | 2 | LA | M3 | zrealizowane |
| US-12 | Klucze API: uwierzytelnianie kluczem (w bazie tylko skróty) | M | 3 | SE | M3 | zrealizowane |
| US-60 | Zakresy uprawnień kluczy API i odmowy w logach (z US-12) | S | — | SE | M3 | niezrealizowane |
| US-13 | Generator danych syntetycznych i złota suma kontrolna | M | 3 | LA | M3 | zrealizowane |
| US-14 | Laboratoryjne tryby awarii w aplikacji (wyciek pamięci, opóźnienia), aktywne tylko z flagą | W | 2 | LA | — | poza zakresem |
| US-53 | Profil ruchu syntetycznego (Locust) i test PERF-01 — ruch generuje prosty skrypt `loadgen` (`make load`) | W | 3 | LA | — | poza zakresem |

### E2 — Infrastruktura hybrydowa

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-15 | Compose: strefy, sieci według dokumentu 03 (bez `inet-link`), profile, limity zasobów, etykiety | M | 5 | DO | M3 | zrealizowane |
| US-16 | Lokalne CA i certyfikaty z aliasami WAN (skrypt) | M | 3 | SE | M3 | zrealizowane |
| US-17 | Brama HAProxy: TLS, health-check, serwer zapasowy, runtime API, plik stanu, metryki | M | 5 | LA | M3 | zrealizowane |
| US-18 | Łącze WAN `vpn-link` (Toxiproxy); `inet-link` — W | M | 2 | DO | M3 | zrealizowane |
| US-19 | Makefile: init, up, down, seed, status, backup, failover, restore, chaos, test | M | 2 | LA | M3 | zrealizowane |
| US-61 | Makefile: verify, failback, test-dr, reset, rotate-secrets (z US-19) | S | — | LA | M3 | częściowo: `verify` i `test-dr` |

### E3 — Replikacja i kopie zapasowe

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-20 | Replikacja strumieniowa Edge → DR (TLS, slot, hot standby, archive-get) | M | 5 | DO | M3 | zrealizowane |
| US-21 | SeaweedFS: TLS, bucket z wersjonowaniem i Object Lock, tożsamości i klucze | M | 3 | SE | M3 | zrealizowane |
| US-22 | pgBackRest: archiwizacja WAL, kopie pełne i różnicowe, szyfrowanie, harmonogram, retencja w konfiguracji pgBackRest | M | 5 | DO | M3 | zrealizowane |
| US-23 | Skrypt i runbook odtworzenia PITR (RB-02) | M | 5 | SE | M5 | zrealizowane |
| US-62 | Odtworzenie katastroficzne z repozytorium, RB-03 (z US-23) | S | — | SE | M5 | niezrealizowane |
| US-24 | Test integralności kopii na żądanie (RB-05): verify, test odtworzenia, walidacja danych | M | 5 | SE | M5 | zrealizowane |
| US-63 | `backup-verifier` jako usługa: codzienny test odtworzenia DR-06 i metryki (z US-24) | S | — | SE | M5 | niezrealizowane |
| US-25 | Retencja: `backup-maint` i reguły cyklu życia — retencję ustawia pgBackRest (US-22) | W | 2 | DO | — | poza zakresem |

### E4 — Przełączanie i powrót

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-26 | Skrypt failover (odgrodzenie, promocja, weryfikacja, log czasów); wariant planowy RB-01P — W | M | 5 | DO | M5 (PoC: M2) | zrealizowane |
| US-27 | Runbook i skrypt failback (RB-04) | S | 3 | DO | M5 | niezrealizowane |
| US-28 | Automatyczne przełączenie z alertu (z potwierdzeniem) | W | 5 | DO | — | poza zakresem |

### E5 — Bezpieczeństwo

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-29 | Role PostgreSQL i `pg_hba` tylko `hostssl` | M | 3 | SE | M3 | zrealizowane |
| US-30 | Sekrety: Docker secrets, generator, `.gitignore`, gitleaks w pre-commit | M | 2 | SE | M3 | zrealizowane |
| US-31 | Hardening kontenerów (bez roota, read-only, cap_drop, no-new-privileges) | S | 3 | SE | M5 | niezrealizowane |
| US-32 | Testy SEC-01, SEC-02, SEC-04, SEC-06, SEC-09, SEC-10, SEC-12 z dowodami | M | 5 | SE | M5 | zrealizowane |
| US-64 | Testy SEC-03, SEC-05, SEC-07, SEC-08, SEC-11 z dowodami (z US-32) | S | — | SE | M5 | częściowo: SEC-03 w `make test-sec`, SEC-08 w `make audit` |
| US-54 | Izolacja API wewnętrznych SeaweedFS (loopback) i test regresji SEC-12 — ustalenie T-22 z PoC-2, ADR-011 | M | 2 | SE | M3 | zrealizowane |
| US-55 | RB-03: przywracanie poprzednich wersji obiektów repozytorium kontem break-glass po nadpisaniu kluczem zapisu | W | 2 | SE | — | poza zakresem; bazę da się odtworzyć i bez tego ([dokument 06, rozdział 5](06-backup-i-dr.md#5-kopie-zapasowe)) |
| US-33 | Checklista przeglądu konfiguracji przed audytem | M | 2 | SE | M6 | zrealizowane ([dokument 15](15-przeglad-konfiguracji.md)) |

### E6 — Monitoring

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-34 | Prometheus, exportery, sondy blackbox, odbiór remote-write | M | 5 | AM | M4 | zrealizowane |
| US-35 | Agent Alloy dla metryk (jeden dla obu ośrodków; osobny dla DR — W) | M | 3 | AM | M4 | zrealizowane |
| US-65 | Loki i logi kontenerów przez `socket-proxy` (z US-35) | S | — | AM | M4 | niezrealizowane |
| US-36 | Dashboard D1 „Ciągłość działania” jako kod | M | 3 | AM | M4 | zrealizowane |
| US-66 | Dashboardy D2–D4 jako kod (z US-36) | S | — | AM | M4 | niezrealizowane |
| US-37 | Reguły AL-01, AL-02, AL-04, AL-07, AL-11…AL-13 widoczne w Grafanie | M | 3 | SE | M4 | zrealizowane |
| US-67 | Alertmanager, Mailpit, Watchdog, wyciszanie zależne i pozostałe reguły alertów (z US-37) | S | — | SE | M4 | częściowo: reguła AL-16 |

### E7 — AI

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-38 | Scenariusze awarii S1, S5, S6, S7 (chaos) z logiem wstrzyknięć; S2–S4 — W | M | 5 | DO | M4 | zrealizowane |
| US-39 | Zbiór danych: eksport z Prometheusa, generator syntetyczny, etykiety | M | 5 | AM | M4 (start: Sprint 0) | zrealizowane; generator syntetyczny tylko w PoC-3 |
| US-40 | Metoda bazowa B0 (progi); B1 (ekstrapolacja trendu) — W | M | 2 | AM | M4 (start: Sprint 0) | zrealizowane |
| US-41 | Model M1, ewaluacja, karta modelu; M2 (IsolationForest) — W | M | 5 | AM | M4 | zrealizowane |
| US-42 | Usługa `ai-predictor` i alert predykcyjny AL-11 | M | 3 | AM | M4 | zrealizowane |
| US-43 | Dashboard jakości detekcji | W | 3 | AM | — | poza zakresem |
| US-52 | Raport ewaluacji AI (AI-01, AI-02) i ograniczenia | M | 3 | AM | M5 | zrealizowane ([wyniki](08-ai-ml.md#10-wyniki)) |
| US-70 | Test fałszywych alarmów AI-03 i jego raport (z US-52) | S | — | AM | M5 | zrealizowane ([wyniki](08-ai-ml.md#101-ocena-końcowa-na-nowych-przebiegach-us-52)) |

### E8 — Testy odporności i pomiary

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-44 | `rpo-probe`: zapisy kontrolne, sonda, raport RTO/RPO | M | 3 | AM | M5 | zrealizowane |
| US-45 | DR-01 i DR-02 po co najmniej 3 przebiegi z dowodami | M | 5 | DO | M5 | zrealizowane ([wyniki](06-backup-i-dr.md#10-wyniki-pomiarów)) |
| US-68 | DR-01 i DR-02: uzupełnienie do 5 przebiegów (z US-45) | S | — | DO | M5 | zrealizowane 27.12.2026: po 6 przebiegów |
| US-46 | DR-03 (jeden przebieg), DR-04, DR-05 z dowodami | S | 5 | AM | M5 | niezrealizowane |
| US-47 | Lista usterek i działania korygujące | M | 2 | LA | M5 | zrealizowane ([lista](09-plan-testow.md#9-lista-usterek-i-działań-korygujących)) |
| US-51 | Analiza pomiarów RTO/RPO: statystyki, wykresy, tabela w dokumencie 06 | M | 3 | AM | M5 | zrealizowane |
| US-71 | Raport porównawczy: RPO replikacji asynchronicznej przy różnych opóźnieniach łącza WAN (rozszerzenie z katalogu) | S | 2 | DO | M5 | niezrealizowane |

### E9 — CI/CD i powtarzalność

| ID | Zadanie | Prio | SP | Rola | Odbiór | Stan |
|---|---|---|---|---|---|---|
| US-48 | CI: ruff, pytest, walidacja Compose, gitleaks | M | 3 | DO | M5 | zrealizowane |
| US-69 | CI: skan obrazów i akcje przypięte do SHA (z US-48) | S | — | DO | M5 | częściowo: akcje przypięte do SHA |
| US-49 | Test end-to-end w CI (Compose + smoke INT-01) | W | 3 | LA | — | poza zakresem |
| US-50 | Wariant z prawdziwą chmurą (IaC) | W | 8 | DO | — | poza zakresem |

### Obciążenie ról (Must i Should)

| Rola | Story points |
|---|---|
| Lider / architekt | 38 |
| Cloud / DevOps | 45 |
| Security Engineer | 44 |
| AI / Monitoring | 40 |
| **Razem** | **167** (przed ADR-012: 177) |

### Zmiany w GitHub Issues po akceptacji ADR-012

Wprowadzone 07.12.2026: zadania Won't dostały etykietę `prio:wont` i straciły kamień milowy, US-27 zmieniło priorytet z Must na Should, części Should zadań dzielonych trafiły do US-60…US-70, a US-71 dodano jako nowe zadanie.

## 5. Definition of Ready i Definition of Done

**Gotowe do pracy (DoR):** zadanie ma kryterium akceptacji, właściciela, szacunek, znane zależności i przypisany kamień milowy.

**Zrobione (DoD):**

- kod lub konfiguracja w `main` przez pull request z recenzją osoby z innej roli;
- CI zielone (lint, testy, walidacja Compose, gitleaks);
- konfiguracja jako kod — bez ręcznych kroków poza repozytorium;
- testy dodane lub zaktualizowane; dla testów DR i SEC — dowody w `evidence/`;
- dokumentacja zaktualizowana (README, `docs/`, ADR przy istotnej decyzji);
- brak sekretów w repozytorium;
- funkcję da się pokazać na maszynie demonstracyjnej.

## 6. Zasady pracy zespołu

- **GitHub Flow:** gałąź `main` bez bezpośrednich pushy, gałęzie `feat/US-20-replikacja`, `fix/…`, `docs/…`.
- **Pull requesty:** opis, powiązane zadanie (`Closes #20`), co najmniej jedna recenzja osoby z innej roli, zielone CI. Scalanie z zachowaniem autora commitów; współautorstwo przez `Co-authored-by`.
- **Commity:** konwencja Conventional Commits, np. `feat(db): replikacja strumieniowa przez tunel`.
- **Etykiety:** `epic:E3`, `role:devops`, `prio:must`, `defect`.
- **Spotkania:** sprint review = spotkanie z prowadzącym; planowanie sprintu dzień po odbiorze (30 min online); cotygodniowe spotkanie 30 min; codzienna krótka aktualizacja asynchroniczna na kanale zespołu; 15-minutowa retrospektywa po każdym odbiorze.
- **Dziennik decyzji:** każda istotna decyzja techniczna trafia do [dokumentu 11](11-dziennik-decyzji.md) w tym samym pull requeście.
- **Wkład indywidualny:** przypisania zadań, historia repozytorium oraz [deklaracja wkładu](szablony/deklaracja-wkladu.md) każdej osoby.

## 7. Szkic scenariusza demonstracji końcowej (10 min)

Szkic zastąpiły gotowe scenariusze: [docs/M6-audyt.md](M6-audyt.md) — odbiór prototypu i przegląd konfiguracji, [docs/M7-obrona.md](M7-obrona.md) — obrona z 10-minutową demonstracją i planem awaryjnym.
