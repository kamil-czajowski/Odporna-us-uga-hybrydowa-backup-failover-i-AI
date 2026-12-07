# 06. Kopie zapasowe, przełączanie i odtwarzanie (DR)

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.1 · **Data:** 23.11.2026 · **Właściciel:** Cloud/DevOps (współautorzy: Security, AI/Monitoring) · **Status:** do przeglądu M2

> **Zakres po M2:** priorytety elementów opisanych w tym dokumencie określa [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2) (zaakceptowana przez zespół 07.12.2026). Elementy Won't nie będą realizowane — tutaj: przełączenie planowe RB-01P, `backup-maint`, przywracanie wersji obiektów kontem break-glass (US-55). Elementy Should powstaną dopiero po Must — tutaj: odtworzenie katastroficzne RB-03, powrót do Edge RB-04, codzienny test DR-06, testy DR-03…DR-05. Opis zaktualizujemy razem z implementacją obszaru, najpóźniej przed M5.

## 1. Cel i zakres

Dokument opisuje, jak FENIKS chroni dane i dostępność usługi zamówień: strategię kopii, replikację, procedury (runbooki) przełączenia, odtworzenia i powrotu, a także **metodykę pomiaru RTO/RPO**, której wyniki są wymaganym elementem MVP tematu 07.

## 2. Scenariusze awarii i cele RTO/RPO

Cele wynikają z uproszczonej analizy wpływu na biznes w [karcie projektu](01-karta-projektu.md).

| ID | Scenariusz | Przykład | Mechanizm | RTO (cel) | RPO (cel) | Test |
|---|---|---|---|---|---|---|
| A1 | Awaria ośrodka Edge | zanik zasilania, awaria serwera | przełączenie na replikę w DR (RB-01) | ≤ 5 min całkowite, ≤ 60 s technicznie | ≤ 30 s | DR-01 |
| A2 | Uszkodzenie logiczne danych | masowy `UPDATE`/`DELETE`, ransomware w bazie | odtworzenie do punktu w czasie (RB-02) | ≤ 30 min | ≤ 5 min dla danych sprzed incydentu | DR-02 |
| A3 | Utrata obu baz | katastrofa, błąd niszczący Edge i replikę | odtworzenie wyłącznie z repozytorium S3 (RB-03) | ≤ 60 min | ≤ 5 min | DR-03 |
| A4 | Awaria łącza WAN | przerwa tunelu site-to-site | bez przełączenia; replika nadrabia z archiwum po powrocie łącza | usługa działa | ryzyko RPO rośnie — alerty AL-04…AL-07 | DR-04 |
| A5 | Planowy powrót do Edge | po naprawie ośrodka lokalnego | przełączenie planowe (RB-04) | okno serwisowe ≤ 5 min | 0 | DR-05 |
| A6 | Narastająca awaria przewidziana przez AI | alert predykcyjny AL-11 | przełączenie planowe przed awarią (RB-01P) | niedostępność ≤ 60 s | 0 | AI-02 (wariant) |

## 3. Strategia ochrony danych: reguła 3-2-1-1-0

| Element reguły | Realizacja w FENIKS |
|---|---|
| **3** kopie danych | baza główna (Edge), replika hot standby (DR), repozytorium pgBackRest w magazynie S3 (DR) |
| **2** różne nośniki / technologie | system plików bazy oraz magazyn obiektowy S3 |
| **1** kopia poza ośrodkiem | replika i repozytorium kopii znajdują się w Cloud/DR |
| **1** kopia niezmienna | repozytorium z wersjonowaniem i Object Lock (GOVERNANCE, 7 dni) |
| **0** błędów odtworzenia | codzienny automatyczny test odtworzenia z walidacją danych (`backup-verifier`) |

**Replikacja to nie kopia zapasowa.** Replika chroni przed awarią ośrodka (A1), ale każda błędna lub złośliwa zmiana trafia do niej w ciągu sekund. Przed uszkodzeniem logicznym (A2) chronią tylko kopie z archiwum WAL, pozwalające cofnąć się do stanu sprzed incydentu.

Poza bazą chronimy też:

- kod, konfigurację i dashboardy — w Git (zdalne repozytorium i lokalne klony członków zespołu);
- sekrety — w depozycie opisanym w [dokumencie 05](05-bezpieczenstwo.md);
- obrazy kontenerów — przez przypięte digesty i możliwość odbudowy z Dockerfile.

