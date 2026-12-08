# US-20 i US-22 — replikacja Edge → DR z zapasowym archive-get, kopie pgBackRest w S3

**Wynik: SUKCES** · przebieg: 2026-12-08T21:37:08Z (UTC) · gałąź `feat/US-20-22-replikacja-kopie` · kontrole na działającym środowisku: `check-env.sh` 75 PASS / 0 FAIL / 3 SKIP, `check-backup.sh` 37 PASS / 0 FAIL / 0 SKIP · testy statyczne: 27 passed, `ruff check` bez uwag

Przebieg na czystym środowisku: `docker compose --profile '*' down -v`, potem 13 usług profili `core` i `monitoring` (bez bramy i aplikacji — czekają na US-17, US-10 i US-11), `tests/infra/lab/bootstrap.sh`, `tests/infra/check-env.sh` i `tests/infra/check-backup.sh` — kroki z [dokumentu 12](../../../docs/12-srodowisko-i-powtarzalnosc.md), rozdział 5. Pliki są wyjściem poleceń, bez ręcznych zmian — wyjątek: pierwsza linia `surowe/porownanie/2-bez-paczek-gomemlimit-280MiB-docker-stats.txt` (opis pomiaru dopisany do próbek `docker stats`). Każda kontrola pozytywna ma kontrolę, która pokazuje, że metoda wykrywa błąd (oznaczone „kontrola”).

## Kryteria akceptacji

| Kryterium (zadanie) | Kontrole | Wynik |
|---|---|---|
| ciągła archiwizacja WAL do S3: `archive_command`, `archive_timeout = 60` (US-22) | `check-backup` K4, W1, W2, W6, W7; kontrola W3 | spełnione — wymuszony segment w repozytorium po 0 s (pomiar co 1 s), segment ze zmianą zamknięty przez `archive_timeout` po 60 s |
| `pgbackrest check` przechodzi (US-22) | K5; kontrola K6 — nieistniejący bucket daje błąd 039 | spełnione |
| kopia pełna i różnicowa, widoczne w `pgbackrest info` (US-22) | B1, B2, B4; kontrola B3 — różnicowa 464 B wobec 3,6 MiB kopii pełnej | spełnione |
| repozytorium szyfrowane po stronie klienta (US-22, SEC-10) | E1, E2 — surowe obiekty pobrane kluczem `pgbr-reader` mają kopertę `Salted__` i żadnego jawnego nagłówka; kontrole E3 (ten sam manifest po odszyfrowaniu jest jawny), E4 (błędne hasło → kod 95) | spełnione |
| harmonogram kopii (US-22) | K1–K3 — supercronic jako proces główny `backup-scheduler`, użytkownik `postgres`; `0 1 * * *` pełna, `30 * * * *` różnicowa (UTC) | spełnione |
| retencja w pgBackRest: po więcej niż 3 kopiach pełnych najstarsza wygasa (US-22, ADR-012) | R2–R5; kontrola R1 — przy 2 nowszych kopiach pełnych nic nie wygasa; R6 — Object Lock | spełnione |
| replikacja strumieniowa przez tunel, TLS, slot `dr_slot`, hot standby (US-20) | `check-env` R1–R6, J3–J5 | spełnione — połączenie z adresu tunelu 10.207.5.10, TLSv1.3, slot aktywny |
| `restore_command` = `pgbackrest archive-get` kluczem odczytu (US-20) | `check-env` R7; `check-backup` K7, K8, W4; kontrola W5 — brak segmentu daje kod 1, którego PostgreSQL oczekuje | spełnione |
| replika nadrabia z S3 przy przerwie łącza replikacyjnego i wraca do streamingu (US-20) | G3–G6; kontrole G1 (brak połączenia replikacyjnego), G2 (zmiana nie dociera, dopóki segmentu nie ma w archiwum) | spełnione — `restored log file … from archive` 4 s po zarchiwizowaniu segmentu |
| brak sekretów w logach (docs/05, rozdział 6) | S1 — żadna z 13 wartości sekretów w 8892 liniach logów; kontrola S2 — opcje z sekretami są w logach jako `<redacted>` | spełnione |
| izolacja `backup-scheduler`: tylko N05, z bazą przez gniazdo uniksowe | `check-env` A2, F10–F12; kontrole F13, F14 | spełnione |

## Pomiary (laboratorium, mała baza)

