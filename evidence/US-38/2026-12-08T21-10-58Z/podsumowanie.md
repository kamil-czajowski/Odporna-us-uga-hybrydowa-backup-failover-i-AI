# US-38 — przebiegi scenariuszy awarii S1, S5, S6, S7 na żywym laboratorium

> **Projekt:** FENIKS — temat 07 · **Zadanie:** US-38 (#38) · **Przebiegi:** 08.12.2026, 21:10–21:37 UTC · **Wykonawca:** Cloud/DevOps (agent Claude Code) · **Kod:** `chaos/` ([`chaos/README.md`](../../../chaos/README.md)) · **Scenariusze:** dokument 08, rozdział 3.2

## Wynik w skrócie

- **Wszystkie scenariusze z zakresu US-38 uruchomione na żywym laboratorium:** S1 (dwa przebiegi do awarii i wariant DR-04), S5, S6, S7. Sześć logów wstrzyknięć jest zgodnych ze schematem `feniks-chaos/1` ([`walidacja.txt`](walidacja.txt), kod 0).
- **S1 doprowadził do rzeczywistej awarii:** PANIC `No space left on device` przy tworzeniu segmentu WAL na wolumenie tmpfs 192 MiB (201 326 592 B). W przebiegu po poprawce awaria nastąpiła **300,7 s** po odcięciu łącza (plan 315,5 s, −4,7%). Kontener `db-primary` zakończył się kodem 1. OOM wykluczony: `OOMKilled=false`, `oom` i `oom_kill` = 0.
- **S5:** `db-primary` zabity sygnałem KILL. T_fail = 2026-12-08T21:18:22.049Z. Kontener `app-primary` jeszcze nie istnieje (US-10, US-11), więc zdarzenie zapisano jako `pominiete`.
- **S6:** 337 zamówień nadpisanych, 80 usuniętych razem z 240 pozycjami. Cel PITR: `t_target` = 2026-12-08T21:18:15.821474Z (xid 47469, LSN 0/726C948).
- **S7:** zdarzenia niegroźne bez awarii: drgania łącza 110 ± 14 ms przez 13,9 s, pik zapisu 75 s, a kopia pełna `pominiete`, bo pgBackRest nie jest jeszcze skonfigurowany (US-22). Na końcu replikacja `streaming`, łącze bez toksyn.
- **Obserwacja dla cech AI (US-34, US-39):** tuż przed awarią S1 `safe_wal_size` slotu wynosił ok. 1,84 GiB, choć wolumen WAL był zapełniony w 100%. O bliskiej awarii mówi wolne miejsce na systemie plików (`df`, `node_filesystem_avail_bytes`), a nie metryki slotu.

## 1. Środowisko

| Element | Wartość |
|---|---|
| Host | Docker Desktop 29.7.2 (serwer i klient), Compose 5.3.1, aarch64, 10 CPU, 7,75 GiB RAM maszyny wirtualnej; Python 3.13.12 |
| Usługi | `db-primary db-replica vpn-link object-storage prometheus grafana alloy pg-exporter-edge pg-exporter-dr node-exporter-edge node-exporter-dr blackbox` (dokument 12, rozdział 5), potem `tests/infra/lab/bootstrap.sh` |
| Pliki Compose | `docker-compose.yml` + nakładka `chaos/compose.s1.yml` (`COMPOSE_FILE`) we wszystkich przebiegach: pg_wal bazy głównej na wolumenie tmpfs 192 MiB, `max_wal_size=64MB`, `min_wal_size=32MB` |
| PostgreSQL | 18.7 (`feniks/postgres-pgbackrest:18.7`, obraz bazowy przypięty skrótem w `db/image/Dockerfile`); limit pamięci `db-primary` 512 MiB |
| Archiwizacja i kopie | brak (US-22 w toku): `archive_mode=off`, `pgbackrest info` — `missing stanza path` |
| Usługa zamówień | brak (US-10, US-11) — ruch zapisu tworzy generator WAL scenariuszy w bazie `postgres` (schemat `feniks_chaos`) |
| Dane S6 | schemat `db/init/20-schema.sql` z PR #59 (US-10) wczytany ręcznie do bazy `orders` (poza tą gałęzią), dane syntetyczne: [`dodatkowe/S6-dane-testowe.sql`](dodatkowe/S6-dane-testowe.sql) (2000 zamówień po 3 pozycje) |
| Sekrety | testowe, wygenerowane poza repozytorium; dowody sprawdzone pod kątem wszystkich wartości z katalogu sekretów — 0 trafień |

Wersje obrazów i limity kontenerów: [`dodatkowe/srodowisko-1.txt`](dodatkowe/srodowisko-1.txt) (po przebiegu 5) i [`dodatkowe/srodowisko-2.txt`](dodatkowe/srodowisko-2.txt) (po przebiegu 6). Identyfikatory obrazu bazy różnią się między plikami. Przy magazynie obrazów containerd identyfikator to skrót indeksu OCI, który zmienia się przy każdym `up --build`. Obraz bazowy i wersja serwera (18.7) są w obu przebiegach te same.

## 2. Przebiegi

Kolejność jak w tabeli. Przebiegi 1–5 działały na kodzie z commita `c7cbd3b`. Przebieg 6 działał z poprawką regulacji tempa S1, zatwierdzoną jako `6c20b0d` tuż po starcie przebiegu.

| Nr | Katalog | Scenariusz i opcje (`start.parametry.opcje`) | Ziarno | Wynik (`koniec`) | Rezultat |
|---|---|---|---|---|---|
| 1 | [`2026-12-08T21-10-58Z-S7`](2026-12-08T21-10-58Z-S7/) | S7 `--czas-s 240 --liczba 3` | 27 | `ok` | 3 zdarzenia, bez awarii (rozdział 6) |
| 2 | [`2026-12-08T21-15-06Z-S1`](2026-12-08T21-15-06Z-S1/) | S1, wariant DR-04: `--przerwa-s 60 --przed-s 30 --po-awarii-s 90` | 4 | `ok` | przerwa łącza 60,1 s; replika nadrobiła po 5,7 s (rozdział 4) |
| 3 | [`2026-12-08T21-18-15Z-S6`](2026-12-08T21-18-15Z-S6/) | S6 `--bez-pitr` | 11 | `uszkodzenie` | 337 nadpisanych, 80 usuniętych zamówień (rozdział 5) |
| 4 | [`2026-12-08T21-18-21Z-S5`](2026-12-08T21-18-21Z-S5/) | S5 `--po-awarii-s 20` | 5 | `awaria` | `db-primary` zabity, `app-primary` pominięty (rozdział 5) |
| 5 | [`2026-12-08T21-18-58Z-S1`](2026-12-08T21-18-58Z-S1/) | S1 `--degradacja-s 300 360` (kod przed poprawką) | 3 | `awaria` | PANIC po 244,8 s, plan 315,5 s (−22,4%) |
| 6 | [`2026-12-08T21-27-42Z-S1`](2026-12-08T21-27-42Z-S1/) | S1 `--degradacja-s 300 360` (po poprawce) | 3 | `awaria` | PANIC po 300,7 s, plan 315,5 s (−4,7%) |

Wszystkie przebiegi zakończyły się wynikiem zgodnym z planem scenariusza, czyli kodem wyjścia 0 (README, rozdział 4). Zakres degradacji S1 zawężono do 300–360 s, żeby przebiegi zmieściły się w oknie dostępu do wspólnego Dockera. Domyślny zakres to 300–1200 s.

Przebieg 5 działał na bazie uruchomionej ponownie po S5 (rozdział 5). Przed przebiegiem 6 środowisko postawiono od nowa (`down -v`, `up`, `bootstrap.sh`).

## 3. S1 — przerwa tunelu WAN, zapełnienie wolumenu WAL, awaria bazy

| Pomiar | Przebieg 5 (przed poprawką) | Przebieg 6 (po poprawce) |
|---|---|---|
| Odcięcie łącza (`wstrzykniecie odciecie_lacza_wan`, proxy `dr-s3` i `edge-pg`) | 21:19:58.508Z | 21:28:42.468Z |
| Wolne miejsce na WAL przy odcięciu | 112 MiB z 192 MiB | 128 MiB z 192 MiB |
| Wolne < 50% / < 25% / < 10% (od odcięcia) | 175,6 s / 230,7 s / 235,7 s | 100,5 s / 220,7 s / 240,7 s |
| Pierwszy ENOSPC w logu bazy | 21:24:01.445 — checkpointer, `ERROR` | 21:33:43.210 — od razu `PANIC` |
| PANIC (`awaria panic_wal_pelny`) | 21:24:03.283 — proces klienta (połączenie generatora) | 21:33:43.210 — autovacuum worker |
| **Czas do awarii** (odcięcie → linia PANIC) | **244,775 s** | **300,742 s** |
| Plan (ziarno 3) | 315,514 s | 315,514 s |
| Odchylenie od planu | −70,7 s (−22,4%) | −14,8 s (−4,7%) |
| Generator: WAL i średnie tempo | 162,3 MiB, 544,7 KiB/s | 141,9 MiB, 403,2 KiB/s |
| Kontener po awarii | `exited`, kod 1, `OOMKilled=false`, 21:24:03.394Z | `exited`, kod 1, `OOMKilled=false`, 21:33:43.328Z |
| Pamięć cgroup: `memory.peak` / shmem maks. / anon maks. | 512,0 / 284,4 / 44,8 MiB | 512,0 / 332,3 / 53,1 MiB |
| `memory.events`: `oom` / `oom_kill` | 0 / 0 | 0 / 0 |

**Przebieg awarii** (oba przebiegi, `db-primary.log`). Najpierw PANIC przy zapisie `pg_wal/xlogtemp.<pid>`. Postmaster kończy wszystkie procesy i zaczyna odtwarzanie po awarii, które samo pada (`FATAL: could not write to file "pg_wal/xlogtemp…": No space left on device`). Potem `database system is shut down` i kontener kończy się kodem 1. To trwały stan awarii: bez zwolnienia miejsca na WAL baza nie wystartuje. Po awarii wolumen był zajęty w 100% (`df` z `node-exporter-edge`: [`dodatkowe/S1-1-wolumen-wal-po-awarii.txt`](dodatkowe/S1-1-wolumen-wal-po-awarii.txt), [`dodatkowe/S1-2-wolumen-wal-po-awarii.txt`](dodatkowe/S1-2-wolumen-wal-po-awarii.txt)). Katalogu `pg_wal` nie da się wylistować z eksportera, bo ma prawa 0700 użytkownika `postgres`.

**Pamięć.** `memory.peak` dochodzi do limitu 512 MiB, ale przez pamięć podręczną plików, którą jądro odzyskuje. Pamięć niezwalnialna to shmem (tmpfs z WAL plus pamięć współdzielona PostgreSQL), najwyżej 332 MiB, oraz pamięć anonimowa, najwyżej 53 MiB. Liczniki `oom` i `oom_kill` cgroup pozostały 0, a Docker zgłasza `OOMKilled=false`. Awarię spowodował wolumen (ENOSPC), nie pamięć.

**Metryki slotu przed awarią.** Ostatnia próbka przed PANIC (przebieg 6, 21:33:38.275Z, `obserwacje.jsonl`):

- wolumen WAL zajęty w 100%: 201 326 592 B, wolne 0 B;
- slot `dr_slot`: nieaktywny, `wal_status=extended`, zatrzymany WAL 166,6 MiB (174 696 464 B);
- `safe_wal_size`: 1 973 486 056 B (ok. 1,84 GiB).

`safe_wal_size` liczy zapas względem `max_slot_wal_keep_size` (2 GB), a nie względem miejsca na dysku. Cecha „wolne miejsce na WAL” musi więc pochodzić z systemu plików.

**Dlaczego przebieg 5 odbiegł od planu i co poprawiono.** W kodzie przed poprawką tempo bazowe liczono tylko na początku odcinka ruchu, co 36–87 s. W ostatnim odcinku mnożnik 1,39 działał bez korekty przez 39 s aż do awarii. WAL spoza generatora (punkty kontrolne, autovacuum) korygowano tylko na granicach odcinków. Poprawka `6c20b0d` wprowadza trzy zmiany:

- tempo przeliczane jest przy każdym kroku generatora (co 5 s) z bieżącej pojemności na nowy WAL;
- pojemność = wolne miejsce + segmenty przygotowane zawczasu + segmenty do odzysku przy najbliższym punkcie kontrolnym − 1 segment;
- minimalny horyzont wynosi 15 s, a minimalna pojemność — 1 segment.

Przebieg 6 z tym samym ziarnem zakończył się 14,8 s przed planem, czyli w granicach minimalnego horyzontu. Historia tempa jest w zdarzeniu `stan_po_awarii` (`parametry.tempo`).

## 4. S1, wariant DR-04 — przerwa łącza bez awarii

| Pomiar | Wartość |
|---|---|
| Odcięcie łącza / przywrócenie | 21:15:36.514Z / 21:16:36.648Z (przerwa 60,133 s) |
| WAL zatrzymany przez slot `dr_slot` w chwili przywrócenia | 10 034 224 B (9,6 MiB) |
| Replika znów odbiera WAL (`znacznik replika_polaczona`) | 5,707 s po przywróceniu |
| Replika odtworzyła cały zaległy WAL (`znacznik replika_nadrobila`) | 5,707 s po przywróceniu |
| Ruch zapisu | tempo bazowe 128 KiB/s z mnożnikami odcinków; 27,3 MiB WAL, średnio 151,8 KiB/s |
| Stan końcowy | normalny: replikacja `streaming`, łącze bez zmian |

Rozdzielczość pomiaru to ok. 1 s (sprawdzanie co sekundę). Ok. 5 s do ponownego połączenia zgadza się z domyślnym `wal_retrieve_retry_interval` repliki, który wynosi 5 s. Przy 9,6 MiB zaległości replika nadrobiła ją w tym samym kroku pomiaru, w którym się połączyła.

## 5. S5 i S6

**S5 — nagła awaria ośrodka Edge** ([`2026-12-08T21-18-21Z-S5`](2026-12-08T21-18-21Z-S5/wstrzykniecia.jsonl)):

- `app-primary` — `pominiete`, przyczyna `brak_kontenera`;
- `wstrzykniecie docker_kill` o 21:18:22.049Z (T_fail dla DR-01): polecenie trwało 155 ms, kontener `db-primary` zatrzymany o 21:18:22.067Z z kodem 137 (KILL), `OOMKilled=false`;
- przed awarią LSN bazy głównej 0/7342508. Po 20 s replika miała odebrany i odtworzony ten sam LSN, czyli nie zgubiła WAL — przy braku ruchu w chwili awarii. Odbiornik WAL rozłączony.

Przywrócenie bez przełączenia (laboratorium) sprawdzono poleceniem z `parametry.przywracanie`:

```bash
docker compose -f docker-compose.yml -f chaos/compose.s1.yml up -d db-primary
```

Log ponownego startu bazy: [`dodatkowe/S5-przywrocenie-db-primary.log`](dodatkowe/S5-przywrocenie-db-primary.log). Odtwarzanie po awarii objęło zakres od 0/40003E0 do 0/73423B0. Baza przyjmowała połączenia o 21:18:48.287Z, a replika przejęła slot `dr_slot` o 21:18:52.114Z. WAL na tmpfs przetrwał zabicie bazy, bo wolumen trzyma zamontowany `node-exporter-edge` — tak zakłada nakładka S1.

**S6 — uszkodzenie logiczne zamówień** ([`2026-12-08T21-18-15Z-S6`](2026-12-08T21-18-15Z-S6/wstrzykniecia.jsonl)):

| Pomiar | Wartość |
|---|---|
| Plan (ziarno 11) | odsetek nadpisanych 0,1656, usuniętych 0,0368; ofiary wybiera kubełek `hashtextextended(id::text, 11)` modulo 1 000 000 (progi 165 600 i 202 400) |
| Konto | `postgres` (superużytkownik, gniazdo lokalne), jedna transakcja |
| `t_target` (zegar serwera tuż przed pierwszą szkodliwą instrukcją) | **2026-12-08T21:18:15.821474Z**, xid 47469, LSN przed 0/726C948 |
| Zatwierdzenie transakcji | 21:18:15.827642Z, LSN po 0/7336F10 |
| Zmiany | 337 zamówień nadpisanych (`status='cancelled'`, `total=0`), 80 zamówień i 240 pozycji usuniętych |
| Zapis zmian | `S6-zmiany.jsonl`, 657 rekordów przed i po zmianie; SHA-256 `a5d09279…` zgodny z logiem |
| Odcisk przed | 2000 zamówień, 6000 pozycji, 0 anulowanych, suma 888 168,80 |
| Odcisk po | 1920 zamówień, 5760 pozycji, 337 anulowanych, suma 702 249,38 |

PITR nie był możliwy (brak archiwizacji WAL i kopii), dlatego przebieg wymagał `--bez-pitr`. Bez tej opcji skrypt odmawia. Cel PITR (`t_target`, xid, LSN) i sumy MD5 obu tabel przed i po są gotowe do DR-02, gdy powstaną US-22 i US-23.

## 6. S7 — zdarzenia niegroźne

Plan (ziarno 27): 240 s podzielone na 3 sloty po 80 s, po jednym zdarzeniu w slocie.

| Zdarzenie | Plan | Wykonanie |
|---|---|---|
| 1. `drgania_lacza` | start 48,6 s; 13,9 s; oba proxy; `latency` 110 ms, rozrzut 14 ms | 21:11:46.878Z–21:12:00.775Z; 4 toksyny `chaos-s7-1-{upstream,downstream}` na `edge-pg` i `dr-s3`, usunięte po czasie |
| 2. `pik_zapisu` | start 80 s; 75 s; 314,9 KiB/s | 21:12:18.252Z–21:13:34.807Z; 23,1 MiB WAL, średnio 308,6 KiB/s |
| 3. `kopia_pelna` | start 160 s | `pominiete` — `pgbackrest info`: `missing stanza path` (US-22) |

Stan końcowy: baza główna działa, replikacja `streaming`, slot aktywny, oba proxy włączone, brak toksyn.

## 7. Walidacja, testy i sprzątanie

- [`walidacja.txt`](walidacja.txt): `python3 chaos/chaos.py waliduj */wstrzykniecia.jsonl` — 6 logów poprawnych, kod 0.
- [`testy.txt`](testy.txt): 194 testy jednostkowe `tests/chaos` zaliczone, `ruff check` bez uwag (długość linii 120, Python 3.12).
- Po przebiegu 6 i zapisie `srodowisko-2.txt` (21:36:44Z) środowisko usunięto poleceniem `docker compose -f docker-compose.yml -f chaos/compose.s1.yml --profile '*' down -v`. Nie zostały żadne kontenery, wolumeny (także `feniks_edge-wal`) ani sieci projektu `feniks`. Między przebiegami 5 i 6 środowisko usunięto tym samym poleceniem i postawiono od nowa.

## 8. Powtórzenie

Plany przebiegów zależą wyłącznie od ziarna i opcji (`--tylko-plan` wypisuje je bez środowiska). Czasy i zmierzone wartości będą inne. Przebiegu 5 nie da się powtórzyć na obecnym kodzie, bo działał przed poprawką regulacji tempa.

```bash
export COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml FENIKS_OPERATOR="Cloud/DevOps"
```

```bash
docker compose up -d --build db-primary db-replica vpn-link object-storage prometheus grafana alloy pg-exporter-edge pg-exporter-dr node-exporter-edge node-exporter-dr blackbox && tests/infra/lab/bootstrap.sh
```

```bash
python3 chaos/chaos.py S7 --seed 27 --czas-s 240 --liczba 3
```

```bash
python3 chaos/chaos.py S1 --seed 4 --przerwa-s 60 --przed-s 30 --po-awarii-s 90
```

Schemat z PR #59 (do czasu scalenia: `git fetch origin pull/59/head:pr-59`) i dane testowe dla S6:

```bash
git show pr-59:db/init/20-schema.sql | docker exec -i -u postgres feniks-db-primary-1 psql -X -q -v ON_ERROR_STOP=1 -d orders
```

```bash
docker exec -i -u postgres feniks-db-primary-1 psql -X -q -v ON_ERROR_STOP=1 -d orders < evidence/US-38/2026-12-08T21-10-58Z/dodatkowe/S6-dane-testowe.sql
```

```bash
python3 chaos/chaos.py S6 --seed 11 --bez-pitr && python3 chaos/chaos.py S5 --seed 5 --po-awarii-s 20
```

```bash
docker compose up -d db-primary && python3 chaos/chaos.py S1 --seed 3 --degradacja-s 300 360
```

```bash
docker compose --profile '*' down -v
```

## 9. Uwagi

- Brak ruchu biznesowego: do czasu `loadgen` (US-10, US-11) jedynym źródłem zapisu był generator WAL scenariuszy. W przebiegach AI ruch normalny powinien dostarczać `loadgen`.
- Czas wstrzyknięć pochodzi z zegara hosta, a czas PANIC — z zegara serwera bazy (maszyna wirtualna Dockera). Docker Desktop synchronizuje oba zegary.
- Pole `operator` w logach: „Cloud/DevOps (agent Claude Code)”.
- Pliki: każdy katalog przebiegu zawiera `wstrzykniecia.jsonl`. S1 i S7 mają też `obserwacje.jsonl` (próbki co 5 s), S1 — `db-primary.log`, S6 — `S6-zmiany.jsonl`. Sumy kontrolne wszystkich plików: [`SHA256SUMS`](SHA256SUMS), sprawdzenie: `shasum -a 256 -c SHA256SUMS`.