## 4. Replikacja

| Parametr | Wartość | Uzasadnienie |
|---|---|---|
| Tryb | strumieniowa, asynchroniczna, hot standby | replikacja synchroniczna spowalniałaby każdy zapis o opóźnienie WAN; ACME akceptuje RPO ≤ 30 s (ADR-004) |
| Połączenie | `primary_conninfo` do `edge-db.vpn:15432`, `sslmode=verify-full`, rola `replicator` | jedyna ścieżka przez tunel, pełna weryfikacja TLS |
| Slot replikacji | fizyczny slot `dr_slot`, `max_slot_wal_keep_size = 2GB` | slot gwarantuje, że WAL nie zniknie przed odebraniem przez replikę, a limit chroni dysk Edge przed zapełnieniem (T-18); po przekroczeniu limitu replika nadrabia z archiwum |
| Zapasowe źródło WAL | `restore_command` = `pgbackrest archive-get` (klucz `pgbr-reader`) | replika nadrabia zaległości z S3 po przerwie łącza |
| Odczyty na replice | `hot_standby = on`, `hot_standby_feedback = off` | replika gotowa do odczytu, bez wpływu na wydajność bazy głównej |
| Monitoring | opóźnienie w sekundach i bajtach, stan slotu, stan połączenia | alerty AL-04 i AL-05, cechy AI |

## 5. Kopie zapasowe

| Parametr | Wartość |
|---|---|
| Narzędzie | pgBackRest ≥ 2.60, stanza `feniks` |
| Repozytorium | S3 (SeaweedFS), bucket `feniks-pgbackrest`, adresowanie path-style, weryfikacja TLS |
| Szyfrowanie | `repo1-cipher-type=aes-256-cbc`, hasło z Docker secret i depozytu |
| Archiwizacja WAL | `archive_mode = on`, `archive_command = 'pgbackrest --stanza=feniks archive-push %p'`, `archive_timeout = 60` (ogranicza RPO odtworzenia z kopii) |
| Retencja | `repo1-retention-full=3` (wraz z zależnymi kopiami różnicowymi i WAL); w Edge `expire-auto=n`, retencję wykonuje `backup-maint` w strefie kopii |
| Niezmienność | wersjonowanie + Object Lock GOVERNANCE 7 dni |
| Po przełączeniu | nowy primary (DR) archiwizuje WAL na nowej osi czasu kluczem `pgbr-writer-dr`; harmonogram kopii przejmuje `backup-scheduler` w wariancie DR |

| Harmonogram | Laboratorium (przyspieszony) | Produkcja (wariant referencyjny) |
|---|---|---|
| Kopia pełna | co 24 h oraz na żądanie przed każdą serią testów | co tydzień, niedziela 01:00 |
| Kopia różnicowa | co 1 h | codziennie 01:00 |
| Archiwizacja WAL | ciągła, segment najpóźniej co 60 s | ciągła, segment najpóźniej co 60 s |
| `pgbackrest verify` | co 24 h | co 24 h |
| Test odtworzenia (`backup-verifier`) | co 24 h oraz po każdej kopii pełnej | co tydzień i po każdej kopii pełnej |

**Test odtworzenia (`backup-verifier`):** odtworzenie najnowszej kopii do efemerycznej instancji → start bazy → `pg_amcheck --all` → walidacja danych (złota suma kontrolna danych historycznych, liczności tabel, znacznik ostatniego zapisu kontrolnego) → zapis metryk `feniks_restore_test_success`, `feniks_restore_test_duration_seconds` → usunięcie instancji. Każdy test daje przy okazji kolejny pomiar czasu odtworzenia.

## 6. Procedury (runbooki)

Każdy runbook ma odpowiednik w Makefile i loguje kroki z czasem, operatorem i wynikiem (JSON lines w `evidence/` oraz w Loki).

### RB-01 Przełączenie awaryjne Edge → DR (`make failover`)

- **Wyzwalacz:** alert AL-02 EdgeSiteDown lub AL-01, potwierdzony przez operatora. W eksploatacji przełączamy, jeśli przyczyny nie da się usunąć w ciągu 2 min (np. restart kontenera nie pomaga); w testach przełączamy od razu po alercie.
- **Warunki wstępne:** replika działa (`pg_up` w DR = 1), opóźnienie replikacji przed awarią w normie, operator ma dostęp do hosta.

