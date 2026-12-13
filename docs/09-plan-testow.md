# 09. Plan testów i materiały dowodowe

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.2 · **Data:** 05.12.2026 · **Właściciel:** Security Engineer (testy DR: Cloud/DevOps) · **Status:** priorytety testów według ADR-012, zaakceptowane 07.12.2026 (wyniki: M5)

## 1. Cel i zakres

Plan potwierdza, że FENIKS spełnia wymagania FR, SR i NFR z [dokumentu 02](02-wymagania.md), a zwłaszcza kryteria odbioru tematu 07: **dwa testy odtworzenia/przełączenia, zmierzone czasy, opis ograniczeń i alert predykcyjny**. Obejmuje testy funkcjonalne, integracyjne, wydajnościowe, testy DR, bezpieczeństwa, monitoringu i ewaluację AI.

## 2. Strategia

| Poziom | Narzędzia | Automatyzacja | Gdzie uruchamiane |
|---|---|---|---|
| Funkcjonalne (FUN) | pytest | pełna | laptop, CI |
| Integracyjne (INT) | pytest + skrypty, Docker Compose | pełna (INT-01), ręczna (INT-02) | laptop, CI (smoke) |
| Wydajnościowe (PERF) | `docker stats` | ręczna | maszyna demonstracyjna |
| Odporność (DR) | skrypty chaos, runbooki, `rpo-probe` | półautomatyczna — awaria i pomiar automatyczne, decyzja operatora ręczna | maszyna demonstracyjna |
| Bezpieczeństwo (SEC) | pytest, gitleaks, Trivy/Grype, nmap, tcpdump | w większości pełna | laptop, CI |
| Monitoring (MON) | wywołanie warunków alertów, Grafana (Mailpit: Should) | półautomatyczna | maszyna demonstracyjna |
| AI | skrypty ewaluacji, scenariusze chaos | pełna (AI-01, AI-03), półautomatyczna (AI-02) | laptop, maszyna demonstracyjna |

Testy wykonujemy wyłącznie w izolowanym laboratorium, na danych syntetycznych (zasady w [dokumencie 05](05-bezpieczenstwo.md), rozdział 11).

## 3. Środowiska testowe

| Środowisko | Opis | Zastosowanie |
|---|---|---|
| Laptop deweloperski | dowolny laptop zespołu, Docker Desktop lub Docker Engine | testy FUN, SEC, rozwój |
| Maszyna demonstracyjna | wyznaczony laptop (16 GB RAM, Docker ≥ 6 GB), obrazy pobrane wcześniej, bez usypiania | kampania DR, PERF, MON, AI-02, audyt M6, obrona M7 |
| CI (GitHub Actions) | runner Linux, brak sekretów produkcyjnych (sekrety generowane w zadaniu) | lint, FUN, SEC-06, SEC-07, smoke INT-01 |

## 4. Dane testowe

- Baza: dane syntetyczne z generatora (ziarno 42) — ok. 2000 klientów, 500 produktów, 200 tys. zamówień; złota suma kontrolna danych historycznych zapisana po wygenerowaniu.
- Ruch: prosty generator `loadgen` (handlowcy i klienci B2B, proporcja odczytów do zapisów ok. 4:1).
- Zapisy kontrolne: `rpo-probe`, 1 zapis/s.
- Klucze API, hasła i certyfikaty: generowane przez `make init`, wyłącznie lokalnie.

## 5. Kryteria wejścia i wyjścia

**Wejście do kampanii DR:** środowisko startuje przez `make up` bez błędów; INT-01 zaliczony; `rpo-probe` i `loadgen` działają; zegar maszyny zsynchronizowany; świeża kopia pełna; dashboard D1 pokazuje stan normalny.

**Wyjście (odbiór M5):** wszystkie testy Must wykonane; brak otwartych usterek krytycznych; usterki wysokie mają plan korekty z terminem; dowody każdego przebiegu w `evidence/`; tabela wyników RTO/RPO w [dokumencie 06](06-backup-i-dr.md) uzupełniona.

## 6. Katalog testów

Priorytety według [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2):

