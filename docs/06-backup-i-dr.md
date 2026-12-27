# 06. Kopie zapasowe, przełączanie i odtwarzanie (DR)

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Cloud/DevOps (współautorzy: Security, AI/Monitoring) · **Status:** wersja końcowa (M7)

> **Zakres:** określa go [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2). Wdrożono RB-01, RB-02 i RB-05, wykonano testy DR-01 i DR-02; elementy niezrealizowane (Should: RB-03, RB-04, DR-03…DR-06) i poza zakresem (Won't: RB-01P) są oznaczone w tekście.

## 1. Cel i zakres

Dokument opisuje, jak FENIKS chroni dane i dostępność usługi zamówień: strategię kopii, replikację, procedury (runbooki) przełączenia, odtworzenia i powrotu, a także **metodykę pomiaru RTO/RPO**, której wyniki są wymaganym elementem MVP tematu 07.

## 2. Scenariusze awarii i cele RTO/RPO

Cele wynikają z uproszczonej analizy wpływu na biznes w [karcie projektu](01-karta-projektu.md).

| ID | Scenariusz | Przykład | Mechanizm | RTO (cel) | RPO (cel) | Test |
|---|---|---|---|---|---|---|
| A1 | Awaria ośrodka Edge | zanik zasilania, awaria serwera | przełączenie na replikę w DR (RB-01) | ≤ 5 min całkowite, ≤ 60 s technicznie | ≤ 30 s | DR-01 |
| A2 | Uszkodzenie logiczne danych | masowy `UPDATE`/`DELETE`, ransomware w bazie | odtworzenie do punktu w czasie (RB-02) | ≤ 30 min | ≤ 5 min dla danych sprzed incydentu | DR-02 |
| A3 | Utrata obu baz | katastrofa, błąd niszczący Edge i replikę | odtworzenie wyłącznie z repozytorium S3 (RB-03 — niezrealizowane, US-62) | ≤ 60 min | ≤ 5 min | DR-03 — niewykonany |
| A4 | Awaria łącza WAN | przerwa tunelu site-to-site | bez przełączenia; replika nadrabia po powrocie łącza | usługa działa | ryzyko RPO rośnie — alerty AL-04 i AL-07 | DR-04 — niewykonany (US-46) |
| A5 | Planowy powrót do Edge | po naprawie ośrodka lokalnego | przełączenie planowe (RB-04 — niezrealizowane, US-27) | okno serwisowe ≤ 5 min | 0 | DR-05 — niewykonany |
| A6 | Narastająca awaria przewidziana przez AI | alert predykcyjny AL-11 | przełączenie planowe przed awarią (RB-01P — poza zakresem, Won't) | niedostępność ≤ 60 s | 0 | AI-02 (sam alert) |

## 3. Strategia ochrony danych: reguła 3-2-1-1-0

| Element reguły | Realizacja w FENIKS |
|---|---|
| **3** kopie danych | baza główna (Edge), replika hot standby (DR), repozytorium pgBackRest w magazynie S3 (DR) |
| **2** różne nośniki / technologie | system plików bazy oraz magazyn obiektowy S3 |
| **1** kopia poza ośrodkiem | replika i repozytorium kopii znajdują się w Cloud/DR |
| **1** kopia niezmienna | repozytorium z wersjonowaniem i Object Lock (GOVERNANCE, 7 dni) |
| **0** błędów odtworzenia | test odtworzenia z walidacją danych na żądanie (`make verify`, RB-05); codzienny automatyczny — niezrealizowany (Should, US-63) |

**Replikacja to nie kopia zapasowa.** Replika chroni przed awarią ośrodka (A1), ale każda błędna lub złośliwa zmiana trafia do niej w ciągu sekund. Przed uszkodzeniem logicznym (A2) chronią tylko kopie z archiwum WAL, pozwalające cofnąć się do stanu sprzed incydentu.

Poza bazą chronimy też:

- kod, konfigurację i dashboardy — w Git (zdalne repozytorium i lokalne klony członków zespołu);
- sekrety — `make init` tworzy je osobno na każdej maszynie; depozyt hasła szyfrowania poza hostem to zalecenie, niewdrożone ([dokument 05](05-bezpieczenstwo.md));
- obrazy kontenerów — przez przypięte digesty i możliwość odbudowy z Dockerfile.

## 4. Replikacja

| Parametr | Wartość | Uzasadnienie |
|---|---|---|
| Tryb | strumieniowa, asynchroniczna, hot standby | replikacja synchroniczna spowalniałaby każdy zapis o opóźnienie WAN; ACME akceptuje RPO ≤ 30 s (ADR-004) |
| Połączenie | `primary_conninfo` do `edge-db.vpn:15432`, `sslmode=verify-full`, rola `replicator` | jedyna ścieżka przez tunel, pełna weryfikacja TLS |
| Slot replikacji | fizyczny slot `dr_slot`, `max_slot_wal_keep_size = 2GB` | slot gwarantuje, że WAL nie zniknie przed odebraniem przez replikę, a limit chroni dysk Edge przed zapełnieniem (T-18); po przekroczeniu limitu replika nadrabia z archiwum |
| Zapasowe źródło WAL | `restore_command` = `pgbackrest archive-get` (klucz `pgbr-reader`) | replika nadrabia zaległości z S3 po przerwie łącza |
| Odczyty na replice | `hot_standby = on`, `hot_standby_feedback = off` | replika gotowa do odczytu, bez wpływu na wydajność bazy głównej |
| Monitoring | opóźnienie w sekundach i bajtach, stan slotu, stan połączenia | alert AL-04, panele D1, cechy AI (AL-05 nie ma reguły — Should, US-67) |

**Wdrożenie (US-20, 08.12.2026).** Slot `dr_slot` tworzy inicjalizacja pustego wolumenu bazy głównej ([`db/init/30-replication.sql`](../db/init/30-replication.sql)) z rezerwacją WAL od chwili utworzenia, więc nic nie przepada przed pierwszym połączeniem repliki; replika klonuje bazę przez `pg_basebackup --slot=dr_slot` ([`db/scripts/replica-start.sh`](../db/scripts/replica-start.sh)). `restore_command` jest we wspólnym [`db/config/postgresql.conf`](../db/config/postgresql.conf) (działa tylko w trybie standby), a replika ma własną konfigurację pgBackRest [`db/config/pgbackrest-dr.conf`](../db/config/pgbackrest-dr.conf): repozytorium bezpośrednio w strefie DR (`object-storage:8333`, F09), klucz `pgbr-reader`. W kontroli z przerwą samego połączenia replikacyjnego (wyłączone proxy `edge-pg`, łącze kopii działa) replika odtworzyła nowy segment z archiwum 4 s po jego zarchiwizowaniu (`wal_retrieve_retry_interval` = 5 s), a po włączeniu proxy wróciła do streamingu. Przy przerwie całego tunelu archiwum też nie dostaje WAL z Edge — wtedy replika nadrabia po powrocie łącza: strumieniem albo, gdy slot przekroczył `max_slot_wal_keep_size`, z archiwum. Dowody: [`evidence/US-20-22/2026-12-08T21-37-08Z/`](../evidence/US-20-22/2026-12-08T21-37-08Z/podsumowanie.md).

## 5. Kopie zapasowe

| Parametr | Wartość |
|---|---|
| Narzędzie | pgBackRest ≥ 2.60 (wersja nieprzypięta — [dokument 12, rozdział 3](12-srodowisko-i-powtarzalnosc.md#3-lista-zależności)), stanza `feniks` |
| Repozytorium | S3 (SeaweedFS), bucket `feniks-pgbackrest`, adresowanie path-style, weryfikacja TLS |
| Szyfrowanie | `repo1-cipher-type=aes-256-cbc`, hasło z Docker secret |
| Format kopii | kompresja `zst`, małe pliki w paczkach (`repo1-bundle=y`) — kopia pełna w laboratorium to 5 obiektów S3 zamiast ok. 1270 |
| Archiwizacja WAL | `archive_mode = on`, `archive_command = 'pgbackrest --stanza=feniks archive-push %p'`, `archive_timeout = 60` (ogranicza RPO odtworzenia z kopii) |
| Retencja | `repo1-retention-full=3` (wraz z zależnymi kopiami różnicowymi i WAL); `expire` wykonuje pgBackRest w `backup-scheduler` po każdej udanej kopii (`expire-auto=y`), kluczem `pgbr-writer-edge` — bez `backup-maint` (ADR-012) |
| Niezmienność | wersjonowanie + Object Lock GOVERNANCE 7 dni; `expire` tworzy tylko znaczniki usunięcia, zablokowanych wersji żaden klucz pgBackRest nie usunie |
| Po przełączeniu | nowy primary (DR) archiwizuje WAL na nowej osi czasu kluczem `pgbr-writer-dr` (US-26); kopii pełnych i różnicowych w DR nie ma — niezrealizowane (Should, US-27) |

| Harmonogram | Laboratorium (przyspieszony) | Produkcja (wariant referencyjny) |
|---|---|---|
| Kopia pełna | co 24 h (01:00 UTC) oraz na żądanie; pierwsza — przy starcie `backup-scheduler`, gdy repozytorium jest puste | co tydzień, niedziela 01:00 |
| Kopia różnicowa | co 1 h (o :30 UTC) | codziennie 01:00 |
| Archiwizacja WAL | ciągła, segment najpóźniej co 60 s | ciągła, segment najpóźniej co 60 s |
| `pgbackrest verify` | na żądanie (RB-05); co 24 h — niezrealizowane (US-63) | co 24 h |
| Test odtworzenia (`backup-verifier`) | na żądanie (RB-05); co 24 h — niezrealizowany (US-63) | co tydzień i po każdej kopii pełnej |

**Test odtworzenia (`backup-verifier`):** odtworzenie najnowszej kopii i WAL do końca archiwum w jednorazowym kontenerze → start bazy → walidacja danych (złota suma kontrolna danych historycznych, liczności tabel, `pg_amcheck`) → raport z czasem odtworzenia → usunięcie kontenera.

**Metryki dla D1.** `backup-scheduler` po każdej kopii zapisuje jej czas ([`backup-metrics.sh`](../db/scripts/backup-metrics.sh)), a `make verify` — wynik i czas testu (`feniks_restore_test_success`, `feniks_restore_test_timestamp_seconds`); D1 pokazuje wiek kopii oraz wynik i wiek testu. Reguł AL-06, AL-08 i AL-09 nie ma (Should, US-67).

**Wdrożenie (US-22, 08.12.2026).** Archiwizację WAL wykonuje `db-primary` (`archive_command` w [`db/config/postgresql.conf`](../db/config/postgresql.conf), repozytorium przez tunel według [`db/config/pgbackrest-edge.conf`](../db/config/pgbackrest-edge.conf)), a kopie i retencję — usługa `backup-scheduler` (C05). To obraz bazy z pgBackRest i supercronic v0.2.52, ale bez własnego PostgreSQL:

- pliki klastra `db-primary` widzi przez wspólny wolumen tylko do odczytu, a z serwerem (`pg_backup_start`/`pg_backup_stop`) łączy się przez jego gniazdo uniksowe we wspólnym wolumenie — rola `postgres`, metoda peer, bez hasła i bez dostępu do sieci N04;
- do repozytorium łączy się wyłącznie przez tunel (`dr-s3.vpn:18333`, F08, sieć N05) kluczem `pgbr-writer-edge`; klucz S3 i hasło szyfrowania dostaje jako pliki Docker secrets;
- przy starcie czeka na bazę, tworzy stanzę `feniks` (ponawia co 10 s, dopóki bucket z Object Lock nie jest gotowy), a gdy repozytorium jest puste — od razu robi kopię pełną; potem uruchamia supercronic z harmonogramem [`db/config/backup.crontab`](../db/config/backup.crontab): kopia pełna `0 1 * * *`, różnicowa `30 * * * *` (UTC);
- kopia na żądanie: `make backup TYPE=full` (albo `diff`), stan repozytorium: `docker compose exec -u postgres backup-scheduler pgbackrest --stanza=feniks info`;
- kopie uruchamiamy tylko w `backup-scheduler` ([`db/scripts/backup.sh`](../db/scripts/backup.sh)) — blokada pgBackRest jest lokalna dla kontenera, więc kopia uruchomiona ręcznie w `db-primary` nie byłaby z nią uzgodniona.

Zanim `backup-scheduler` utworzy stanzę (kilkanaście sekund po starcie pustego środowiska), `archive_command` kończy się błędem 103, a PostgreSQL ponawia archiwizację — segmenty czekają w `pg_wal` i trafiają do repozytorium zaraz po utworzeniu stanzy.

**Archiwizacja i kopie w DR po promocji (US-26).** Edge jest odgrodzony przed promocją (RB-01, krok 2), więc stara baza główna nie archiwizuje dalej WAL do wspólnego repozytorium. Zaraz po promocji skrypt failover podmienia w `db-replica` klucz `pgbr-reader` na `pgbr-writer-dr` (`/etc/pgbackrest/conf.d/secrets.conf`) — bez restartu bazy, bo `archive_command` czyta konfigurację przy każdym segmencie; do podmiany WAL czeka w `pg_wal`. Ograniczenie: restart kontenera `db-replica` przywraca klucz odczytu i archiwizacja w DR staje.

**Retencja pod Object Lock.** Po każdej kopii `expire` usuwa z repozytorium kopie pełne starsze niż 3 ostatnie (z zależnymi różnicowymi) oraz WAL sprzed najstarszej zachowanej kopii. W buckecie z wersjonowaniem usunięcie tworzy znaczniki usunięcia: bieżący widok bucketu odpowiada retencji pgBackRest, a poprzednie wersje obiektów są zablokowane (GOVERNANCE, 7 dni) i dają się odczytać. Magazyn przechowuje więc 3 kopie pełne z zależnymi oraz wszystko, co wygasło w ostatnich 7 dniach. Wersji po upływie blokady nikt nie usuwa — reguły cyklu życia i `backup-maint` są Won't (ADR-012). W laboratorium przyrost jest mały (kopia pełna to ok. 4 MB w repozytorium), w produkcji potrzebna byłaby reguła usuwania wersji nieaktualnych.

**Gdy ktoś ukryje kopie (T-03).** Klucz zapisu z przejętego serwera nie usunie wersji plików, ale może je nadpisać albo oznaczyć jako usunięte. Repozytorium wygląda wtedy na puste, a zwykłe odtworzenie kończy się błędem `no backup set found to restore`. Poprzednie wersje zostają w magazynie co najmniej 7 dni od zapisu. pgBackRest odczyta je kluczem odczytu, jeśli podamy chwilę sprzed ataku:

```bash
KIEDY="2026-12-27 17:02:47+00"    # chwila sprzed ataku, UTC
docker compose --profile backup-ops run --rm --no-deps backup-verifier \
    verifier.sh info --repo=1 --repo-target-time="$KIEDY"
docker compose --profile backup-ops run -d --no-deps --name feniks-odtworzenie backup-verifier \
    verifier.sh restore --repo=1 --repo-target-time="$KIEDY"
```

Tak działa test [`tests/security/kopia_po_ataku.py`](../tests/security/kopia_po_ataku.py): ukrywa wszystkie pliki kopii i odtwarza z nich bazę. 27.12.2026 trwało to 1,2 s, złota suma się zgadzała, żadne zamówienie nie zginęło, a AL-07 zgłosił problem 7 min 10 s po ataku ([dowód](../evidence/SEC/2026-12-27T17-02-43Z-kopia-po-ataku/README.md)).

Ograniczenia:

- AL-07 zadziałał, bo zniknęło też archiwum WAL. Ukrycia samych kopii nie zgłosi żaden alert: widać je tylko na D1 jako rosnący wiek kopii (T-13, R-6 w [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium)).
- `make restore` nie przyjmuje opcji `--repo-target-time`, więc polecenia trzeba wpisać ręcznie.
- Naprawa repozytorium, żeby znów przyjmowało kopie, jest poza zakresem (US-55, Won't).

**Obciążenie magazynu (pomiar 08.12.2026).** W pierwszej wersji kopia pełna to ok. 1270 obiektów S3 (jeden na plik klastra), a SeaweedFS po kilku kopiach dochodził do limitu pamięci kontenera (384 MiB). Stąd `repo1-bundle=y` (kopia pełna: 5 obiektów, ok. 1 s) i miękki limit pamięci Go `GOMEMLIMIT=300MiB` w `object-storage`. Sam `GOMEMLIMIT` bez paczek wydłużał kopię pełną do 11–31 s (odśmiecanie przy limicie 0,5 CPU), same paczki nie zatrzymywały wzrostu pamięci. Po zmianach pamięć własna SeaweedFS po 12 kolejnych kopiach to ok. 130 MiB (szczyt cgroup 223 MiB przy limicie 384 MiB), bez spowolnienia kopii.

**Weryfikacja.** [`tests/infra/check-backup.sh`](../tests/infra/check-backup.sh) sprawdza na działającym środowisku harmonogram, archiwizację WAL (wymuszony segment w repozytorium, `archive_timeout`), kopie pełną i różnicową, szyfrowanie surowych obiektów w S3, retencję pod Object Lock, nadrabianie repliki z archiwum przy przerwie łącza i brak sekretów w logach; każda kontrola pozytywna ma kontrolę pokazującą, że metoda wykrywa błąd. Wynik: 37 PASS, 0 FAIL, 0 SKIP — [`evidence/US-20-22/2026-12-08T21-37-08Z/`](../evidence/US-20-22/2026-12-08T21-37-08Z/podsumowanie.md).

## 6. Procedury (runbooki)

RB-01, RB-02 i RB-05 uruchamia Makefile, a skrypty zapisują kroki z czasem, operatorem i wynikiem (`evidence/<runbook>/<czas>/`). RB-01P, RB-03 i RB-04 to niewdrożone projekty procedur.

### RB-01 Przełączenie awaryjne Edge → DR (`make failover`)

Implementacja: [`scripts/failover.py`](../scripts/failover.py) (US-26) — kroki 1–6 i raport `evidence/RB-01/<czas>/` (`report.json`, `timeline.jsonl`, `SHA256SUMS`); krok 7 (RTO/RPO z `rpo-probe`) i SEC-09 wykonuje sterownik testu [`scripts/dr_test.py`](../scripts/dr_test.py). Kod wyjścia 2 = odmowa (replika niegotowa albo odgrodzenie nieskuteczne — blokada split-brain). Pokaz: [M5-demo.md](M5-demo.md).

- **Wyzwalacz:** alert AL-02 EdgeSiteDown lub AL-01, potwierdzony przez operatora. W eksploatacji przełączamy, jeśli przyczyny nie da się usunąć w ciągu 2 min (np. restart kontenera nie pomaga); w testach przełączamy od razu po alercie.
- **Warunki wstępne:** replika działa (`pg_up` w DR = 1), opóźnienie replikacji przed awarią w normie, operator ma dostęp do hosta.

| Krok | Działanie | Czas docelowy |
|---|---|---|
| 1 | `make failover REASON="…"` — zapis decyzji: `T_decision`, operator, powód | 0 s |
| 2 | Odgrodzenie Edge: `set server be_orders/edge state maint` w bramie; zatrzymanie `app-primary` i `db-primary`, jeśli jeszcze działają | ≤ 5 s |
| 3 | Zapis stanu repliki: `pg_last_wal_receive_lsn()`, `pg_last_wal_replay_lsn()`, `pg_last_xact_replay_timestamp()` | ≤ 2 s |
| 4 | Promocja: `SELECT pg_promote(true, 60)` jako `dr_operator` | ≤ 10 s |
| 5 | Oczekiwanie na `/health/ready` = 200 w `app-standby` i stan UP serwera `dr` w bramie | ≤ 10 s |
| 6 | Test dymny przez bramę: zamówienie testowe kluczem `loadgen` | ≤ 5 s |
| 7 | W `make test-dr`: `T_restored` i raport RTO/RPO z `rpo-probe` | automatycznie |
| 8 | Po przełączeniu: zgłoszenie incydentu (kopie w DR i RB-04 — niezrealizowane, US-27) | po teście |

- **Weryfikacja:** alert AL-01 rozwiązany, zapisy kontrolne zwracają 2xx, dashboard pokazuje aktywny ośrodek DR.
- **Wycofanie:** jeśli promocja się nie powiedzie — RB-03 (niezrealizowane): odtworzenie z repozytorium do nowej instancji w DR.
- **Cel części technicznej (kroki 1–6):** ≤ 60 s.

### RB-01P Przełączenie planowe (switchover) — Won't (ADR-012)

Projekt, niewdrożony: prace serwisowe albo alert predykcyjny AL-11, zanim usługa ulegnie awarii.

1. Brama: serwer `edge` w stan `drain`, a następnie MAINT — nowe zapisy wstrzymane.
2. Oczekiwanie, aż `pg_last_wal_replay_lsn()` repliki zrówna się z `pg_current_wal_lsn()` w Edge — wtedy RPO = 0.
3. Czyste zatrzymanie `db-primary`.
4. Promocja repliki i kroki 5–8 z RB-01.

Cel: niedostępność ≤ 60 s, RPO = 0.

### RB-02 Odtworzenie do punktu w czasie, PITR (`make restore TARGET="…"`)

Implementacja: [`scripts/restore.py`](../scripts/restore.py) (US-23). Cel podajemy jako `XID=<xid>` (dokładniej: `--type=xid --target-exclusive`, odtworzenie tuż przed szkodliwą transakcją z logu S6) albo `TARGET="<czas UTC>"`; `INCIDENT="<czas>"` włącza kontrolę braku zmian po incydencie. Odtworzenie wykonuje jednorazowy kontener `backup-verifier` (profil `backup-ops`, strefa kopii N09, klucz `pgbr-reader`) do wolumenu `verifier-pgdata`; stary katalog bazy Edge zostaje w wolumenie `feniks_edge-pgdata-przed-pitr-<czas>` (etykieta `feniks.pitr=true`). Przy niezgodnej walidacji (krok 6) skrypt nie podmienia bazy, a bramy zostają w MAINT.

- **Wyzwalacz:** wykryte uszkodzenie logiczne (zgłoszenie, nietypowy spadek liczności, log audytu).

| Krok | Działanie |
|---|---|
| 1 | Wstrzymanie zapisów: oba serwery w bramie w stanie MAINT (odpowiedź 503 z komunikatem JSON) — `T_decision` |
| 2 | Zabezpieczenie dowodów: log bazy w `db-primary-przed.log`; stary katalog bazy zostaje w wolumenie (krok 7) |
| 3 | Cel: `xid` z logu S6 albo `T_target` z logu bazy (`log_statement = 'mod'`) — moment tuż przed pierwszą szkodliwą transakcją |
| 4 | `SELECT pg_switch_wal()` na bazie głównej i potwierdzenie archiwizacji (jeśli baza działa) |
| 5 | Odtworzenie do nowego wolumenu: `pgbackrest --stanza=feniks --type=time --target="<T_target>" --target-action=promote restore` (klucz tylko do odczytu `pgbr-reader`) |
| 6 | Start instancji i weryfikacja: `pg_amcheck`, złota suma kontrolna, liczności, brak zmian po incydencie (gdy podano `INCIDENT`) |
| 7 | Podmiana danych `db-primary` (stare zachowane do analizy), slot `dr_slot`, start `app-primary` i `backup-scheduler`, zdjęcie MAINT z Edge, zamówienie testowe — `T_restored` |
| 8 | Odbudowa repliki DR z nowego primary (`pg_basebackup` przez tunel, jak przy pierwszym starcie repliki), nowa kopia pełna, raport |

Transakcje zatwierdzone między `T_target` a wstrzymaniem zapisów nie wracają automatycznie — można je odszukać w logu i starym wolumenie bazy. To świadomy koszt PITR, raportowany w DR-02.

### RB-03 Odtworzenie katastroficzne (utrata obu baz)

**Niezrealizowane (Should, US-62).** Projekt procedury:

1. Nowa instancja w DR odtworzona z repozytorium do najnowszego stanu (bez `--target`), hasło szyfrowania pobrane z depozytu.
2. Weryfikacja jak w RB-02, krok 6.
3. Przełączenie bramy na DR, uruchomienie harmonogramu kopii w DR, odbudowa Edge jako repliki (RB-04).

Cel: ≤ 60 min, RPO ≤ 5 min (`archive_timeout` + czas przesłania segmentu).

### RB-04 Planowy powrót do Edge (`make failback`)

**Niezrealizowane (Should, US-27); celu `make failback` nie ma.** Projekt procedury:

1. Naprawiony Edge odbudowany jako replika nowego primary (DR): `pg_rewind`, a jeśli to niemożliwe — pgBackRest `--type=standby --delta`.
2. Weryfikacja synchronizacji (opóźnienie bliskie zeru) i odczytu.
3. W oknie serwisowym: RB-01P w kierunku DR → Edge (RPO = 0).
4. Przywrócenie ról w bramie (`edge` aktywny, `dr` zapasowy), replikacja Edge → DR, harmonogram kopii w Edge, nowa kopia pełna.

### RB-05 Weryfikacja kopii na żądanie (`make verify`)

`pgbackrest verify` oraz pełny test odtworzenia ostatniej kopii w jednorazowym kontenerze `backup-verifier` z walidacją: złota suma (`seed.py --verify`), liczności, `pg_amcheck --heapallindexed`. Implementacja: [`scripts/verify_backup.py`](../scripts/verify_backup.py), raport w `evidence/RB-05/<czas>/`.

## 7. Zapobieganie split-brain

1. **Odgrodzenie przed promocją** — skrypt failover najpierw wyłącza Edge z bramy i zatrzymuje jego usługi, dopiero potem promuje replikę.
2. **Utrwalony stan MAINT** — stan serwera `edge` zapisujemy w pliku stanu bramy (`server-state-file`), więc wracający Edge nie przyciąga ruchu ani po restarcie, ani po przeładowaniu konfiguracji.
3. **Stary primary nigdy nie wraca jako primary** — wyłącznie jako replika (RB-04, niezrealizowane); laboratorium po przełączeniu stawiamy od nowa.
4. **Blokada w skrypcie** — skrypt odmawia promocji, jeśli brama nie potwierdza stanu MAINT albo usługi Edge nadal działają.
5. **Weryfikacja** — test SEC-09 w każdym przebiegu DR-01: stary primary uruchomiony po przełączeniu nie może dostać ruchu ani zapisów.

## 8. Metodyka pomiaru RTO/RPO

```mermaid
flowchart LR
    A["Ostatni zapis<br/>zachowany"] -->|RPO| B["T_fail<br/>awaria"]
    B -->|TTD| C["T_detect<br/>alert"]
    C -->|reakcja| D["T_decision<br/>start procedury"]
    D -->|"RTO techniczne"| E["T_restored<br/>usługa działa"]
```

**Instrumenty:**

- `rpo-probe` co 1 s wysyła przez bramę zapis kontrolny `POST /api/v1/heartbeat` z rosnącym numerem `seq`. Zapis jest **potwierdzony**, gdy klient otrzyma odpowiedź 2xx — API odpowiada dopiero po zatwierdzeniu transakcji. Każda próba to wiersz JSON w logu sondy (`seq`, czas wysłania, status, czas potwierdzenia).
- Skrypty chaos zapisują `T_fail` (chwilę wstrzyknięcia awarii); sterownik testu — `T_detect` (AL-02 z API Prometheusa) i `T_decision`.
- Wszystkie kontenery korzystają z zegara hosta (UTC, milisekundy), więc znaczniki są porównywalne bez korekty przesunięć (ograniczenie L-08).

**Definicje:**

- `T_restored` — pierwszy potwierdzony zapis kontrolny po awarii, po którym usługa działa nieprzerwanie co najmniej 10 s.
- **RTO całkowite** = `T_restored − T_fail`; **RTO techniczne** = `T_restored − T_decision`; **TTD** = `T_detect − T_fail`.
- **RPO:** niech *A* to zbiór zapisów potwierdzonych przed `T_fail`, a *P* — zbiór zapisów obecnych w bazie po odtworzeniu. Utracone zapisy to *A \ P*. **RPO** = czas potwierdzenia ostatniego zapisu z *A* minus czas potwierdzenia ostatniego zapisu z *A*, który jest w *P*; brak utraconych zapisów oznacza RPO = 0. Raportujemy też liczbę utraconych zapisów.
- W DR-02 raportujemy osobno: utratę danych sprzed incydentu (RPO) oraz liczbę zapisów wykonanych po `T_target`, które PITR świadomie odrzuca.

**Powtórzenia i raport:** DR-01 i DR-02 — co najmniej 3 przebiegi (5 — Should, US-68). Raportujemy minimum, medianę, 90. percentyl i maksimum oraz porównanie z celami NFR-01…NFR-04. Każdy przebieg zapisuje `report.json`, oś czasu, zapisy kontrolne, alerty z Prometheusa i logi w `evidence/<test>/<czas>/` z sumami SHA-256.

**Eksperyment dodatkowy — niezrealizowany (Should, US-71):** RPO replikacji asynchronicznej przy opóźnieniu tunelu 0, 50 i 200 ms oraz paśmie 1 Mbit/s (Toxiproxy).

## 9. Kampania testów DR

| Test | Scenariusz | Powtórzenia | Stan |
|---|---|---|---|
| DR-01 | A1 — awaria ośrodka (S5), failover | ≥ 3 (docelowo 5) | wykonany — rozdział 10 |
| DR-02 | A2 — uszkodzenie logiczne (S6), PITR | ≥ 3 (docelowo 5) | wykonany — rozdział 10 |
| DR-03 | A3 — odtworzenie wyłącznie z repozytorium (Should) | 1 | niezrealizowany (US-62) |
| DR-04 | A4 — przerwa łącza WAN i nadrabianie (Should) | ≥ 2 | niezrealizowany (US-46); krótka przerwa łącza: [US-38](../evidence/US-38/2026-12-08T21-54-38Z/podsumowanie.md) |
| DR-05 | A5 — planowy powrót do Edge (Should) | ≥ 2 | niezrealizowany (US-27, US-46) |
| DR-06 | codzienny test odtworzenia przez `backup-verifier` (Should) | codziennie | niezrealizowany (US-63); na żądanie działa RB-05 |

Szczegółowe kroki i kryteria zaliczenia: [09. Plan testów](09-plan-testow.md).

## 10. Wyniki pomiarów

Dwie serie po 3 przebiegi, 12.12 i 27.12.2026: `make test-dr` (każdy przebieg na świeżym środowisku: `down -v`, `make up`, `make seed` — 200 000 zamówień, `rpo-probe` co 1 s). Statystyki: `make dr-report` → [`evidence/DR-analiza/2026-12-27T12-16-28Z/podsumowanie.md`](../evidence/DR-analiza/2026-12-27T12-16-28Z/podsumowanie.md) (min, mediana, p90, maks., wykres `rto.svg`). Wyniki pozostałych testów podaje [dokument 09, rozdział 10](09-plan-testow.md#10-wyniki-końcowe).

| Test | Przebiegi | RTO całkowite (mediana / maks.) | RTO techniczne (mediana / maks.) | RPO (mediana / maks.) | Utracone zapisy (maks.) | Cel | Wynik |
|---|---|---|---|---|---|---|---|
| DR-01 | 6/6 | 41,5 s / 43,5 s | 4,7 s / 5,3 s | 0 s / 0 s | 0 | ≤ 5 min / ≤ 60 s / ≤ 30 s | **zaliczony** (SEC-09 6/6) |
| DR-02 | 6/6 | 23,1 s / 26,1 s | 11,8 s / 15,2 s | 0 s / 0 s | 0 (odrzucone po incydencie: 10–11) | ≤ 30 min / ≤ 5 min | **zaliczony** (złota suma 6/6) |
| DR-03 | 0/1 | — | — | — | — | ≤ 60 min / ≤ 5 min | niezrealizowany (Should, US-62) |
| DR-05 | 0/2 | — | — | — | — | RPO = 0 | niezrealizowany (Should, US-27) |

Uwagi do pomiarów:

- **DR-01:** RTO całkowite to w ok. 89% czas wykrycia (TTD 33–38 s: reguła AL-02 `for: 30s` plus interwał sondy blackbox); decyzję w teście sterownik podejmuje od razu po AL-02, więc w eksploatacji dochodzi czas reakcji operatora (L-04). Procedura RB-01 od decyzji do zamówienia testowego trwa 4–5 s. RPO = 0, bo replikacja przez tunel bez opóźnienia nadąża (opóźnienie repliki < 1 s); w każdym przebiegu SEC-09 — stary Edge uruchomiony ponownie nie dostał ruchu ani zapisów.
- **DR-02:** wykrycie uszkodzenia logicznego modelujemy stałym opóźnieniem 10 s (`--wykrycie-s`); RTO techniczne obejmuje odtworzenie z S3, walidację (złota suma, `pg_amcheck`) i podmianę bazy — 8–15 s dla bazy 104 MB (200 000 zamówień). Odbudowa repliki i kopia pełna po PITR wykonują się po przywróceniu usługi (poza RTO). „Odrzucone po incydencie” to zapisy kontrolne zatwierdzone po `T_target` — PITR je świadomie cofa.
- **Awaria z S1 (próba M3+M4+M5, [`evidence/M3-M4-M5/`](../evidence/M3-M4-M5/2026-12-12T13-25-28Z/podsumowanie.md)):** failover 4,4 s, ale RPO 5 min 37 s — replika nie dostawała WAL od odcięcia łącza. Cel RPO ≤ 30 s dotyczy nagłej awarii (A1); przy degradacji łącza chroni ostrzeżenie AL-11 (3 min 50 s przed awarią) i reakcja operatora.

**Pomiary wstępne z dowodu wykonalności (23.11.2026) — nie zastępują testów DR.** Na uproszczonym środowisku (bez bramy i aplikacji, mała baza) PoC-1 zmierzył promocję repliki 0,17 s i pierwszy zapis 0,32 s po awarii, bez utraconych potwierdzonych zapisów (3 przebiegi, zapis co 100 ms, opóźnienie WAN 20 ms). PoC-2 odtworzył bazę 12 MB do chwili sprzed incydentu S6 w 1,1 s z identyczną sumą kontrolną. Czasy nie obejmują wykrycia awarii ani decyzji operatora. Szczegóły: [dokument 13](13-dowod-wykonalnosci.md).

## 11. Ograniczenia

- Replikacja asynchroniczna dopuszcza utratę danych przy nagłej awarii (L-03).
- Przełączenie jest półautomatyczne — RTO całkowite zależy od reakcji operatora (L-04).
- Odgrodzenie realizuje operator z dostępem do Dockera; w produkcji służyłoby do tego API chmury lub IPMI (L-07).
- Wspólny zegar hosta upraszcza pomiary; w środowisku rozproszonym potrzebna byłaby synchronizacja NTP i korekta przesunięć (L-08).
- Magazyn S3 działa na jednym węźle, bez redundancji samego magazynu (L-09).
- Wyniki dotyczą małej bazy (ok. 100 MB); czasy odtworzenia rosną wraz z rozmiarem danych (L-10).

Pełna lista ograniczeń: [12. Środowisko i powtarzalność](12-srodowisko-i-powtarzalnosc.md).