| Miara | Wartość |
|---|---|
| Kopia pełna: 30,4 MB danych klastra, 1268 plików | ok. 1 s (1244 ms), w repozytorium 3,6 MiB (zst + AES-256-CBC), 5 obiektów S3 (`repo1-bundle=y`) |
| Kopia różnicowa bez zmian w danych | 464 B w repozytorium |
| `expire` po kopii | 4–22 ms |
| Start `backup-scheduler` | stanza w 2. próbie (pierwsza przed utworzeniem bucketu — błąd 039, HTTP 404; ponowienie po 10 s), pierwsza kopia pełna od razu po stanzie |
| Okno startowe archiwizacji | 15 nieudanych prób `archive_command` (błąd 103) przed utworzeniem stanzy; WAL czekał w `pg_wal`, po stanzie zarchiwizowany |
| Replika przy wyłączonym proxy `edge-pg` (łącze kopii działa) | segment z archiwum 4 s po zarchiwizowaniu (`wal_retrieve_retry_interval` = 5 s) |
| Powrót do streamingu po włączeniu proxy | replika dogoniła bazę główną po 0 s (pomiar z dokładnością do 1 s) |
| Pamięć `backup-scheduler` (cgroup) | szczyt 42 MiB, spoczynek ok. 14 MiB; limit 128 MiB |
| Pamięć własna SeaweedFS (`anon` z `memory.stat`) | 124 MiB po kontrolach, 127 MiB po 12 kolejnych kopiach; szczyt cgroup 223 MiB przy limicie 384 MiB, `memory.events max` = 0 |

## Ustalenia

1. **Retencja pod Object Lock.** `expire` kluczem `pgbr-writer-edge` usuwa kopie z widoku bucketu (R5), ale w buckecie z wersjonowaniem tworzy tylko znaczniki usunięcia: 5 obiektów wygasłej kopii ma znaczniki usunięcia, a 7 zablokowanych wersji zostaje (R6). Poprzednie wersje są zablokowane w trybie GOVERNANCE do +7 dni i dają się odczytać — magazyn trzyma 3 ostatnie kopie pełne z zależnymi oraz wszystko, co wygasło w ostatnich 7 dniach. Wersji po upływie blokady nikt nie usuwa: reguły cyklu życia i `backup-maint` są Won't (ADR-012, US-25).
2. **Klucz `pgbr-reader` nie odczyta retencji obiektu** (`GetObjectRetention`) w SeaweedFS — listę wersji tak, ale datę blokady kontrola R6 odczytuje kontem break-glass (tylko w teście). Do decyzji Security (US-21, US-54): czy weryfikacja blokady przez `backup-verifier` (US-24) ma dostać to uprawnienie.
3. **Okno startowe.** Zanim `backup-scheduler` utworzy stanzę, `archive_command` zawodzi (błąd 103), a replika przy starcie zapisuje w logu błędy `archive-get` (też 103) — PostgreSQL ponawia archiwizację, a replika przechodzi do streamingu. Bez utraty WAL; widać to w `surowe/db-primary.log` i `surowe/db-replica.log`.
4. **SeaweedFS przy serii kopii — porównanie konfiguracji** (ten sam scenariusz: kontrole, potem kopie na żądanie):

   | Konfiguracja | Obiekty S3 na kopię pełną | Czas kopii pełnej | Pamięć SeaweedFS | Plik |
   |---|---|---|---|---|
   | 1. bez paczek, bez `GOMEMLIMIT` (przebieg 20:51Z) | ok. 1270 | 2–3 s | szczyt cgroup równy limitowi 384 MiB już po kontrolach; odczyt ręczny tuż po przebiegu (bez pliku): ok. 370 MiB pamięci anonimowej, `memory.events max` > 0 | `surowe/porownanie/1-bez-paczek-*` |
   | 2. bez paczek, `GOMEMLIMIT=280MiB` (próba) | ok. 1270 | 11–31 s; SeaweedFS ok. 50% CPU, czyli cały limit 0,5 CPU | ok. 285–293 MiB, odśmiecanie bez przerwy | `surowe/porownanie/2-bez-paczek-gomemlimit-280MiB-docker-stats.txt` |
   | 3. paczki, bez `GOMEMLIMIT` (przebieg 21:02Z) | 5 | ok. 1 s | 224 MiB po kontrolach → 311 MiB po 12 kopiach, szczyt cgroup 382 MiB | `surowe/porownanie/3-paczki-*` |
   | 3a. paczki, `GOMEMLIMIT=300MiB` (próba po przebiegu 3) | 5 | ok. 1 s (pierwsza po restarcie SeaweedFS 10 s) | 125 → 162 MiB po 12 kopiach | `surowe/porownanie/3-paczki-obciazenie-kopie.txt` |
   | **końcowa: paczki + `GOMEMLIMIT=300MiB` w Compose (ten przebieg)** | 5 | ok. 1 s | 124 → 127 MiB po 12 kopiach, szczyt 223 MiB | `surowe/obciazenie-kopie.txt`, `surowe/zasoby-i-stan.txt` |

   Wniosek: same paczki usuwają narzut żądań (kopia 1 s, 250 razy mniej obiektów i znaczników usunięcia), ale nie zatrzymują wzrostu sterty Go; sam `GOMEMLIMIT` przy ok. 1270 obiektach na kopię kończy się ciągłym odśmiecaniem przy limicie CPU. Obie zmiany razem trzymają SeaweedFS daleko od limitu bez spowolnienia kopii. Limitów w Compose nie trzeba podnosić (suma `core` + `monitoring` 3,8 GiB).