- **Must:** FUN-01…FUN-05, INT-01, INT-02, PERF-02, DR-01 i DR-02 (co najmniej po 3 przebiegi), SEC-01, SEC-02, SEC-04, SEC-06, SEC-09, SEC-10, SEC-12, MON-01 (dla reguł Must), AI-01, AI-02.
- **Should:** DR-01 i DR-02 po 5 przebiegów, DR-03 (jeden przebieg), DR-04, DR-05, DR-06, SEC-03, SEC-05, SEC-07, SEC-08, SEC-11, MON-02, AI-03.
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
| INT-02 | Odtworzenie środowiska na czystej maszynie | NFR-07 | ręczny | klon repozytorium, `make init`, `make up`, `make seed`, INT-01 | ≤ 15 min, INT-01 zaliczony | Lider | M6 |
| PERF-01 | Wydajność bazowa i profil ruchu — **Won't (ADR-012)** | NFR-10 | — | 20 żądań/s przez 10 min | p95 ≤ 300 ms, błędy < 0,1% | — | — |
| PERF-02 | Zużycie zasobów | NFR-08 | ręczny | `docker stats` dla profili core, monitoring, ai i test | łącznie ≤ 6 GB RAM | DevOps | M3 |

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
| SEC-08 | Ekspozycja portów | SR-09, SR-12 | auto | nmap z sieci klienta i z interfejsu hosta innego niż loopback | z sieci klienta tylko 443 bramy; na hoście porty wyłącznie na 127.0.0.1 | Security | M5 |
| SEC-09 | Brak split-brain | SR-11 | półauto | po DR-01 uruchomienie starego `db-primary` i `app-primary` (automatycznie w każdym przebiegu [`scripts/dr_test.py`](../scripts/dr_test.py)) | brak ruchu do Edge (MAINT), brak zapisów na starym primary | DevOps | M5 |
| SEC-10 | Poufność kopii | SR-06 | auto | pobranie obiektu kopii kluczem `pgbr-reader` i próba odczytu bez hasła szyfrowania | treść nieczytelna | Security | M3 |
| SEC-11 | Tunel przenosi tylko TLS | SR-01 | półauto | przechwycenie ruchu w przestrzeni sieciowej `vpn-link` (tcpdump) | brak czytelnych danych SQL i S3 | Security | M5 |
| SEC-12 | Izolacja API wewnętrznych magazynu kopii (T-22) | SR-05, SR-09 | auto | z `net-vpn-cloud` i `net-dr-vault`: połączenia z portami 8888, 9333, 8080, 18888, 19333 `object-storage`; zwykłe HTTP na 8333; regresja: `poc/poc2-kopie-s3/eksperyment-filer.sh` na konfiguracji docelowej | brak łączności z API wewnętrznymi; S3 wyłącznie przez HTTPS | Security | M3 |

Testy SEC Must na żywym środowisku (SEC-01, SEC-02, SEC-04, SEC-10, SEC-12) uruchamia `make test-sec` ([`tests/security/check-sec.sh`](../tests/security/check-sec.sh), dowody w `evidence/SEC/<czas>`); SEC-06 — pytest, SEC-09 — w przebiegach DR-01.

Testy SEC-02, SEC-04, SEC-10 i SEC-12 mają już wersje wstępne wykonane w dowodzie wykonalności 23.11.2026 (testy TLS-, SEG-, PRIV-, IMM-, IAM-, ENC- w [dokumencie 13](13-dowod-wykonalnosci.md)); w M3 przenosimy je do `tests/` i CI na docelowym środowisku.

### Monitoring i AI

| ID | Test | Wymaganie | Typ | Kroki (skrót) | Kryterium zaliczenia | Właściciel | Odbiór |
|---|---|---|---|---|---|---|---|
| MON-01 | Czas wykrycia i dostarczenia alertów | FR-09, NFR-05 | półauto | wywołanie warunku reguł Must (AL-01, AL-02, AL-04, AL-07); w zakresie Should także AL-03, AL-05, AL-08, AL-09 | AL-01/AL-02 aktywne ≤ 60 s od awarii (w Mailpit, jeśli zrealizujemy Should); pozostałe w czasie wynikającym z reguły | AI/Monitoring | M4 |
| MON-02 | Watchdog i niezależność monitoringu | T-15 | półauto | awaria Edge; obserwacja Watchdog i alertów | alerty dostarczane, Watchdog nieprzerwanie | AI/Monitoring | M4 |
| AI-01 | Ewaluacja offline | FR-10, NFR-06 | auto | B0 i M1 na odłożonych przebiegach; metryki z przedziałami ufności | raport wygenerowany, porównanie z celami NFR-06 | AI/Monitoring | M4 (wstępnie), M5 |
| AI-02 | Alert predykcyjny na żywo | FR-10 | półauto, ≥ 3 | scenariusz S1 na maszynie demonstracyjnej, równolegle reguły B0 | AL-11 przed awarią; wyprzedzenie zmierzone i porównane z B0 | AI/Monitoring | M4 |
| AI-03 | Fałszywe alarmy | NFR-06 | auto | 2 h ruchu normalnego ze zdarzeniami S7 | 0 epizodów AL-11 (zgodnie z celem ≤ 2 na 24 h). **Uwaga z PoC-3:** 0 epizodów w 2 h nie potwierdza celu statystycznie (95% CI do ok. 44 na 24 h) — do decyzji AI/Monitoring: ok. 44 h ruchu (np. przebiegi nocne) albo raport z przedziałem ufności | AI/Monitoring | M5 |