| Krok | Działanie | Czas docelowy |
|---|---|---|
| 1 | `make failover REASON="…"` — zapis decyzji: `T_decision`, operator, powód | 0 s |
| 2 | Odgrodzenie Edge: `set server be_orders/edge state maint` w bramie; zatrzymanie `app-primary` i `db-primary`, jeśli jeszcze działają | ≤ 5 s |
| 3 | Zapis stanu repliki: `pg_last_wal_receive_lsn()`, `pg_last_wal_replay_lsn()`, `pg_last_xact_replay_timestamp()` | ≤ 2 s |
| 4 | Promocja: `SELECT pg_promote(true, 60)` jako `dr_operator` | ≤ 10 s |
| 5 | Oczekiwanie na `/health/ready` = 200 w `app-standby` i stan UP serwera `dr` w bramie | ≤ 10 s |
| 6 | Test dymny przez bramę: zamówienie testowe kluczem testowym | ≤ 5 s |
| 7 | Zapis `T_restored`, raport RTO/RPO z `rpo-probe`, zrzut dashboardu do `evidence/` | automatycznie |
| 8 | Po przełączeniu: harmonogram kopii w DR, zgłoszenie incydentu, zaplanowanie RB-04 | po teście |

- **Weryfikacja:** alert AL-01 rozwiązany, zapisy kontrolne zwracają 2xx, dashboard pokazuje aktywny ośrodek DR.
- **Wycofanie:** jeśli promocja się nie powiedzie — RB-03 (odtworzenie z repozytorium do nowej instancji w DR).
- **Cel części technicznej (kroki 1–6):** ≤ 60 s.

### RB-01P Przełączenie planowe (switchover) — Won't (ADR-012)

Stosowane przy pracach serwisowych lub po alercie predykcyjnym AL-11, zanim usługa ulegnie awarii.

1. Brama: serwer `edge` w stan `drain`, a następnie MAINT — nowe zapisy wstrzymane.
2. Oczekiwanie, aż `pg_last_wal_replay_lsn()` repliki zrówna się z `pg_current_wal_lsn()` w Edge — wtedy RPO = 0.
3. Czyste zatrzymanie `db-primary`.
4. Promocja repliki i kroki 5–8 z RB-01.

Cel: niedostępność ≤ 60 s, RPO = 0.

### RB-02 Odtworzenie do punktu w czasie, PITR (`make restore TARGET="…"`)

- **Wyzwalacz:** wykryte uszkodzenie logiczne (zgłoszenie, nietypowy spadek liczności, log audytu).

| Krok | Działanie |
|---|---|
| 1 | Wstrzymanie zapisów: oba serwery w bramie w stanie MAINT (odpowiedź 503 ze stroną serwisową) — `T_decision` |
| 2 | Zabezpieczenie dowodów: eksport logów z Loki, kopia wolumenu bazy do analizy |
| 3 | Wyznaczenie `T_target` z logu audytu (`log_statement = 'mod'`): moment tuż przed pierwszą szkodliwą transakcją |
| 4 | `SELECT pg_switch_wal()` na bazie głównej i potwierdzenie archiwizacji (jeśli baza działa) |
| 5 | Odtworzenie do nowego wolumenu: `pgbackrest --stanza=feniks --type=time --target="<T_target>" --target-action=promote restore` (klucz tylko do odczytu `pgbr-reader`) |
| 6 | Start instancji i weryfikacja: `pg_amcheck`, złota suma kontrolna, liczności, brak zmian po `T_target` |
| 7 | Podmiana wolumenu `db-primary` (stary zachowany do analizy), start `app-primary`, zdjęcie MAINT — `T_restored` |
| 8 | Odbudowa repliki DR z nowego primary (pgBackRest `--type=standby`), nowa kopia pełna, raport |

Transakcje zatwierdzone między `T_target` a wstrzymaniem zapisów nie wracają automatycznie — ich listę z logu audytu przekazujemy do ręcznej weryfikacji. To świadomy koszt PITR, raportowany w każdym teście DR-02.

### RB-03 Odtworzenie katastroficzne (utrata obu baz)