5. **Kopie tylko w `backup-scheduler`.** Blokada pgBackRest (`lock-path`) jest lokalna dla kontenera, więc kopia uruchomiona ręcznie w `db-primary` nie byłaby uzgodniona z kopią z harmonogramu. Kopia na żądanie: `docker compose exec backup-scheduler backup.sh full|diff` (do czasu `make backup`, US-19).
6. **Po promocji repliki** `archive_mode = on` uruchamia archiwizację od razu, ale klucz `pgbr-reader` nie zapisze WAL do repozytorium — do podmiany klucza na `pgbr-writer-dr` (US-26) WAL czeka w `pg_wal` nowej bazy głównej. Zasady kopii (retencja, paczki, kompresja) są już w `db/config/pgbackrest-dr.conf`, tak samo jak w Edge (sprawdza to test statyczny).
7. **Obraz o stałej nazwie.** `feniks/postgres-pgbackrest:18.7` budują wszystkie gałęzie, więc po zmianie gałęzi trzeba `docker compose up --build` — obraz bez supercronic `backup-scheduler` wykrywa przy starcie i kończy się czytelnym błędem.

## Jak powtórzyć

Z katalogu głównego repozytorium (sekrety testowe poza repozytorium albo w ignorowanym `secrets/`; na hoście: docker, curl, jq):

```bash
tests/infra/make-test-secrets.sh secrets
docker compose --profile '*' down -v
docker compose up -d --build db-primary db-replica vpn-link object-storage backup-scheduler prometheus grafana alloy pg-exporter-edge pg-exporter-dr node-exporter-edge node-exporter-dr blackbox
tests/infra/lab/bootstrap.sh && tests/infra/check-env.sh && tests/infra/check-backup.sh evidence/US-20-22/$(date -u +%Y-%m-%dT%H-%M-%SZ)/surowe
python -m pytest tests/infra
docker compose --profile '*' down -v
```

`check-backup.sh` zmienia stan laboratorium (kilka kopii pełnych, minuta bez proxy `edge-pg`) — nie uruchamiamy go w trakcie testów DR.

## Środowisko

macOS 27.0.1 (arm64), Docker Desktop: Docker 29.7.2, Compose v5.3.1, 10 CPU i 7,75 GiB pamięci dla Dockera. Obrazy: `feniks/postgres-pgbackrest:18.7` zbudowany z `db/image/` (PostgreSQL 18.7, pgBackRest 2.60.1, supercronic v0.2.52 — suma SHA-256 binarium sprawdzana przy budowaniu; obraz amd64 zbudowany kontrolnie), `chrislusf/seaweedfs:4.54`, `ghcr.io/shopify/toxiproxy:2.13.0`, `amazon/aws-cli:2.42.1` (tylko w kontrolach) — wersje z digestami w `docker-compose.yml` i skryptach testów. Sekrety testowe z `tests/infra/make-test-secrets.sh`, poza repozytorium.

## Pliki

| Plik | Zawartość |
|---|---|
| `bootstrap.txt` | zastępstwo ról (US-29) i bucketu z Object Lock (US-21), kontrola slotu, oczekiwanie na stanzę i replikę |
| `check-env.txt` | kontrole środowiska (US-15, US-18, izolacja `backup-scheduler`, replikacja US-20) |
| `check-backup.txt` | kontrole kopii, archiwizacji WAL, szyfrowania, retencji i archive-get |
| `testy-statyczne.txt` | `pytest -v tests/infra/test_compose.py`, `ruff check`, składnia skryptów |
| `surowe/uruchomienie.txt` | `down -v` i `up --build` (budowanie obrazu z pamięci podręcznej) |
| `surowe/kopia-*.txt` | pełne wyjście pgBackRest kopii na żądanie (z `expire`) |
| `surowe/pgbackrest-info.txt`, `.json` | stan repozytorium po kontrolach |
| `surowe/s3-wersje-wygaslej-kopii-*.json` | wersje i znaczniki usunięcia obiektów wygasłej kopii (lista kluczem `pgbr-reader`) |
| `surowe/db-replica-przerwa-lacza.log` | log repliki z sekcji G (przerwa łącza replikacyjnego) |
| `surowe/db-primary.log`, `db-replica.log`, `backup-scheduler.log` | logi kontenerów z całego przebiegu |
| `surowe/zasoby-i-stan.txt`, `obciazenie-kopie.txt` | pamięć i CPU po kontrolach oraz po 12 kolejnych kopiach |
| `surowe/porownanie/` | wyniki wcześniejszych konfiguracji (ustalenie 4) |

## Integralność i sekrety

Sumy kontrolne: `shasum -a 256 -c SHA256SUMS` (Linux: `sha256sum -c SHA256SUMS`). Przed zapisem w repozytorium każdą wartość z katalogu sekretów testowych (55 wartości: hasła, klucze S3, hasło szyfrowania, linie kluczy prywatnych) wyszukano w plikach tego katalogu i w całej zmianie — 0 trafień; kontrola tej metody na pliku z wstawionym sekretem i jego 12-znakowym prefiksem wykryła oba.
