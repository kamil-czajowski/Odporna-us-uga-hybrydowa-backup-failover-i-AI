# 10. Backlog, odpowiedzialności i harmonogram

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.3 · **Data:** 05.12.2026 · **Właściciel:** Lider/architekt (Bartek Wadas) · **Status:** zakres po M2 zaakceptowany przez zespół 07.12.2026 ([ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2))

Backlog prowadzimy na bieżąco w **GitHub Issues** (zadanie = issue z etykietami epiku, roli i priorytetu; kamienie milowe GitHub = odbiory M2–M7): [lista zadań](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues) · [kamienie milowe](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/milestones). Ten dokument to stan początkowy na odbiór M2; od teraz źródłem prawdy są Issues. Wszystkie zadania są na [tablicy GitHub Projects](https://github.com/users/kamil-czajowski/projects/1): widok „Tablica” (kanban: Backlog → Sprint → W toku → Przegląd → Gotowe) i widok „Lista” z kamieniami milowymi. Na planowaniu sprintu przenosimy wybrane zadania do kolumny „Sprint”.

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
| M2 | 27.11.2026, 18:30–20:45 | diagram, przepływ danych, model zagrożeń, backlog + dowód wykonalności | **25.11.2026, 18:30** | dokumentacja (01–13), wyniki PoC, raport postępu |
| M3 | 11.12.2026, 17:45–20:45 | działające środowisko i pierwszy przepływ end-to-end | 09.12.2026, 17:45 | `make up`, zamówienie przez bramę, replikacja, WAL i kopia w S3, TLS |
| M4 | 12.12.2026, 11:15–14:15 | działająca analityka, alert, metryki jakości | 10.12.2026, 11:15 | dashboard D1, alert reaktywny, rosnące ryzyko AI w scenariuszu S1, wstępna tabela B0/M1 |
| M5 | 15.01.2027, 17:45–20:45 | plan i dowody testów, lista poprawek | 13.01.2027, 17:45 | wyniki DR-01/DR-02 (co najmniej po 3, docelowo po 5 przebiegów), testy SEC, lista usterek |
| M6 | 16.01.2027, 08:00–11:00, sala PN 4p | odbiór prototypu, przegląd konfiguracji | 14.01.2027, 08:00 | pełna demonstracja na maszynie demonstracyjnej, checklista konfiguracji |
| M7 | 31.01.2027, 08:00–11:00 | finalne repozytorium, dokumentacja, prezentacja | 29.01.2027, 08:00 | obrona: 5 min koncepcja, 10 min demo, 7 min pytania |

**Uwaga planistyczna:** M3 i M4 oraz M5 i M6 przypadają dzień po dniu, a terminy udostępnienia artefaktów M4 i M6 wypadają **przed** spotkaniami M3 i M5. Dlatego:

- tor AI/monitoring rusza już w Sprincie 0 (na danych syntetycznych) i biegnie równolegle z infrastrukturą;
- środowisko demonstracyjne musi być gotowe do **08.12.2026**;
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
    M2 przegląd architektury i ryzyka            :milestone, m2, 2026-11-27, 0d
    section Sprint 1 i 2
    Środowisko, sieci, TLS, brama                :s1a, 2026-11-28, 2026-12-08
    Replikacja i pgBackRest                      :s1b, 2026-11-28, 2026-12-08
    Monitoring i AI, tor równoległy              :s2a, 2026-11-28, 2026-12-09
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

| Sprint | Okres | Cel sprintu | Odbiór |
|---|---|---|---|
| Sprint 0 | 16.10–27.11.2026 | zatwierdzona koncepcja: karta, architektura, model zagrożeń, backlog, PoC, raport postępu | M2 |
| Sprint 1 | 27.11–11.12.2026 | działające środowisko hybrydowe i pierwszy przepływ end-to-end | M3 |
| Sprint 2 | równolegle do Sprintu 1, do 12.12.2026 | monitoring, alerty, model AI z pierwszą ewaluacją | M4 |
| Sprint 3 | 12.12.2026–15.01.2027 | procedury failover/PITR/failback, kampania testów DR i SEC, pomiary, poprawki | M5 |
| Sprint 4 | 15–16.01.2027 | odbiór prototypu i przegląd konfiguracji | M6 |
| Sprint 5 | 16–31.01.2027 | dokumentacja końcowa, prezentacja, próba generalna | M7 |

## 4. Backlog

Priorytety MoSCoW: **M** — Must, **S** — Should, **C** — Could, **W** — Won't (tym razem). **M/S** oznacza zadanie dzielone: część Must zostaje w zadaniu, część Should przeszła do osobnego zadania (numer w nawiasie). Szacunek w story points (SP, skala Fibonacciego).

Priorytety zaktualizowaliśmy po M2 według [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2). Zmiany przeniesione do GitHub Issues 07.12.2026 opisuje koniec tego rozdziału.

### E0 — Organizacja i dokumentacja

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-01 | Karta projektu, repozytorium, tablica GitHub Projects | M | 2 | LA | M2 |
| US-02 | Architektura: diagram logiczny, przepływy, granice zaufania, wykaz komponentów | M | 3 | LA | M2 |
| US-03 | Model zagrożeń STRIDE i analiza ryzyka | M | 5 | SE | M2 |
| US-04 | Backlog z odpowiedzialnościami i harmonogramem | M | 2 | LA | M2 |
| US-05 | Dowód wykonalności: replikacja z promocją, kopia do S3 z odtworzeniem i blokadą usuwania ([wyniki](13-dowod-wykonalnosci.md)) | M | 5 | DO | M2 |
| US-06 | Asynchroniczny raport postępu (październik–listopad) | M | 1 | LA | M2 |
| US-07 | Dziennik decyzji (ADR) aktualizowany co sprint | M | 1 | LA | ciągle |
| US-08 | Dokumentacja końcowa i deklaracje wkładu | M | 5 | LA | M7 |
| US-09 | Prezentacja (22 min), scenariusz demonstracji, nagranie zapasowe | M | 5 | LA | M7 |

### E1 — Usługa zamówień

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-10 | API zamówień (bez usuwania, statusy, walidacja, OpenAPI) | M | 5 | LA | M3 |
| US-11 | `/health/live`, `/health/ready` (kontrola zapisywalności bazy), `/metrics` | M | 2 | LA | M3 |
| US-12 | Klucze API: uwierzytelnianie (M); zakresy uprawnień i odmowy w logach (S → US-60) | M/S | 3 | SE | M3 |
| US-13 | Generator danych syntetycznych i złota suma kontrolna | M | 3 | LA | M3 |
| US-14 | Laboratoryjne tryby awarii w aplikacji (wyciek pamięci, opóźnienia), aktywne tylko z flagą | W | 2 | LA | — |
| US-53 | Profil ruchu syntetycznego (Locust) i test PERF-01 — ruch generuje prosty skrypt `loadgen` | W | 3 | LA | — |

### E2 — Infrastruktura hybrydowa

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-15 | Compose: strefy, sieci według dokumentu 03 (bez `inet-link`), profile, limity zasobów, etykiety | M | 5 | DO | M3 |
| US-16 | Lokalne CA i certyfikaty z aliasami WAN (skrypt) | M | 3 | SE | M3 |
| US-17 | Brama HAProxy: TLS, health-check, serwer zapasowy, runtime API, plik stanu, metryki | M | 5 | LA | M3 |
| US-18 | Łącze WAN `vpn-link` (Toxiproxy); `inet-link` — W | M | 2 | DO | M3 |
| US-19 | Makefile: init, up, down, seed, status, backup, failover, restore, chaos, test (M); verify, failback, test-dr, reset, rotate-secrets (S → US-61) | M/S | 2 | LA | M3 |

### E3 — Replikacja i kopie zapasowe

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-20 | Replikacja strumieniowa Edge → DR (TLS, slot, hot standby, archive-get) | M | 5 | DO | M3 |
| US-21 | SeaweedFS: TLS, bucket z wersjonowaniem i Object Lock, tożsamości i klucze | M | 3 | SE | M3 |
| US-22 | pgBackRest: archiwizacja WAL, kopie pełne i różnicowe, szyfrowanie, harmonogram, retencja w konfiguracji pgBackRest | M | 5 | DO | M3 |
| US-23 | Skrypt i runbook odtworzenia PITR RB-02 (M); odtworzenie katastroficzne RB-03 (S → US-62) | M/S | 5 | SE | M5 |
| US-24 | Test integralności na żądanie RB-05: verify, test odtworzenia, walidacja danych (M); `backup-verifier` jako usługa z codziennym testem i metrykami (S → US-63) | M/S | 5 | SE | M5 |
| US-25 | Retencja: `backup-maint` i reguły cyklu życia — retencję ustawia pgBackRest (US-22) | W | 2 | DO | — |

### E4 — Przełączanie i powrót

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-26 | Skrypt failover (odgrodzenie, promocja, weryfikacja, log czasów); wariant planowy RB-01P — W | M | 5 | DO | M5 (PoC: M2) |
| US-27 | Runbook i skrypt failback (RB-04) | S | 3 | DO | M5 |
| US-28 | Automatyczne przełączenie z alertu (z potwierdzeniem) | W | 5 | DO | — |

### E5 — Bezpieczeństwo

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-29 | Role PostgreSQL i `pg_hba` tylko `hostssl` | M | 3 | SE | M3 |
| US-30 | Sekrety: Docker secrets, generator, `.gitignore`, gitleaks w pre-commit | M | 2 | SE | M3 |
| US-31 | Hardening kontenerów (bez roota, read-only, cap_drop, no-new-privileges) | S | 3 | SE | M5 |
| US-32 | Testy SEC-01, SEC-02, SEC-04, SEC-06, SEC-09, SEC-10, SEC-12 z dowodami (M); SEC-03, SEC-05, SEC-07, SEC-08, SEC-11 (S → US-64) | M/S | 5 | SE | M5 |
| US-54 | Izolacja API wewnętrznych SeaweedFS (loopback) i test regresji SEC-12 — ustalenie T-22 z PoC-2, ADR-011 | M | 2 | SE | M3 |
| US-55 | RB-03: przywracanie poprzednich wersji obiektów repozytorium kontem break-glass po nadpisaniu kluczem zapisu | W | 2 | SE | — |
| US-33 | Checklista przeglądu konfiguracji przed audytem | M | 2 | SE | M6 |

### E6 — Monitoring

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-34 | Prometheus, exportery, sondy blackbox, odbiór remote-write | M | 5 | AM | M4 |
| US-35 | Jeden agent Alloy dla metryk (M); Loki i logi kontenerów przez `socket-proxy` (S → US-65); osobny agent dla DR — W | M/S | 3 | AM | M4 |
| US-36 | Dashboard D1 „Ciągłość działania” jako kod (M); dashboardy D2–D4 (S → US-66) | M/S | 3 | AM | M4 |
| US-37 | Reguły AL-01, AL-02, AL-04, AL-07, AL-11…AL-13 widoczne w Grafanie (M); Alertmanager, Mailpit, Watchdog, wyciszanie zależne, pozostałe reguły (S → US-67) | M/S | 3 | SE | M4 |

### E7 — AI

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-38 | Scenariusze awarii S1, S5, S6, S7 (chaos) z logiem wstrzyknięć; S2–S4 — W | M | 5 | DO | M4 |
| US-39 | Zbiór danych: eksport z Prometheusa, generator syntetyczny, etykiety | M | 5 | AM | M4 (start: Sprint 0) |
| US-40 | Metoda bazowa B0 (progi); B1 (ekstrapolacja trendu) — W | M | 2 | AM | M4 (start: Sprint 0) |
| US-41 | Model M1, ewaluacja, karta modelu; M2 (IsolationForest) — W | M | 5 | AM | M4 |
| US-42 | Usługa `ai-predictor` i alert predykcyjny AL-11 | M | 3 | AM | M4 |
| US-43 | Dashboard jakości detekcji | W | 3 | AM | — |
| US-52 | Raport ewaluacji AI: AI-01, AI-02 i ograniczenia (M); AI-03 (S → US-70) | M/S | 3 | AM | M5 |

### E8 — Testy odporności i pomiary

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-44 | `rpo-probe`: zapisy kontrolne, sonda, raport RTO/RPO | M | 3 | AM | M5 |
| US-45 | DR-01 i DR-02 po co najmniej 3 przebiegi z dowodami (M); po 5 przebiegów (S → US-68) | M/S | 5 | DO | M5 |
| US-46 | DR-03 (jeden przebieg), DR-04, DR-05 z dowodami | S | 5 | AM | M5 |
| US-47 | Lista usterek i działania korygujące | M | 2 | LA | M5 |
| US-51 | Analiza pomiarów RTO/RPO: statystyki, wykresy, tabela w dokumencie 06 | M | 3 | AM | M5 |
| US-71 | Raport porównawczy: RPO replikacji asynchronicznej przy różnych opóźnieniach łącza WAN (rozszerzenie z katalogu) | S | 2 | DO | M5 |

### E9 — CI/CD i powtarzalność

| ID | Zadanie | Prio | SP | Rola | Odbiór |
|---|---|---|---|---|---|
| US-48 | CI: ruff, pytest, walidacja Compose, gitleaks (M); skan obrazów, akcje przypięte do SHA (S → US-69) | M/S | 3 | DO | M5 |
| US-49 | Test end-to-end w CI (Compose + smoke INT-01) | W | 3 | LA | — |
| US-50 | Wariant z prawdziwą chmurą (IaC) | W | 8 | DO | — |

### Obciążenie ról (Must i Should)

| Rola | Story points | Uwagi |
|---|---|---|
| Lider / architekt | 38 (było 46) | w tym dokumentacja i prezentacja; bez US-14, US-49, US-53 |
| Cloud / DevOps | 45 (było 45) | bez US-25; z US-71 (raport porównawczy, Should) |
| Security Engineer | 44 (było 46) | w tym US-54 z ustaleń PoC; bez US-55 |
| AI / Monitoring | 40 (było 40) | szczyt pracy przed M4 |
| **Razem** | **167 (było 177)** | |

Suma obejmuje całe zadania dzielone (M/S). Część Must jest wyraźnie mniejsza; punkty zadań US-60…US-70 szacują ich właściciele przy planowaniu sprintu.

### Zmiany w GitHub Issues po akceptacji ADR-012

Wykonane 07.12.2026, po akceptacji decyzji przez zespół:

1. **Won't** — etykieta `prio:wont`, usunięcie kamienia milowego, komentarz z odnośnikiem do ADR-012: US-14, US-25, US-28, US-43, US-49, US-53, US-55 (US-50 ma już `prio:wont`).
2. **Must → Should** — zmiana etykiety na `prio:should`: US-27.
3. **Zadania dzielone (M/S)** — w zadaniu zostaje część Must (zmiana tytułu według tabeli powyżej); część Should trafiła do nowego zadania z `prio:should`, tą samą rolą, osobą i kamieniem milowym: US-12 → US-60, US-19 → US-61, US-23 → US-62, US-24 → US-63, US-32 → US-64, US-35 → US-65, US-36 → US-66, US-37 → US-67, US-45 → US-68, US-48 → US-69, US-52 → US-70. Nowe zadania są na tablicy w kolumnie Backlog.
4. **Zmieniony tytuł bez wydzielania** (usunięta część Won't; w US-22 dopisana retencja, w US-46 jeden przebieg DR-03): US-15, US-18, US-22, US-26, US-38, US-40, US-41, US-46.
5. **Nowe zadanie (Should):** US-71 — raport porównawczy RPO a opóźnienie łącza WAN, kamień milowy M5, rola DevOps.

## 5. Definition of Ready i Definition of Done

**Gotowe do pracy (DoR):** zadanie ma kryterium akceptacji, właściciela, szacunek, znane zależności i przypisany kamień milowy.

**Zrobione (DoD):**

- kod lub konfiguracja w `main` przez pull request z recenzją osoby z innej roli;
- CI zielone (lint, testy, gitleaks, skan obrazów);
- konfiguracja jako kod — bez ręcznych kroków poza repozytorium;
- testy dodane lub zaktualizowane; dla testów DR i SEC — dowody w `evidence/`;
- dokumentacja zaktualizowana (README, `docs/`, ADR przy istotnej decyzji);
- brak sekretów w repozytorium;
- funkcję da się pokazać na maszynie demonstracyjnej.

## 6. Zasady pracy zespołu

- **GitHub Flow:** chroniona gałąź `main` (bez bezpośrednich pushy), gałęzie `feat/US-20-replikacja`, `fix/…`, `docs/…`.
- **Pull requesty:** opis, powiązane zadanie (`Closes #20`), co najmniej jedna recenzja osoby z innej roli, zielone CI. Squash merge z zachowaniem autora; współautorstwo przez `Co-authored-by`.
- **Commity:** konwencja Conventional Commits, np. `feat(db): replikacja strumieniowa przez tunel`.
- **Etykiety:** `epic:E3`, `role:devops`, `prio:must`, `defect`.
- **Spotkania:** sprint review = spotkanie z prowadzącym; planowanie sprintu dzień po odbiorze (30 min online); cotygodniowe spotkanie 30 min (termin do ustalenia przez zespół); codzienna krótka aktualizacja asynchroniczna na kanale zespołu; 15-minutowa retrospektywa po każdym odbiorze.
- **Dziennik decyzji:** każda istotna decyzja techniczna trafia do [dokumentu 11](11-dziennik-decyzji.md) w tym samym pull requeście.
- **Wkład indywidualny:** przypisania zadań, historia commitów i recenzji oraz [deklaracja wkładu](szablony/deklaracja-wkladu.md) każdej osoby.

## 7. Szkic scenariusza demonstracji końcowej (10 min)

| Czas | Część | Co widać |
|---|---|---|
| 0:00–1:00 | Stan normalny | dashboard D1: oba ośrodki zdrowe, opóźnienie replikacji bliskie zeru, świeże kopie, udany test odtworzenia |
| 1:00–4:00 | Wczesne ostrzeganie | scenariusz S1 w trybie skróconym: ryzyko AI rośnie, alert AL-11 w Grafanie (w Mailpit, jeśli zrealizujemy Should) przed awarią; reguły progowe B0 odpalają później lub wcale |
| 4:00–7:00 | Przełączenie na żywo | `make chaos S=S5` → alert → `make failover` → usługa wraca w DR; RTO i RPO wyliczone na ekranie |
| 7:00–9:00 | Odporność kopii | próba usunięcia kopii kluczem zapisu kończy się odmową; PITR po symulacji ransomware (nagranie, bo trwa dłużej) |
| 9:00–10:00 | Wyniki | tabela RTO/RPO ze wszystkich przebiegów, porównanie AI z metodą bazową B0, ograniczenia |

Plan awaryjny: nagranie całej demonstracji i zrzuty dashboardów z kampanii testów.