1. Nowa instancja w DR odtworzona z repozytorium do najnowszego stanu (bez `--target`), hasło szyfrowania pobrane z depozytu.
2. Weryfikacja jak w RB-02, krok 6.
3. Przełączenie bramy na DR, uruchomienie harmonogramu kopii w DR, odbudowa Edge jako repliki (RB-04).

Cel: ≤ 60 min, RPO ≤ 5 min (`archive_timeout` + czas przesłania segmentu).

### RB-04 Planowy powrót do Edge (`make failback`)

1. Naprawiony Edge odbudowany jako replika nowego primary (DR): `pg_rewind`, a jeśli to niemożliwe — pgBackRest `--type=standby --delta`.
2. Weryfikacja synchronizacji (opóźnienie bliskie zeru) i odczytu.
3. W oknie serwisowym: RB-01P w kierunku DR → Edge (RPO = 0).
4. Przywrócenie ról w bramie (`edge` aktywny, `dr` zapasowy), replikacja Edge → DR, harmonogram kopii w Edge, nowa kopia pełna.

### RB-05 Weryfikacja kopii na żądanie (`make verify`)

`pgbackrest verify` oraz pełny test odtworzenia jak w `backup-verifier`, z raportem w `evidence/`.

## 7. Zapobieganie split-brain

1. **Odgrodzenie przed promocją** — skrypt failover najpierw wyłącza Edge z bramy i zatrzymuje jego usługi, dopiero potem promuje replikę.
2. **Utrwalony stan MAINT** — stan serwera `edge` zapisujemy w pliku stanu bramy (`server-state-file`), więc wracający Edge nie przyciąga ruchu ani po restarcie, ani po przeładowaniu konfiguracji.
3. **Stary primary nigdy nie wraca jako primary** — wyłącznie jako replika (RB-04).
4. **Blokada w skrypcie** — skrypt odmawia promocji, jeśli Edge odpowiada, a odgrodzenie się nie powiodło.
5. **Weryfikacja** — test SEC-09: po przełączeniu uruchamiamy stary primary i sprawdzamy, że nie dostaje ruchu ani zapisów.

## 8. Metodyka pomiaru RTO/RPO

```mermaid
flowchart LR
    A["Ostatni zapis<br/>zachowany"] -->|RPO| B["T_fail<br/>awaria"]
    B -->|TTD| C["T_detect<br/>alert"]
    C -->|reakcja| D["T_decision<br/>start procedury"]
    D -->|"RTO techniczne"| E["T_restored<br/>usługa działa"]
```

**Instrumenty:**

- `rpo-probe` co 1 s (w razie potrzeby co 0,2 s) wysyła przez bramę zapis kontrolny `POST /api/v1/heartbeat` z rosnącym numerem `seq`. Zapis jest **potwierdzony**, gdy klient otrzyma odpowiedź 2xx — API odpowiada dopiero po zatwierdzeniu transakcji. Każda próba trafia do lokalnego logu JSONL (`seq`, czas wysłania, status, czas potwierdzenia).
- Skrypty chaos zapisują `T_fail` (chwilę wstrzyknięcia awarii); Alertmanager — `T_detect`; skrypt procedury — `T_decision`.
- Wszystkie kontenery korzystają z zegara hosta (UTC, milisekundy), więc znaczniki są porównywalne bez korekty przesunięć (ograniczenie L-08).

**Definicje:**

- `T_restored` — pierwszy potwierdzony zapis kontrolny po awarii, po którym usługa działa nieprzerwanie co najmniej 10 s.
- **RTO całkowite** = `T_restored − T_fail`; **RTO techniczne** = `T_restored − T_decision`; **TTD** = `T_detect − T_fail`.
- **RPO:** niech *A* to zbiór zapisów potwierdzonych przed `T_fail`, a *P* — zbiór zapisów obecnych w bazie po odtworzeniu. Utracone zapisy to *A \ P*. **RPO** = czas potwierdzenia ostatniego zapisu z *A* minus czas potwierdzenia ostatniego zapisu z *A*, który jest w *P*; brak utraconych zapisów oznacza RPO = 0. Raportujemy też liczbę utraconych zapisów.
- W DR-02 raportujemy osobno: utratę danych sprzed incydentu (RPO) oraz liczbę zapisów wykonanych po `T_target`, które PITR świadomie odrzuca.