## 7. Harmonogram testów

| Odbiór | Testy |
|---|---|
| M3 (11.12.2026) | FUN-01…FUN-05, INT-01, PERF-02, SEC-01, SEC-02, SEC-04, SEC-06, SEC-10, SEC-12 (Should: SEC-03) |
| M4 (12.12.2026) | MON-01, AI-01 (wstępnie), AI-02 (Should: MON-02, start DR-06) |
| M5 (15.01.2027) | DR-01, DR-02, SEC-09, AI-01 (końcowo) (Should: DR-03…DR-05, SEC-05, SEC-07, SEC-08, SEC-11, AI-03) |
| M6 (16.01.2027) | INT-02 oraz regresja kluczowych testów (INT-01, DR-01, SEC-01, SEC-02) na maszynie demonstracyjnej |
| M7 (31.01.2027) | demonstracja na żywo: fragment AI-02, DR-01, SEC-02 |

Kampania DR: 14–23.12.2026 oraz 02–10.01.2027 (z buforem na przerwę świąteczną).

## 8. Materiały dowodowe

Każdy przebieg testu DR, SEC (półautomatycznego) i AI-02 zostawia katalog w `evidence/`:

```text
evidence/
└── DR-01/
    └── 2026-12-15T18-30Z/
        ├── report.json     # T_fail, T_detect, T_decision, T_restored, RTO, RPO, utracone zapisy, wynik
        ├── timeline.jsonl  # kroki skryptu: kto, kiedy, co, wynik
        ├── probe.jsonl     # zapisy kontrolne rpo-probe
        ├── alerts.json     # eksport alertów (Prometheus; Alertmanager — Should)
        ├── dashboard.png   # zrzut dashboardu D1
        ├── logs.txt        # logi z okna testu (docker logs; Loki — Should)
        └── SHA256SUMS      # sumy kontrolne powyższych plików
```

- Testy automatyczne zostawiają raporty pytest (JUnit XML) i logi CI.
- Dowody trafiają do repozytorium w osobnych commitach (`test(evidence): DR-01 przebieg 3`), co utrwala ich integralność i autorstwo.
- Raport z serii testów przygotowujemy według [szablonu raportu testu DR](szablony/raport-testu-dr.md).

## 9. Lista usterek i działań korygujących

**Ważność:** krytyczna — uniemożliwia MVP lub narusza bezpieczeństwo kopii/danych; wysoka — niespełniony cel RTO/RPO lub niezaliczony test SEC; średnia — istnieje obejście; niska — kosmetyka lub dokumentacja.

Usterki prowadzimy jako GitHub Issues z etykietą `defect`; poniższa tabela jest ich zestawieniem na odbiór M5/M6.

| ID | Data | Test | Opis | Ważność | Właściciel | Działanie korygujące | Status | Data zamknięcia | Dowód weryfikacji |
|---|---|---|---|---|---|---|---|---|---|
| D-01 | 23.11.2026 | PoC-2 (S3-SEG-01) | SeaweedFS w trybie `weed server` wystawia nieuwierzytelnione API filera, mastera i wolumenów na adresie kontenera; przez filer można usunąć wersję kopii chronioną Object Lock (T-22) | krytyczna | Security | wewnętrzne API związane z 127.0.0.1, na zewnątrz tylko S3 przez HTTPS (ADR-011); test SEC-12 | zamknięta w PoC; do przeniesienia do M3 | 23.11.2026 | `evidence/poc/PoC-2/2026-11-23-ustalenie-filer/`, PoC-2 S3-SEG-01 |
| D-02 | 12.12.2026 | M4 (próba `make demo`) | W nakładce S1 (`chaos/compose.s1.yml`) katalog `pg_wal` bazy Edge leży na wolumenie tmpfs: każde zatrzymanie kontenerów lub Dockera kasuje WAL i `db-primary` kończy się PANIC „could not locate a valid checkpoint record” | średnia (tylko środowisko pokazu S1; obejście: `make demo` od nowa) | DevOps | 13.12.2026: [`wal-tmpfs-entrypoint.sh`](../db/scripts/wal-tmpfs-entrypoint.sh) w nakładce — kopia pg_wal na wolumen `edge-wal-kopia` zaraz po punkcie kontrolnym zamknięcia (archiwizator wiszący na tunelu nie blokuje kopii), przywrócenie przy starcie z pustym tmpfs; `make demo` zapisuje tryb stosu w `.env`, doszły `make stop` / `make start`; nie obejmuje twardego zabicia (`docker kill`) | naprawiona | 13.12.2026 | stop → pusty tmpfs → start, dane zachowane; archiwizator wiszący, SIGKILL po 10 s → kopia jest, dane zachowane; kill → komunikat, bez fałszywej kopii |
