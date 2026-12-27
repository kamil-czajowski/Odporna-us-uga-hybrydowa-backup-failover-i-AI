# 09. Plan testów i materiały dowodowe

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Security Engineer (testy DR: Cloud/DevOps) · **Status:** wersja końcowa (M7); wyniki — [rozdział 10](#10-wyniki-końcowe)

## 1. Cel i zakres

Plan potwierdza, że FENIKS spełnia wymagania FR, SR i NFR z [dokumentu 02](02-wymagania.md), a zwłaszcza kryteria odbioru tematu 07: **dwa testy odtworzenia/przełączenia, zmierzone czasy, opis ograniczeń i alert predykcyjny**. Obejmuje testy funkcjonalne, integracyjne, wydajnościowe, testy DR, bezpieczeństwa, monitoringu i ewaluację AI.

## 2. Strategia

| Poziom | Narzędzia | Automatyzacja | Gdzie uruchamiane |
|---|---|---|---|
| Funkcjonalne (FUN) | pytest | pełna | laptop, CI |
| Integracyjne (INT) | skrypty na działającym środowisku, pytest dla konfiguracji Compose | pełna (INT-01), jednym poleceniem (INT-02) | laptop, pusty Docker w kontenerze; w CI tylko konfiguracja |
| Wydajnościowe (PERF) | `docker stats` | ręczna | maszyna demonstracyjna |
| Odporność (DR) | skrypty chaos, runbooki, `rpo-probe` | w kampanii (`make test-dr`) pełna — skrypt przełącza zaraz po alercie AL-02; na pokazie decyzję podejmuje operator | laptop, maszyna demonstracyjna |
| Bezpieczeństwo (SEC) | `make test-sec`, `make audit`, pytest, gitleaks | pełna dla testów Must | laptop; SEC-06 i konfiguracja SEC-12 także w CI |
| Monitoring (MON) | wywołanie warunków alertów, Prometheus i Grafana | półautomatyczna | laptop |
| AI | skrypty ewaluacji, scenariusze chaos | pełna (AI-01, AI-03), półautomatyczna (AI-02) | laptop, maszyna demonstracyjna |

Testy wykonujemy wyłącznie w izolowanym laboratorium, na danych syntetycznych (zasady w [dokumencie 05](05-bezpieczenstwo.md), rozdział 11).

## 3. Środowiska testowe

| Środowisko | Opis | Zastosowanie |
|---|---|---|
| Laptop deweloperski | dowolny laptop zespołu, Docker Desktop lub Docker Engine | testy FUN, SEC, rozwój |
| Maszyna demonstracyjna | wyznaczony laptop (16 GB RAM, Docker ≥ 6 GB), obrazy pobrane wcześniej, bez usypiania | kampania DR, PERF, MON, AI-02, audyt M6, obrona M7 |
| CI (GitHub Actions) | runner Linux, brak sekretów produkcyjnych (sekrety generowane w zadaniu) | ruff, FUN, testy części AI, walidacja Compose, SEC-06 |
| Izolowane laboratorium | kontener `docker:dind` z pustym Dockerem (`tests/infra/int-02.sh --kontener`) | INT-02 i regresja przed M6 |

## 4. Dane testowe

- Baza: dane syntetyczne z generatora (ziarno 42) — ok. 2000 klientów, 500 produktów, 200 tys. zamówień; złota suma kontrolna danych historycznych zapisana po wygenerowaniu.
- Ruch: generator [`scripts/loadgen.py`](../scripts/loadgen.py) (`make load`) — klienci ACME, 4 odczyty na 1 nowe zamówienie. Kampanie DR i AI działały bez niego: zapisy tworzy w nich `rpo-probe` i generator WAL scenariuszy.
- Zapisy kontrolne: `rpo-probe`, 1 zapis/s.
- Klucze API, hasła i certyfikaty: generowane przez `make init`, wyłącznie lokalnie.

## 5. Kryteria wejścia i wyjścia

**Wejście do kampanii DR:** środowisko startuje przez `make up` bez błędów; INT-01 zaliczony; `rpo-probe` działa; zegar maszyny zsynchronizowany; świeża kopia pełna; dashboard D1 pokazuje stan normalny.

**Wyjście (odbiór M5):** wszystkie testy Must wykonane; brak otwartych usterek krytycznych; usterki wysokie mają plan korekty z terminem; dowody każdego przebiegu w `evidence/`; tabela wyników RTO/RPO w [dokumencie 06](06-backup-i-dr.md) uzupełniona.

## 6. Katalog testów

Priorytety według [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2):

- **Must:** FUN-01…FUN-05, INT-01, INT-02, PERF-02, DR-01 i DR-02 (co najmniej po 3 przebiegi), SEC-01, SEC-02, SEC-04, SEC-06, SEC-09, SEC-10, SEC-12, MON-01 (dla reguł Must), AI-01, AI-02.
- **Should — wykonane:** DR-01 i DR-02 po 6 przebiegów zamiast 3, SEC-03, SEC-08, AI-03.
- **Should — niewykonane:** DR-03, DR-04, DR-05, DR-06, SEC-05, SEC-07, SEC-11, MON-02. Opisy w tabelach zostają jako plan rozszerzenia.
- **Won't:** PERF-01.

### Funkcjonalne, integracyjne i wydajnościowe

| ID | Test | Wymaganie | Typ | Kroki (skrót) | Kryterium zaliczenia | Właściciel | Odbiór |
|---|---|---|---|---|---|---|---|
| FUN-01 | Tworzenie i odczyt zamówienia | FR-01 | auto | `POST /api/v1/orders` kluczem z `orders:write` → 201; `GET` → te same dane; błędne dane → 422 | wszystkie asercje | Lider | M3 |
| FUN-02 | Zmiana statusu | FR-01 | auto | przejścia new → confirmed → shipped oraz anulowanie; przejście niedozwolone → 409 | wszystkie asercje | Lider | M3 |
| FUN-03 | Brak usuwania | FR-01, SR-03 | auto | `DELETE` w API → 405; `DELETE` w SQL jako `app_rw` → brak uprawnień | oba odrzucone | Security | M3 |
| FUN-04 | Endpointy zdrowia | FR-01, FR-06 | auto | `/health/ready` = 200 na bazie głównej, 503 na bazie w trybie odtwarzania | zgodnie z opisem | Lider | M3 |
| FUN-05 | Powtarzalność generatora | FR-02 | auto | dwa uruchomienia z ziarnem 42 | identyczna złota suma kontrolna | Lider | M3 |
| INT-01 | Przepływ end-to-end | FR-03, FR-04 | auto | zamówienie przez bramę → widoczne w replice → segment WAL w S3 → `pgbackrest info` pokazuje kopię; skrypt [`tests/infra/check-e2e.sh`](../tests/infra/check-e2e.sh) | replika ≤ 5 s, WAL w S3 ≤ 2 min, kopia obecna | DevOps | M3 |
| INT-02 | Odtworzenie środowiska na czystej maszynie | NFR-07 | auto | [`tests/infra/int-02.sh`](../tests/infra/int-02.sh): klon repozytorium, `make init`, `make up`, `make seed`, INT-01; kontrola, czy działają wszystkie usługi, po starcie i na końcu | ≤ 15 min, INT-01 zaliczony, wszystkie usługi działają | Lider | M6 |
| PERF-01 | Wydajność bazowa i profil ruchu — **Won't (ADR-012)** | NFR-10 | — | 20 żądań/s przez 10 min | p95 ≤ 300 ms, błędy < 0,1% | — | — |
| PERF-02 | Zużycie zasobów | NFR-08 | auto | `docker stats` dla profili core, monitoring, ai i test; powtarza go `make audit` (K-08) | łącznie ≤ 6 GB RAM | DevOps | M3 |

### Odporność (DR)

| ID | Test | Wymaganie | Powtórzenia | Kroki (skrót) | Kryterium zaliczenia | Właściciel | Odbiór |
|---|---|---|---|---|---|---|---|
| DR-01 | **Przełączenie po awarii ośrodka (S5)** — test odbiorczy nr 1 | FR-06, NFR-01, NFR-02 | ≥ 3 (docelowo 5) | ruch i zapisy kontrolne → `make chaos S=S5` → alert → `make failover` → raport | każdy przebieg: usługa przywrócona; RTO całkowite ≤ 5 min, techniczne ≤ 60 s; RPO ≤ 30 s | DevOps | M5 |
| DR-02 | **Odtworzenie PITR po uszkodzeniu logicznym (S6)** — test odbiorczy nr 2 | FR-05, NFR-03, NFR-04 | ≥ 3 (docelowo 5) | `make chaos S=S6` → RB-02 → walidacja danych → raport | każdy przebieg: dane sprzed incydentu odtworzone, złota suma zgodna, RTO ≤ 30 min, RPO ≤ 5 min | DevOps (procedurę przygotowuje Security — test wykonuje inna osoba niż autor) | M5 |
| DR-03 | Odtworzenie wyłącznie z repozytorium | FR-05, SR-06 | 1 | usunięcie obu baz → RB-03 z hasłem szyfrowania z depozytu | przebieg zaliczony, RTO ≤ 60 min, RPO ≤ 5 min | AI/Monitoring | M5 |
| DR-04 | Przerwa łącza WAN | FR-03 | ≥ 2 | odcięcie `vpn-link` na 10 min → obserwacja alertów → przywrócenie łącza | AL-04…AL-07 odpalają w czasie; replika nadrabia bez przebudowy; brak utraty danych | AI/Monitoring | M5 |
| DR-05 | Planowy powrót do Edge | FR-07 | ≥ 2 | po DR-01: RB-04 | RPO = 0, niedostępność ≤ 60 s | AI/Monitoring | M5 |
| DR-06 | Codzienny test odtworzenia | SR-07 | codziennie | `backup-verifier` według harmonogramu | 100% sukcesów od M4; wynik widoczny na D1 | Security | M4–M5 |

### Bezpieczeństwo (SEC)

| ID | Test | Wymaganie | Typ | Kroki (skrót) | Kryterium zaliczenia | Właściciel | Odbiór |
|---|---|---|---|---|---|---|---|
| SEC-01 | Uwierzytelnianie i zakresy API | SR-02, SR-03 | auto | brak klucza → 401; zły klucz → 401; klucz `orders:read` na `POST` → 403 (wymuszanie zakresów — US-60, Should według ADR-012); `/lab/*` i `/metrics` przez bramę → odrzucone; 401 i blokadę ścieżek sprawdza [`tests/infra/check-e2e.sh`](../tests/infra/check-e2e.sh) | zgodnie z opisem | Security | M3 |
| SEC-02 | Klucz zapisu nie zniszczy kopii | SR-04, SR-05 | auto | kluczem `pgbr-writer-edge`: usunięcie wersji → AccessDenied; nadpisanie → poprzednia wersja dostępna; usunięcie bez wersji → tylko znacznik; odtworzenie nadal działa | wszystkie warunki | Security | M3 |
| SEC-03 | Segmentacja aplikacji | SR-09, SR-04 | auto | z `app-primary` i `app-standby`: połączenie z `object-storage:8333`, `vpn-link`, bazą drugiego ośrodka | brak łączności we wszystkich przypadkach | Security | M3 |
| SEC-04 | Ochrona replikacji | SR-01, SR-03 | auto | replikacja z nieuprawnionego kontenera; `sslmode=disable`; certyfikat z niezgodną nazwą | wszystkie próby odrzucone | Security | M3 |
| SEC-05 | Wykrycie uszkodzenia kopii | SR-07 | półauto | kontem break-glass zmiana bajtów w pliku kopii (nowa wersja obiektu) → `pgbackrest verify` → AL-09 | uszkodzenie wykryte i zaalarmowane | Security | M5 |
| SEC-06 | Blokada sekretów | SR-08 | auto | commit z fałszywym kluczem; test [`tests/security/test_sec06_gitleaks.py`](../tests/security/test_sec06_gitleaks.py), hook w [`.pre-commit-config.yaml`](../.pre-commit-config.yaml) | pre-commit i CI blokują | Security | M3 |
| SEC-07 | Skan obrazów | SR-12 | auto | obraz testowy ze znaną podatnością krytyczną | pipeline zatrzymany | DevOps | M5 |
| SEC-08 | Ekspozycja portów | SR-09, SR-12 | auto | skan portów z sieci klienta i z interfejsu hosta innego niż loopback — kontrole K-06 i K-12 w `make audit` | z sieci klienta tylko 443 bramy; na hoście porty wyłącznie na 127.0.0.1 | Security | M5 |
| SEC-09 | Brak split-brain | SR-11 | półauto | po DR-01 uruchomienie starego `db-primary` i `app-primary` (automatycznie w każdym przebiegu [`scripts/dr_test.py`](../scripts/dr_test.py)) | brak ruchu do Edge (MAINT), brak zapisów na starym primary | DevOps | M5 |
| SEC-10 | Poufność kopii | SR-06 | auto | pobranie obiektu kopii kluczem `pgbr-reader` i próba odczytu bez hasła szyfrowania | treść nieczytelna | Security | M3 |
| SEC-11 | Tunel przenosi tylko TLS | SR-01 | półauto | przechwycenie ruchu w przestrzeni sieciowej `vpn-link` (tcpdump) | brak czytelnych danych SQL i S3 | Security | M5 |
| SEC-12 | Izolacja API wewnętrznych magazynu kopii (T-22) | SR-05, SR-09 | auto | z `net-vpn-cloud` i `net-dr-vault`: połączenia z portami 8888, 9333, 8080, 18888, 19333 `object-storage`; zwykłe HTTP na 8333; regresja: `poc/poc2-kopie-s3/eksperyment-filer.sh` na konfiguracji docelowej | brak łączności z API wewnętrznymi; S3 wyłącznie przez HTTPS | Security | M3 |

Testy SEC Must na żywym środowisku (SEC-01, SEC-02, SEC-04, SEC-10, SEC-12) i SEC-03 uruchamia `make test-sec` ([`tests/security/check-sec.sh`](../tests/security/check-sec.sh), dowody w `evidence/SEC/<czas>`); SEC-06 — pytest, SEC-09 — w przebiegach DR-01.

Odtworzenie po ukryciu wszystkich kopii (ostatni warunek SEC-02) sprawdza osobny test [`tests/security/kopia_po_ataku.py`](../tests/security/kopia_po_ataku.py). Nie ma go w `make test-sec`, bo zostawia środowisko bez widocznych kopii.

Wersje wstępne testów SEC-02, SEC-04, SEC-10 i SEC-12 powstały w dowodzie wykonalności 23.11.2026 ([dokument 13](13-dowod-wykonalnosci.md)); na docelowym środowisku zastępuje je `make test-sec`.

### Monitoring i AI

| ID | Test | Wymaganie | Typ | Kroki (skrót) | Kryterium zaliczenia | Właściciel | Odbiór |
|---|---|---|---|---|---|---|---|
| MON-01 | Czas wykrycia i dostarczenia alertów | FR-09, NFR-05 | półauto | wywołanie warunku reguł Must (AL-01, AL-02, AL-04, AL-07); w zakresie Should także AL-03, AL-05, AL-08, AL-09 | AL-01/AL-02 aktywne ≤ 60 s od awarii; pozostałe w czasie wynikającym z reguły | AI/Monitoring | M4 |
| MON-02 | Watchdog i niezależność monitoringu | T-15 | półauto | awaria Edge; obserwacja Watchdog i alertów | alerty dostarczane, Watchdog nieprzerwanie | AI/Monitoring | M4 |
| AI-01 | Ewaluacja offline | FR-10, NFR-06 | auto | B0 i M1 na odłożonych przebiegach; metryki z przedziałami ufności | raport wygenerowany, porównanie z celami NFR-06 | AI/Monitoring | M4 (wstępnie), M5 |
| AI-02 | Alert predykcyjny na żywo | FR-10 | półauto, ≥ 3 | scenariusz S1 na maszynie demonstracyjnej, równolegle reguły B0 | AL-11 przed awarią; wyprzedzenie zmierzone i porównane z B0 | AI/Monitoring | M4 |
| AI-03 | Fałszywe alarmy | NFR-06 | auto | 2 h ruchu normalnego ze zdarzeniami S7 | 0 epizodów AL-11 (zgodnie z celem ≤ 2 na 24 h). 0 epizodów w 2 h nie potwierdza celu statystycznie (95% CI do ok. 44 na 24 h), dlatego wynik podajemy z przedziałem ufności | AI/Monitoring | M5 |

## 7. Harmonogram testów

| Odbiór | Testy |
|---|---|
| M3 (11.12.2026) | FUN-01…FUN-05, INT-01, PERF-02, SEC-01, SEC-02, SEC-04, SEC-06, SEC-10, SEC-12 |
| M4 (12.12.2026) | MON-01, AI-01 (wstępnie), AI-02 (Should: MON-02, start DR-06) |
| M5 (15.01.2027) | DR-01, DR-02, SEC-09, AI-01, AI-02 (Should niewykonane: DR-03…DR-05, SEC-05, SEC-07, SEC-11) |
| M6 (16.01.2027) | INT-02 oraz regresja kluczowych testów (INT-01, DR-01, DR-02, testy SEC z SEC-03, przegląd konfiguracji z SEC-08); wykonana 27.12.2026 w izolowanym laboratorium, do powtórzenia na maszynie demonstracyjnej |
| M7 (31.01.2027) | demonstracja na żywo: fragment AI-02, DR-01, SEC-02 |

Pierwszą serię DR-01 i DR-02 wykonaliśmy 12.12.2026, a drugą i regresję przed M6 — 27.12.2026.

## 8. Materiały dowodowe

Każdy przebieg testu DR, SEC (półautomatycznego) i AI-02 zostawia katalog w `evidence/`:

```text
evidence/
└── DR-01/
    └── 2026-12-27T12-01-22Z/
        ├── report.json     # T_fail, T_detect, T_decision, T_restored, RTO, RPO, utracone zapisy, wynik
        ├── timeline.jsonl  # kroki skryptu: kto, kiedy, co, wynik
        ├── probe.jsonl     # zapisy kontrolne rpo-probe
        ├── alerts.json     # eksport alertów z Prometheusa
        ├── chaos/, rb01/   # log wstrzyknięcia awarii i raport procedury przełączenia
        ├── logs.txt        # logi kontenerów z okna testu
        └── SHA256SUMS      # sumy kontrolne powyższych plików
```

- Testy pytest zostawiają logi w CI (GitHub Actions).
- Dowody trafiają do repozytorium w osobnych commitach (`test(evidence): …`), co utrwala ich integralność.
- Raporty z serii: [`evidence/DR-analiza/`](../evidence/DR-analiza/) (statystyki RTO/RPO z `make dr-report`) i [`evidence/US-52/`](../evidence/US-52/) (AI); pusty szablon raportu: [`szablony/raport-testu-dr.md`](szablony/raport-testu-dr.md).

## 9. Lista usterek i działań korygujących

**Ważność:** krytyczna — uniemożliwia MVP lub narusza bezpieczeństwo kopii/danych; wysoka — niespełniony cel RTO/RPO lub niezaliczony test SEC; średnia — istnieje obejście; niska — kosmetyka lub dokumentacja.

Poniższa tabela jest pełnym zestawieniem na odbiór M6; żadna usterka nie pozostaje otwarta. Kolumna „Właściciel” wskazuje rolę odpowiedzialną za obszar, autora poprawki pokazuje historia Git.

| ID | Data | Test | Opis | Ważność | Właściciel | Działanie korygujące | Status | Data zamknięcia | Dowód weryfikacji |
|---|---|---|---|---|---|---|---|---|---|
| D-01 | 23.11.2026 | PoC-2 (S3-SEG-01) | SeaweedFS w trybie `weed server` wystawia nieuwierzytelnione API filera, mastera i wolumenów na adresie kontenera; przez filer można usunąć wersję kopii chronioną Object Lock (T-22) | krytyczna | Security | wewnętrzne API związane z 127.0.0.1, na zewnątrz tylko S3 przez HTTPS (ADR-011); test SEC-12 | zamknięta | 09.12.2026 | `evidence/poc/PoC-2/2026-11-23-ustalenie-filer/`; SEC-12 na docelowym środowisku |
| D-02 | 12.12.2026 | M4 (próba `make demo`) | W nakładce S1 (`chaos/compose.s1.yml`) katalog `pg_wal` bazy Edge leży na wolumenie tmpfs: każde zatrzymanie kontenerów lub Dockera kasuje WAL i `db-primary` kończy się PANIC „could not locate a valid checkpoint record” | średnia (tylko środowisko pokazu S1; obejście: `make demo` od nowa) | DevOps | 13.12.2026: [`wal-tmpfs-entrypoint.sh`](../db/scripts/wal-tmpfs-entrypoint.sh) w nakładce — kopia pg_wal na wolumen `edge-wal-kopia` zaraz po punkcie kontrolnym zamknięcia (archiwizator wiszący na tunelu nie blokuje kopii), przywrócenie przy starcie z pustym tmpfs; `make demo` zapisuje tryb stosu w `.env`, doszły `make stop` / `make start`; nie obejmuje twardego zabicia (`docker kill`) | zamknięta | 13.12.2026 | stop → pusty tmpfs → start, dane zachowane; archiwizator wiszący, SIGKILL po 10 s → kopia jest, dane zachowane; kill → komunikat, bez fałszywej kopii |
| D-03 | 27.12.2026 | próby przed M6 | Po nagłej awarii Edge pierwsze żądania klienta czekały na odpowiedź 503 nawet 20 s, bo brama ponawiała połączenia do nieistniejącego kontenera | średnia | DevOps | `timeout connect 2s`, jedno ponowienie i `option redispatch` w `gateway/haproxy.cfg`; test regresji | zamknięta | 27.12.2026 | [`evidence/D-03/`](../evidence/D-03/): najdłuższe oczekiwanie 20,0 s → 4,0 s, żądania dłuższe niż 5 s: 43 → 0 |
| D-04 | 13.12.2026 | próba pokazu M5 | Pasek „Ośrodek, który potwierdza zapisy kontrolne” na D1 był zawsze zielony, także przy braku zapisów i po przejściu na DR | niska | AI/Monitoring | stałe kolory stanów EDGE, BRAK i DR; próg ryzyka AI na wykresie = θ z karty modelu; test regresji | zamknięta | 27.12.2026 | [zrzut D1 z próby M6](../evidence/M6/2026-12-27T15-49-19Z/d1-po-przelaczeniu.png): EDGE zielony, BRAK czerwony, DR pomarańczowy |
| D-05 | 27.12.2026 | US-33 (K-27, K-29) | PostgreSQL nie zapisywał zmian danych ani rozłączeń, choć opisuje to dokument 05 i wymaga SR-10 | średnia | Security | `log_statement = 'mod'`, `log_disconnections`, zapytania > 500 ms; skróty kluczy API przy zapisie nie trafiają do logu (wyjątek przy wolnym odczycie: D-17); test regresji | zamknięta | 27.12.2026 | K-29: zmiana danych widoczna w logu z czasem, rolą i bazą; K-17: brak sekretów w logach |
| D-06 | 27.12.2026 | INT-02 | `make up` bez pliku `.env` uruchamiał tylko profil `core`, bez monitoringu. Po `make demo` plik `.env` zostaje na dysku, więc błąd wyszedł dopiero na czystej maszynie; powstał przy naprawie D-02 | średnia (obejście: `COMPOSE_PROFILES=core,monitoring make up`) | DevOps | domyślne profile w `Makefile`, INT-02 sprawdza listę działających usług; test regresji | zamknięta | 27.12.2026 | [`evidence/INT-02/`](../evidence/INT-02/), krok `uslugi` |
| D-07 | 27.12.2026 | US-33 (K-41) | Dashboard D1 nie pokazywał wieku kopii ani wyniku testu odtworzenia, których wymaga FR-08 | średnia | AI/Monitoring | metryki z `pgbackrest info` i z RB-05, trzy nowe panele D1 | zamknięta | 27.12.2026 | K-41: dane dla wszystkich pięciu elementów FR-08 |
| D-08 | 27.12.2026 | US-33 | Dokumentacja opisywała elementy, których nie ma (m.in. Loki, Alertmanager, Mailpit, `socket-proxy`, role w Grafanie, `/lab/*`, HSTS, codzienny test odtworzenia) | niska | Lider | dokumenty 01–12 i README doprowadzone do stanu faktycznego; elementy niezrealizowane oznaczone | zamknięta | 27.12.2026 | [dokument 15](15-przeglad-konfiguracji.md) |
| D-09 | 27.12.2026 | przegląd zakresu Must (ADR-012) | Brakowało generatora ruchu `loadgen` — istniał tylko jego klucz API | niska | Lider | [`scripts/loadgen.py`](../scripts/loadgen.py), `make load` | zamknięta | 27.12.2026 | `make load CZAS=40` na żywo 27.12.2026: 200 żądań, 0 błędów, p95 7 ms |
| D-10 | 27.12.2026 | przygotowanie kampanii AI (US-52) | `ai/lab/campaign.sh` czyścił między przebiegami tylko część wolumenów Edge. Po naprawie D-02 zostawała kopia `pg_wal` i drugi przebieg kampanii kończył się błędem `initdb` | średnia (tylko zbieranie danych AI) | AI/Monitoring | wolumen `edge-wal-kopia` na liście czyszczonych; test regresji | zamknięta | 27.12.2026 | stary skrypt zatrzymał się na 2. przebiegu, poprawiony przeszedł oba |
| D-11 | 27.12.2026 | US-33 (K-12) | Sondy `blackbox` i `rpo-probe` oraz agent `alloy` nasłuchiwały we wszystkich swoich sieciach. Z sieci klienta można było odczytać ich metryki, a przez `blackbox` sprawdzać adresy w sieciach obu ośrodków | średnia | Security | nasłuch tylko w `net-mgmt` (stałe adresy); K-12 sprawdza sieć klienta i cztery sieci ośrodków; test regresji | zamknięta | 27.12.2026 | K-12: z sieci klienta otwarte tylko porty bramy — [`przeglad.md`](../evidence/US-33/2026-12-27T15-49-36Z/przeglad.md) |
| D-12 | 27.12.2026 | AI-03 (seria C, US-52) | Model z M4 zgłosił fałszywy alarm w przebiegu bez awarii. Zareagował na zamknięcie bezczynnego połączenia z puli aplikacji, bo w danych uczących podobny spadek wypadł przypadkiem tuż przed awarią | średnia | AI/Monitoring | sygnał „liczba połączeń z bazą” usunięty, model nauczony od nowa na tych samych danych; test regresji | zamknięta | 27.12.2026 | [US-52](../evidence/US-52/2026-12-27T17-22-51Z/README.md): model z M4 5 w 3,5 h, po poprawce 0 na tych samych danych; w tym 2-godzinny przebieg zebrany już po poprawce: 3 fałszywe alarmy modelu z M4, 0 poprawionego |
| D-13 | 27.12.2026 | próba audytu M6 | `make restore` w środowisku `make demo` przerywało się przy podmianie bazy, a Edge zostawał bez działającej bazy. Odtworzona instancja miała 273 MB plików WAL na zapas, mały wolumen z nakładki S1 mieści 192 MiB | średnia (tylko środowisko pokazu S1; stara baza zachowana w osobnym wolumenie) | DevOps | kopiowany jest tylko potrzebny segment WAL, warunki sprawdzane przed usunięciem starych danych; test regresji | zamknięta | 27.12.2026 | [`evidence/D-13/`](../evidence/D-13/): ponowne `make restore` na przerwanym stanie, usługa działa po 7,4 s |
| D-14 | 27.12.2026 | przegląd kodu przed M6 | `make audit` potrafił potwierdzić coś, czego nie sprawdził: brak domyślnej retencji kopii sam naprawiał i zgłaszał jako zgodny, nie szukał w logach skrótów kluczy API ani kluczy prywatnych, nie zauważał zatrzymanych usług, a bez działającej bazy przerywał się bez wyniku | średnia | Security | poprawione kontrole, nowa K-47, próba negatywna rozszerzona do 23 kontroli; testy regresji | zamknięta | 27.12.2026 | [`evidence/przeglad-kodu/`](../evidence/przeglad-kodu/2026-12-27T15-26-02Z/README.md): zatrzymany eksporter przed poprawką niezauważony, po poprawce NIEZGODNE |
| D-15 | 27.12.2026 | przegląd kodu przed M6 | `tests/infra/int-02.sh` uruchomiony bez opcji `--kontener` po `make down` ruszał na wolumenach zatrzymanego środowiska i na końcu je usuwał razem z danymi | średnia (`make test-int02` działa we własnym kontenerze i był bezpieczny) | DevOps | skrypt odmawia, gdy na maszynie są wolumeny FENIKS; test regresji | zamknięta | 27.12.2026 | [`test_usterki.py`](../tests/infra/test_usterki.py) |
| D-16 | 27.12.2026 | przegląd kodu przed M6 | Zatrzymana sonda `blackbox` nie zapalała żadnego alertu, a D1 dalej pokazywał ostatni znany stan usługi. Awaria monitoringu wyglądała jak sprawna usługa | średnia | AI/Monitoring | AL-01 i AL-02 alarmują też przy braku wyniku sondy, kafle D1 pokazują stan bieżący; testy `promtool` i test regresji | zamknięta | 27.12.2026 | [`evidence/przeglad-kodu/`](../evidence/przeglad-kodu/2026-12-27T15-26-02Z/README.md): przed poprawką brak AL-01 i AL-02, po poprawce oba |
| D-17 | 27.12.2026 | przegląd kodu przed M6 | Gdy sprawdzenie klucza API w bazie trwało ponad 500 ms, do logu bazy trafiał cały skrót SHA-256 klucza | niska (z samego skrótu nie da się odtworzyć klucza) | Security | `log_parameter_max_length = 48` ucina skrót; test regresji | zamknięta | 27.12.2026 | [`evidence/przeglad-kodu/`](../evidence/przeglad-kodu/2026-12-27T15-26-02Z/README.md): pełny skrót w logu 1 raz → 0 razy |
| D-18 | 27.12.2026 | przegląd kodu przed M6 | Krok procedury, który przekroczył limit czasu, przerywał skrypt bez raportu. Po takim `make verify` D1 dalej pokazywał poprzedni, dobry wynik testu odtworzenia | średnia | DevOps | przekroczony czas liczy się jako nieudany krok: raport „błąd” i metryka 0; test regresji | zamknięta | 27.12.2026 | [`test_usterki.py`](../tests/infra/test_usterki.py) |
| D-19 | 27.12.2026 | INT-02 (obrazy amd64 w emulacji) | INT-02 sprawdzał usługi tylko raz, zaraz po starcie. W emulacji Grafana przekroczyła limit pamięci ok. 35 s później i została zatrzymana, a test i tak kończył się wynikiem „zaliczony” | średnia | DevOps | druga kontrola usług na końcu testu, z podaniem przyczyny; w emulacji Grafana ma wyższy limit; test regresji | zamknięta | 27.12.2026 | [przebiegi przed poprawką i po niej](../evidence/INT-02/README.md), [`test_usterki.py`](../tests/infra/test_usterki.py) |

**Wnioski z usterek.** D-05, D-06, D-07, D-10…D-13 i D-19 znalazło dopiero uruchomienie na działającym albo czystym środowisku, mimo zielonego CI. Dwie (D-06 i D-10) powstały przy naprawie wcześniejszej D-02. D-14…D-18 wyszły dopiero w przeglądzie kodu. W czterech (D-14, D-16, D-18, D-19) narzędzie kontrolne nie zgłaszało problemu, tylko milczało albo podawało zbyt dobry wynik. Dlatego INT-02 i `make audit` zostają jako stałe polecenia, próba negatywna sprawdza, czy kontrole potrafią zawieść, a poprawki w kodzie od D-03 mają testy regresji w `tests/infra/`.

## 10. Wyniki końcowe

Stan na 27.12.2026. Wszystkie testy Must są wykonane i zaliczone. Trzech celów liczbowych nie osiągnęliśmy, wszystkie dotyczą AI (10.4). Testy na żywo z 27.12.2026 działały w izolowanym laboratorium (kontener z pustym Dockerem, arm64), dlatego przed M6 powtarzamy je na maszynie demonstracyjnej.

### 10.1 Zestawienie

| Test | Wynik | Co zmierzono | Dowód |
|---|---|---|---|
| FUN-01…FUN-03 | zaliczone | tworzenie, odczyt i statusy zamówień, brak usuwania | [`test_orders.py`](../app/tests/test_orders.py), CI |
| FUN-04 | zaliczony | `/health/ready` = 200 na bazie głównej, 503 na replice | [`test_health_metrics.py`](../app/tests/test_health_metrics.py), CI |
| FUN-05 | zaliczony | to samo ziarno daje tę samą złotą sumę kontrolną | [`test_seed.py`](../tests/seed/test_seed.py), CI |
| INT-01 | zaliczony, 9/9 | zamówienie w replice po 0,2–0,3 s, w magazynie kopii po 43–57 s | [`evidence/M3/`](../evidence/M3/2026-12-09T22-18-42Z/check-e2e.txt), [`evidence/INT-02/`](../evidence/INT-02/2026-12-27T17-36-11Z/przebieg.txt) |
| INT-02 | zaliczony | 2 min 16 s od klonowania do zaliczonego INT-01 (limit 15 min), pusty Docker. Na obrazach amd64 w emulacji też przeszedł (Grafana z wyższym limitem pamięci) | [arm64](../evidence/INT-02/2026-12-27T17-36-11Z/report.json), [amd64](../evidence/INT-02/2026-12-27T17-39-00Z/report.json) |
| PERF-02 | zaliczony | 18 kontenerów: 1,4 GB z 6 GB | [`perf-02.txt`](../evidence/M6/2026-12-27T11-57-12Z/perf-02.txt), K-08 |
| DR-01 | zaliczony, 6/6 | powrót usługi po 38–44 s, 0 utraconych zapisów | 10.2 |
| DR-02 | zaliczony, 6/6 | dane sprzed incydentu po 19–26 s, złota suma zgodna | 10.2 |
| SEC-01, 02, 04, 10, 12 | zaliczone | razem z SEC-03: 40 kontroli PASS, 0 FAIL, 1 pominięta (zakresy kluczy API, US-60) | [`evidence/SEC/`](../evidence/SEC/2026-12-27T15-36-23Z/check-sec.txt) |
| SEC-03 | zaliczony | z każdej aplikacji 10 prób połączenia z magazynem kopii, tunelem i bazą drugiego ośrodka; żadna się nie udała | jw. |
| SEC-06 | zaliczony, 5/5 | gitleaks blokuje commit z fałszywym kluczem | jw., CI |
| SEC-02, atak na kopię | zaliczony | po ukryciu wszystkich kopii baza odtworzona w 1,2 s, złota suma zgodna; AL-07 po 7 min 10 s | [`README.md`](../evidence/SEC/2026-12-27T17-02-43Z-kopia-po-ataku/README.md) |
| SEC-08 | zaliczony | porty hosta tylko na 127.0.0.1, z sieci klienta tylko brama | K-06 i K-12 w [`przeglad.md`](../evidence/US-33/2026-12-27T15-49-36Z/przeglad.md) |
| SEC-09 | zaliczony, 6/6 | stary Edge po powrocie nie dostaje ruchu ani zapisów | `report.json` w [`evidence/DR-01/`](../evidence/DR-01/) |
| MON-01 | zaliczony | AL-01 po 25–30 s, AL-02 po 35–40 s (cel ≤ 60 s) | 10.3 |
| AI-01, AI-02, AI-03 | wykonane | liczby i ocena celów w 10.4 | [dokument 08](08-ai-ml.md#10-wyniki) |
| US-33 | 42 zgodne, 5 odstępstw, 0 niezgodności | 47 kontroli działającego środowiska; próba negatywna 23/23 | [dokument 15](15-przeglad-konfiguracji.md) |

### 10.2 Przełączenie i odtworzenie (DR-01, DR-02)

Dwie serie po trzy przebiegi, 12.12 i 27.12.2026. Każdy przebieg startuje na nowym środowisku z 200 000 zamówień.

| Miara | Cel | DR-01: min / mediana / maks. | DR-02: min / mediana / maks. |
|---|---|---|---|
| RTO całkowite (od awarii do działającej usługi) | ≤ 5 min / ≤ 30 min | 38,0 / 41,5 / 43,5 s | 19,2 / 23,1 / 26,1 s |
| w tym praca skryptu (RTO techniczne) | ≤ 60 s / — | 3,8 / 4,7 / 5,3 s | 8,3 / 11,8 / 15,2 s |
| Utracone potwierdzone zapisy (RPO) | ≤ 30 s / ≤ 5 min | 0 | 0 |

- W DR-01 prawie 90% czasu to czekanie na potwierdzony alert AL-02.
- W teście decyzję podejmuje skrypt zaraz po alercie. W praktyce dochodzi czas reakcji człowieka.
- W DR-02 wykrycie szkody zastępuje stałe 10 s. Zapisy złożone po incydencie (10–11 na przebieg) są świadomie odrzucane.
- **RPO = 0 dotyczy nagłej awarii.** Gdy łącze nie działa od kilku minut, replika nie ma najnowszych danych: po scenariuszu S1 strata wyniosła 5 min 37 s ([dowód](../evidence/M3-M4-M5/2026-12-12T13-25-28Z/podsumowanie.md)).
- Po poprawkach D-13 i D-18 powtórzyliśmy oba testy na końcowej wersji kodu. Przeszły bez utraconych zapisów: DR-01 w 36,7 s, DR-02 w 27,8 s ([regresja](../evidence/regresja/2026-12-27T16-26-54Z/README.md)). Tych dwóch przebiegów nie ma w tabeli.

Statystyki i wykres: [`evidence/DR-analiza/`](../evidence/DR-analiza/2026-12-27T12-16-28Z/podsumowanie.md).

### 10.3 Alerty (MON-01)

| Alert | Kiedy zadziałał | Źródło |
|---|---|---|
| AL-01 usługa niedostępna | 25–30 s po awarii | 6 przebiegów DR-01 |
| AL-02 ośrodek Edge niedostępny | 35–40 s po awarii | 6 przebiegów DR-01 |
| AL-11 ryzyko awarii (AI) | 85–100 s po odcięciu łącza, 3 min 32 s – 7 min 23 s przed awarią bazy | 3 przebiegi S1 z 27.12.2026 ([US-52](../evidence/US-52/2026-12-27T17-22-51Z/README.md)) |
| AL-04 opóźnienie replikacji | 135–150 s po odcięciu łącza, 45–65 s po AL-11 | jw. |
| AL-07 archiwum WAL nieświeże | 6 min 32 s po odcięciu łącza, 22 s przed awarią | próba S1 z 11.12.2026 |
| AL-12 czas odpowiedzi, AL-13 błędy 5xx | 2 min 13 s **po** awarii | jw. |
| AL-16 predyktor nie działa | w przebiegach DR-01, w których nie uruchamiamy AI | `alerts.json` w [`evidence/DR-01/`](../evidence/DR-01/) |

Próba S1: [`evidence/M4/`](../evidence/M4/2026-12-11-proba-demo-S1/README.md). Każda z ośmiu reguł ma też test jednostkowy (`promtool test rules`). Alerty widać w Grafanie; powiadomień nie wysyłamy (Alertmanager to US-67, Should).

### 10.4 AI (AI-01…AI-03)

Ocena na nowych przebiegach, których model wcześniej nie widział (3 awarie S1, 3,5 h ruchu bez awarii). O celach rozstrzyga model z M4, wyniki po poprawce D-12 są obok.

| Cel (NFR-06) | Progi B0 | Model z M4 | Model po poprawce | Ocena |
|---|---|---|---|---|
| czułość zdarzeniowa ≥ 0,8 | 1/3 | 3/3 | 3/3 | spełniony |
| mediana wyprzedzenia ≥ 5 min | 55 s | 4 min 45 s | 4 min 45 s | **niespełniony**, brakuje 15 s |
| o ≥ 2 min lepiej niż B0 | — | 3 min 50 s | 3 min 50 s | spełniony |
| ≤ 2 fałszywe alarmy na 24 h | 0 | 5 w 3,5 h | 0 w 3,5 h | **niespełniony**; po poprawce za krótka próba, by potwierdzić |
| precyzja okien ≥ 0,7 | 1,00 | 0,43 | 1,00 | **niespełniony**; po poprawce spełniony |

- **AI-02:** we wszystkich trzech przebiegach AL-11 odpalił przed awarią, a najwcześniejszy zwykły alert (AL-04) 45–65 s później.
- **AI-03:** model z M4 niezaliczony (5 fałszywych alarmów). Poprawiony nie dał żadnego, także w 2-godzinnym przebiegu zebranym już po poprawce (policzone na zapisanych sygnałach).

Przedziały ufności, seria z wolniejszą degradacją i wnioski: [dokument 08, rozdział 10.1](08-ai-ml.md#101-ocena-końcowa-na-nowych-przebiegach-us-52).

### 10.5 Czego te wyniki nie dowodzą

- Oba ośrodki działają na jednym komputerze, a łącze jest symulowane. Prawdziwa awaria sieci lub prądu nie była testowana.
- Baza ma ok. 100 MB. Odtworzenie większej potrwa dłużej.
- Nie sprawdziliśmy powrotu do Edge (DR-05), odtworzenia po utracie obu baz (DR-03) ani wykrycia uszkodzonego pliku kopii (SEC-05).
- Na prawdziwym procesorze x86_64 nikt jeszcze nie uruchomił środowiska. Obrazy dla niego sprawdziliśmy tylko w emulacji.