**Powtórzenia i raport:** DR-01 i DR-02 — co najmniej 5 przebiegów. Raportujemy minimum, medianę, 90. percentyl i maksimum oraz porównanie z celami NFR-01…NFR-04. Każdy przebieg zapisuje `report.json`, oś czasu zdarzeń, alerty z Alertmanagera i zrzut dashboardu w `evidence/<test>/<data>/` z sumami SHA-256.

**Eksperyment dodatkowy (rozszerzenie):** RPO replikacji asynchronicznej przy różnych warunkach tunelu — 0 ms, 50 ms, 200 ms opóźnienia oraz ograniczenie pasma do 1 Mbit/s (Toxiproxy). Wynik pokazuje, kiedy cel RPO ≤ 30 s przestaje być osiągalny.

## 9. Kampania testów DR

| Test | Scenariusz | Powtórzenia | Termin |
|---|---|---|---|
| DR-01 | A1 — awaria ośrodka (S5), failover | ≥ 3 (docelowo 5) | 14–20.12.2026, uzupełnienie 02–08.01.2027 |
| DR-02 | A2 — uszkodzenie logiczne (S6), PITR | ≥ 3 (docelowo 5) | 14–20.12.2026, uzupełnienie 02–08.01.2027 |
| DR-03 | A3 — odtworzenie wyłącznie z repozytorium (Should) | 1 | 02–08.01.2027 |
| DR-04 | A4 — przerwa łącza WAN i nadrabianie (Should) | ≥ 2 | 14–20.12.2026 |
| DR-05 | A5 — planowy powrót do Edge (Should) | ≥ 2 | 02–08.01.2027 |
| DR-06 | test odtworzenia przez `backup-verifier` (Should; w zakresie Must — RB-05 na żądanie) | codziennie | od M4 |

Szczegółowe kroki i kryteria zaliczenia: [09. Plan testów](09-plan-testow.md).

## 10. Wyniki pomiarów

Tabela zostanie uzupełniona po kampanii testów (odbiór M5).

| Test | Przebiegi | RTO całkowite (mediana / maks.) | RTO techniczne (mediana / maks.) | RPO (mediana / maks.) | Utracone zapisy (maks.) | Cel | Wynik |
|---|---|---|---|---|---|---|---|
| DR-01 | 0/3 (docelowo 5) | — | — | — | — | ≤ 5 min / ≤ 60 s / ≤ 30 s | do wykonania |
| DR-02 | 0/3 (docelowo 5) | — | — | — | — | ≤ 30 min / ≤ 5 min | do wykonania |
| DR-03 | 0/1 | — | — | — | — | ≤ 60 min / ≤ 5 min | do wykonania |
| DR-05 | 0/2 | — | — | — | — | RPO = 0 | do wykonania |

**Pomiary wstępne z dowodu wykonalności (23.11.2026) — nie zastępują testów DR.** Na uproszczonym środowisku (bez bramy i aplikacji, mała baza) PoC-1 zmierzył promocję repliki 0,17 s i pierwszy zapis 0,32 s po awarii, bez utraconych potwierdzonych zapisów (3 przebiegi, zapis co 100 ms, opóźnienie WAN 20 ms). PoC-2 odtworzył bazę 12 MB do chwili sprzed incydentu S6 w 1,1 s z identyczną sumą kontrolną. Czasy nie obejmują wykrycia awarii ani decyzji operatora. Szczegóły: [dokument 13](13-dowod-wykonalnosci.md).

## 11. Ograniczenia

- Replikacja asynchroniczna dopuszcza utratę danych przy nagłej awarii (L-03).
- Przełączenie jest półautomatyczne — RTO całkowite zależy od reakcji operatora (L-04).
- Odgrodzenie realizuje operator z dostępem do Dockera; w produkcji służyłoby do tego API chmury lub IPMI (L-07).
- Wspólny zegar hosta upraszcza pomiary; w środowisku rozproszonym potrzebna byłaby synchronizacja NTP i korekta przesunięć (L-08).
- Magazyn S3 działa na jednym węźle, bez redundancji samego magazynu (L-09).
- Wyniki dotyczą małej bazy (setki MB); czasy odtworzenia rosną wraz z rozmiarem danych (L-10).

Pełna lista ograniczeń: [12. Środowisko i powtarzalność](12-srodowisko-i-powtarzalnosc.md).
