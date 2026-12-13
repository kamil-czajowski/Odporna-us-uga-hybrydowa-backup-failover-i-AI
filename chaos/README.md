# Scenariusze awarii (chaos) — S1, S5, S6, S7 (US-38)

Skrypty wywołują w laboratorium FENIKS awarie z [dokumentu 08, rozdział 3.2](../docs/08-ai-ml.md#32-scenariusze) i zapisują **log wstrzyknięć** (JSON Lines): co, kiedy i z jakimi parametrami zrobiono. Z logu korzystają zbiór danych AI (US-39) oraz testy DR-01, DR-02 i DR-04 ([dokument 06](../docs/06-backup-i-dr.md), [dokument 09](../docs/09-plan-testow.md)). Scenariusze S2–S4 są poza zakresem (Won't, [ADR-012](../docs/11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2)).

| ID | Scenariusz | Wywołanie | Stan po zakończeniu | Użycie |
|---|---|---|---|---|
| S1 | przerwa tunelu WAN → narastanie WAL w Edge → zapełnienie wolumenu WAL → awaria bazy | API Toxiproxy wyłącza proxy `dr-s3` i `edge-pg`; generator zapisu podnosi WAL | baza Edge po PANIC, łącze odcięte — do decyzji operatora | AI (przykłady pozytywne) |
| S1, wariant DR-04 | przerwa łącza na zadany czas, bez awarii | jak wyżej, `--przerwa-s N` | łącze przywrócone, replika nadrobiła zaległość | DR-04 |
| S5 | nagła awaria ośrodka Edge („zanik zasilania”) | `docker kill` na `app-primary` i `db-primary` | kontenery zatrzymane — do decyzji operatora | DR-01; kontrola modelu |
| S6 | uszkodzenie logiczne: nadpisanie i usunięcie części zamówień | superużytkownik `postgres` w bazie `orders`, jedna transakcja | dane uszkodzone, cel PITR w logu | DR-02 |
| S7 | zdarzenia niegroźne | piki zapisu, kopia pełna pgBackRest (gdy jest), opóźnienie z rozrzutem na łączu 10–60 s | normalny — wszystko wycofane | AI (przykłady negatywne) |

Punkt wejścia — jeden dla wszystkich scenariuszy (docelowo `make chaos S=S1`, Makefile z US-19):

```bash
python3 chaos/chaos.py S1 --help
```

```bash
python3 chaos/chaos.py S7 --seed 27 --tylko-plan
```

## 1. Wymagania i zasady bezpieczeństwa

- Python 3.12+ wyłącznie z biblioteką standardową, Docker CLI z Compose v2, uruchomione środowisko `feniks` ([dokument 12, rozdział 5](../docs/12-srodowisko-i-powtarzalnosc.md#5-instrukcja-uruchomienia)) z rolami (`db/init/10-roles.sh`, US-29) i slotem `dr_slot` (`db/init/30-replication.sql`, US-20) — gotowość sprawdza `tests/infra/lab/bootstrap.sh`.
- Skrypty działają **wyłącznie** na kontenerach projektu Compose `feniks` z etykietami `feniks.lab=true` i `com.docker.compose.service` właściwej usługi. Kontener sprawdzany jest przed pierwszym użyciem, a potem wywoływany po identyfikatorze.
- Łączem steruje **wyłącznie** API Toxiproxy na `http://127.0.0.1:8475` (z hosta, [ADR-010](../docs/11-dziennik-decyzji.md#adr-010-toxiproxy-jako-symulator-łączy-wan)); lista proxy musi być identyczna z `wan/vpn-link.json`. Inny adres API skrypt odrzuca.
- Gdy środowisko nie spełnia warunków (brak kontenera, obce etykiety, łącze nie w stanie normalnym, brak replikacji, brak tabel zamówień, w S1 — brak osobnego wolumenu WAL), scenariusz **odmawia** (kod 2) i niczego nie zmienia; przyczyna trafia do logu i na konsolę.
- Każdy krok, który coś zmienia (wyłączone proxy, toksyna, generator zapisu), od razu rejestruje swoje wycofanie. Przy Ctrl+C, SIGTERM albo błędzie wycofania wykonują się w odwrotnej kolejności, a log kończy się zdarzeniem `koniec` z wynikiem `przerwane` albo `blad`. Wyjątki: zamierzone stany awarii S1 (PANIC bazy) i S5 (zabite kontenery) trwają do decyzji operatora — środowisko nie ma polityki `restart:` ([dokument 03, rozdział 11](../docs/03-architektura.md#11-wdrożenie-profile-compose-i-zasoby)).
- Pole `operator` w logu: zmienna `FENIKS_OPERATOR`, domyślnie nazwa użytkownika systemu (`nieznany`, gdy systemu nie da się o nią zapytać, np. w kontenerze z UID bez wpisu w `/etc/passwd`). Dla dowodów w publicznym repozytorium ustaw rolę, np. `FENIKS_OPERATOR="Cloud/DevOps"`.

## 2. Uruchomienie

Środowisko bez bramy i aplikacji (do czasu US-10, US-11 i US-17) — jak w dokumencie 12, rozdział 5:

```bash
docker compose up -d --build db-primary db-replica vpn-link object-storage backup-scheduler prometheus grafana alloy pg-exporter-edge pg-exporter-dr node-exporter-edge node-exporter-dr blackbox
```

```bash
tests/infra/lab/bootstrap.sh
```

S5, S6, S7 i wariant DR-04 działają na tym środowisku. **S1 do awarii** wymaga świeżego środowiska z nakładką [`compose.s1.yml`](compose.s1.yml): pg_wal bazy głównej na osobnym wolumenie tmpfs 192 MiB (`POSTGRES_INITDB_WALDIR` działa tylko przy initdb, więc najpierw `down -v`). Nakładka montuje ten wolumen także w `node-exporter-edge` (wolne miejsce na WAL jako metryka) i w `backup-scheduler`: w wolumenie danych pg_wal jest dowiązaniem do `/pgwal/pg_wal`, a bez niego pgBackRest przerywa każdą kopię błędem 041. Bez nakładki skrypt odmawia — zapełnianie dysku maszyny wirtualnej Dockera dotknęłoby wszystkich kontenerów na hoście. Wygodnie jest ustawić pliki Compose w zmiennej, żeby każde polecenie `docker compose` (także sprzątanie) użyło nakładki:

```bash
export COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml
```

```bash
make up
```

```bash
make chaos S=S1
```

Z nakładką nie ładujemy danych startowych: S1 z nich nie korzysta, a `make seed` zapisuje ok. 139 MB WAL, czyli większość wolumenu.

Nakładka zmniejsza też `max_wal_size` do 64 MB i `min_wal_size` do 32 MB (przy domyślnym 1 GB mały wolumen zapełniłby się nawet bez przerwy łącza) i montuje wolumen WAL tylko do odczytu w `node-exporter-edge` — tmpfs zostaje wtedy zamontowany po awarii bazy (pliki WAL da się obejrzeć), a eksporter udostępnia `node_filesystem_avail_bytes{mountpoint="/wal"}` (cecha „wolne miejsce na wolumenie WAL”, dokument 08, rozdział 5). Rozmiar 192 MiB dobrano do limitu pamięci `db-primary` (512M), do którego liczą się strony tmpfs: ok. 192 MiB WAL + ok. 145 MiB pamięci współdzielonej + ok. 80 MiB procesów — pierwszy kończy się wolumen (ENOSPC → PANIC), a nie pamięć (OOM). Skrypt zapisuje `memory.peak` i `memory.events` cgroup kontenera i po awarii sprawdza `OOMKilled`. W przebiegach z 08.12.2026 `memory.peak` dochodził do limitu 512 MiB, ale przez pamięć podręczną plików, którą jądro odzyskuje: pamięć współdzielona (razem z tmpfs) najwyżej 332 MiB, anonimowa najwyżej 53 MiB, liczniki `oom` i `oom_kill` — 0.

### Opcje wspólne

| Opcja | Znaczenie |
|---|---|
| `--seed N` | ziarno planu (0…2^63−1); domyślnie losowe, zawsze zapisane w logu — to samo ziarno i opcje dają ten sam plan |
| `--tylko-plan` | wypisuje plan (JSON) i kończy — bez dotykania środowiska |
| `--katalog DIR` | katalog przebiegów (domyślnie `$FENIKS_CHAOS_RUNS` albo `chaos/runs/`, ignorowany przez Git) |
| `--cicho` | bez komunikatów na konsoli (log bez zmian) |

### S1 — przerwa tunelu WAN, zapełnienie wolumenu WAL, awaria bazy

Przebieg: ruch zapisu (`przed_s`) → oba proxy łącza wyłączone (replika i repozytorium S3 tracą łączność, slot `dr_slot` — a po US-22 także nieudana archiwizacja — zatrzymuje WAL w Edge) → degradacja: tempo zapisu = mnożnik odcinka ruchu (losowy, 0,6–1,4) × pojemność na nowy WAL ÷ pozostały czas degradacji, przeliczane przy każdym kroku generatora (co 5 s) — mnożnik zmienia kształt ruchu, ale nie przesuwa awarii → PANIC przy próbie utworzenia segmentu WAL (`No space left on device`) → obserwacja `po_awarii_s`. Czas do awarii liczony jest od odcięcia łącza do linii PANIC w logu bazy.

| Opcja | Domyślnie | Znaczenie |
|---|---|---|
| `--degradacja-s MIN MAKS` | 300 1200 | zakres losowania czasu od odcięcia łącza do awarii (dokument 08, rozdział 3.3: 5–20 min) |
| `--przed-s` | 60 | ruch przed odcięciem łącza |
| `--po-awarii-s` | 180 | obserwacja po awarii (wariant DR-04: po przywróceniu łącza) |
| `--przerwa-s N` | — | **wariant DR-04**: łącze wraca po N s, bez awarii; tempo bazowe ruchu stałe (`--tempo-kibs`, tylko mnożniki odcinków z planu); skrypt mierzy, kiedy replika znów odbiera WAL i kiedy nadrobi zaległość (nie wymaga nakładki) |
| `--tempo-kibs` | 128 | wariant DR-04: tempo bazowe zapisu [KiB/s] |
| `--probkowanie-s` | 5 | odstęp próbek obserwacji |
| `--maks-wolumen-wal-mib` | 1024 | największy dopuszczalny wolumen WAL dla wariantu do awarii |

Ruch zapisu tworzy generator w bazie `postgres` (schemat `feniks_chaos`, wiersze ok. 1 KiB, tempo mierzone w bajtach WAL) — baza `orders` zostaje nietknięta. Gdy archiwizacja WAL jest włączona (US-22), `archive_timeout` przełącza segment co najmniej co tyle sekund i może skrócić czas do awarii poniżej planu — skrypt zapisuje wtedy uwagę w zdarzeniu `stan_przed`.

### S5 — nagła awaria ośrodka Edge

`docker kill --signal KILL` na `app-primary` i `db-primary` jednym poleceniem. Brak kontenera `app-primary` (usługa zamówień czeka na US-10 i US-11) skrypt zapisuje jako `pominiete` z przyczyną; brak `db-primary` — odmowa. `czas` zdarzenia `wstrzykniecie docker_kill` to chwila tuż przed poleceniem — **T_fail do pomiaru RTO w DR-01**. Potem skrypt zapisuje czasy zatrzymania kontenerów (FinishedAt z Dockera) i ostatni WAL odebrany i odtworzony przez replikę (kontekst RPO). Opcja: `--po-awarii-s` (30) — czas obserwacji repliki.

### S6 — uszkodzenie logiczne danych

Superużytkownik `postgres` (gniazdo lokalne przez `docker exec` — konto administracyjne, nie rola aplikacji `app_rw`, która nie ma DELETE) w jednej transakcji nadpisuje część zamówień (`status='cancelled'`, `total=0`) i usuwa inną część razem z pozycjami. Ofiary wybiera skrót identyfikatora z solą równą ziarnu (`hashtextextended`), więc dla tych samych danych i ziarna są to zawsze te same zamówienia. Wymaga tabel `orders` i `order_items` (US-10, `db/init/20-schema.sql`) i danych (`make seed`, US-13).

| Opcja | Domyślnie | Znaczenie |
|---|---|---|
| `--nadpisanie MIN MAKS` | 0.05 0.20 | zakres odsetka nadpisanych zamówień |
| `--usuniecie MIN MAKS` | 0.02 0.10 | zakres odsetka usuniętych zamówień |
| `--min-zamowien` | 50 | odmowa, gdy zamówień jest mniej |
| `--bez-pitr` | — | uszkodź mimo braku archiwizacji WAL i kopii (PITR niemożliwy) — bez tej opcji skrypt wtedy odmawia |

Wynik: `S6-zmiany.jsonl` (każdy zmieniony rekord przed i po zmianie; suma SHA-256 w logu), zdarzenie `znacznik t_target` — czas UTC serwera **tuż przed pierwszą szkodliwą instrukcją** (cel PITR dla RB-02), LSN i identyfikator transakcji — oraz odciski tabel (liczności, suma kwot, MD5) przed i po, do porównania po odtworzeniu.

### S7 — zdarzenia niegroźne

Plan dzieli przebieg na równe sloty, po jednym zdarzeniu w slocie (zdarzenia nigdy na siebie nie nachodzą). Liczba zdarzeń: `--liczba` albo z rozkładu Poissona (`--na-godzine` × czas). Rodzaje:

- `pik_zapisu` — 30–120 s zapisu 100–600 KiB/s; na wolumenie WAL o ograniczonym rozmiarze tempo jest ograniczone do 30% wolnego miejsca, a pik kończy się wcześniej, gdy wolne spadnie poniżej 25% — S7 nie może sam wywołać S1;
- `drgania_lacza` — toksyny `latency` (20–300 ms, rozrzut do połowy opóźnienia) w obu kierunkach na `edge-pg`, `dr-s3` albo obu, przez 10–60 s; nazwy `chaos-s7-<nr>-<kierunek>`, usuwane po czasie i przy każdym przerwaniu;
- `kopia_pelna` — `pgbackrest --stanza=feniks --type=full backup` (w `backup-scheduler`, jeśli działa, inaczej w `db-primary`), tylko gdy `pgbackrest info` potwierdza stanzę (US-22); inaczej zdarzenie `pominiete`.

| Opcja | Domyślnie | Znaczenie |
|---|---|---|
| `--czas-s` | 600 | czas przebiegu (dokument 08, rozdział 3.3: 10 min ruchu normalnego) |
| `--liczba` | z rozkładu Poissona | liczba zdarzeń |
| `--na-godzine` | 6 | średnia liczba zdarzeń na godzinę |
| `--rodzaje` | wszystkie | np. `--rodzaje drgania_lacza,pik_zapisu` |
| `--probkowanie-s` | 5 | odstęp próbek obserwacji |

Na końcu skrypt czeka (do 90 s), aż replikacja wróci do stanu `streaming`, i sprawdza, że łącze nie ma toksyn — inaczej wynik `awaria` (kod 1).

## 3. Log wstrzyknięć (schemat `feniks-chaos/1`)

Każdy przebieg ma katalog `chaos/runs/<przebieg>/` (ignorowany przez Git; kopie dowodowe trafiają do `evidence/US-38/`):

| Plik | Zawartość |
|---|---|
| `wstrzykniecia.jsonl` | **log wstrzyknięć** — jedno zdarzenie JSON na linię, każda linia zapisana od razu na dysk (flush + fsync) |
| `obserwacje.jsonl` | S1, S7: próbki co 5 s — wolumen WAL (`df`), pamięć cgroup `db-primary`, stan bazy (LSN, rozmiar WAL, slot, replikacja, archiwizacja), stan repliki |
| `db-primary.log` | S1: log bazy głównej od startu przebiegu (`docker logs -t`) |
| `S6-zmiany.jsonl` | S6: dokładny zapis zmienionych rekordów (przed i po) |

Pola zdarzenia (zawsze wszystkie, w tej kolejności):

| Pole | Typ | Znaczenie |
|---|---|---|
| `schemat` | napis | `feniks-chaos/1` |
| `czas` | napis | UTC ISO 8601 z milisekundami, np. `2026-12-08T21:30:00.123Z` — chwila **opisywanego zdarzenia**: wstrzyknięcia (tuż przed wywołaniem), awarii (z linii PANIC w logu bazy lub FinishedAt z Dockera), celu PITR (zegar serwera bazy); milisekundy obcinane |
| `t_s` | liczba | sekundy od pierwszego zdarzenia przebiegu |
| `przebieg` | napis | `<RRRR-MM-DDTgg-mm-ssZ>-<scenariusz>[-n]`, np. `2026-12-08T21-30-00Z-S1` |
| `scenariusz` | napis | `S1`, `S5`, `S6`, `S7` |
| `nr` | liczba | numer zdarzenia w przebiegu: 1, 2, 3… bez luk |
| `zdarzenie` | napis | typ: `start`, `wstrzykniecie`, `wycofanie`, `znacznik`, `awaria`, `pominiete`, `blad`, `koniec` |
| `krok` | napis | identyfikator kroku `[a-z0-9_]`, np. `odciecie_lacza_wan`, `s7_2_drgania_lacza`, `t_target` |
| `ziarno` | liczba | ziarno planu (to samo w każdym zdarzeniu przebiegu) |
| `cele` | lista napisów | czego dotyczy krok: kontenery (`feniks-db-primary-1`), proxy (`vpn-link/edge-pg`), baza (`feniks-db-primary-1/orders`) |
| `parametry` | obiekt | parametry i wyniki kroku (w `start`: cały plan, opcje, operator, wersja) |
| `wynik` | napis | `ok`, `pominiete`, `blad`, `awaria`, `brak_awarii`, `uszkodzenie`, `przerwane`, `odmowa` |
| `opis` | napis | opis dla człowieka |

Zasady: pierwsze zdarzenie to `start`, ostatnie — `koniec` (z wynikiem przebiegu, stanem końcowym, błędami sprzątania i poleceniami przywracania w `parametry.przywracanie`). Pary `wstrzykniecie`/`wycofanie` z tym samym `krok` wyznaczają okna zdarzeń S7. **Determinizm:** plan (czasy, rodzaje i parametry zdarzeń, czas degradacji, harmonogram ruchu, odsetki S6) zależy wyłącznie od ziarna i opcji — `--tylko-plan` odtwarza go bez środowiska; losowanie używa wyłącznie `random.Random.random()`, którego sekwencja jest stała między wersjami Pythona. Czasy i zmierzone wartości w logu pochodzą z rzeczywistego przebiegu. Liczby NaN i ±∞ zapisywane są jako `null`.

Przykład (S1, skrócone parametry):

```json
{"schemat":"feniks-chaos/1","czas":"2026-12-08T21:31:00.412Z","t_s":60.112,"przebieg":"2026-12-08T21-30-00Z-S1","scenariusz":"S1","nr":4,"zdarzenie":"wstrzykniecie","krok":"odciecie_lacza_wan","ziarno":7,"cele":["vpn-link/dr-s3","vpn-link/edge-pg"],"parametry":{"proxy_wylaczone":["dr-s3","edge-pg"],"wolne_bajty":125829120},"wynik":"ok","opis":"przerwa tunelu WAN: proxy dr-s3 i edge-pg wyłączone (API Toxiproxy)"}
```

Sprawdzenie zgodności logu ze schematem (kod 0 — poprawny, kompletny):

```bash
python3 chaos/chaos.py waliduj chaos/runs/*/wstrzykniecia.jsonl
```

### Najważniejsze zdarzenia dla testów i etykiet

| Odbiorca | Zdarzenie | Pole |
|---|---|---|
| US-39 — etykiety AI | `start` (plan, ziarno), `wstrzykniecie odciecie_lacza_wan` (start S1), `awaria panic_wal_pelny` (fizyczna awaria), pary `wstrzykniecie`/`wycofanie` S7 (okna negatywne) | `czas`; *T_fail* do etykiet wyznaczają sondy (dokument 08, rozdział 4), log służy do kontroli i maskowania |
| DR-01 | S5 `wstrzykniecie docker_kill` | `czas` = T_fail |
| DR-02 | S6 `znacznik t_target` | `parametry.t_target`, `lsn_przed`, `xid` |
| DR-04 | S1 z `--przerwa-s`: `wstrzykniecie odciecie_lacza_wan`, `wycofanie przywrocenie_lacza_wan`, `znacznik replika_polaczona`, `znacznik replika_nadrobila` | `parametry.po_przywroceniu_s`, `zatrzymany_wal_bajty` |

## 4. Kody wyjścia

| Kod | Znaczenie |
|---|---|
| 0 | przebieg zgodny z planem: S1 i S5 — awaria osiągnięta; S6 — dane uszkodzone; S7 i DR-04 — bez awarii, stan normalny |
| 1 | błąd albo wynik inny niż oczekiwany (np. S1 bez PANIC w limicie czasu, OOM zamiast ENOSPC, nieudane sprzątanie) |
| 2 | odmowa — środowisko nie spełnia warunków, nic nie zmieniono — albo błędne opcje |
| 130 | przerwane (Ctrl+C, SIGTERM) — wstrzyknięcia wycofane |

## 5. Sprzątanie i przywracanie

Polecenia przywracania dla danego przebiegu wypisuje skrypt na końcu i zapisuje w zdarzeniu `koniec` (`parametry.przywracanie`).

| Sytuacja | Polecenie |
|---|---|
| łącze po przerwanym przebiegu (proxy wyłączone, toksyny `chaos-*`) | `python3 chaos/chaos.py przywroc-lacze` (z `--wszystkie-toksyny` usuwa także toksyny spoza scenariuszy) |
| S1 po awarii (laboratorium) | `docker compose -f docker-compose.yml -f chaos/compose.s1.yml --profile '*' down -v` — usuwa kontenery i wolumeny, także tmpfs z WAL; samo przywrócenie łącza nie naprawi bazy, bo wolumen WAL jest pełny |
| S1 po awarii (DR, docelowo) | `make failover REASON="S1"` — RB-01 |
| S5 w laboratorium, bez przełączenia | `docker compose up -d app-primary db-primary` (z nakładką S1: z tymi samymi `-f`) — PostgreSQL odtworzy się po awarii, replika połączy się ponownie |
| S5 — DR-01 (docelowo) | `make failover REASON="S5"` — RB-01; po przełączeniu stary `db-primary` wraca wyłącznie jako replika (RB-04) |
| S6 — DR-02 (docelowo) | `make restore TARGET="<t_target>"` — RB-02; dokładniej `--type=xid --target=<xid> --target-exclusive` albo `--type=lsn --target=<lsn_przed>` |
| S6 bez kopii (laboratorium) | `docker compose --profile '*' down -v`, potem `make up` i `make seed` — sam `make seed` na zmienionych danych tylko wykryje niezgodność złotej sumy (kod 1) |
| całe laboratorium | `docker compose --profile '*' down -v` (z nakładką S1 — z jej `-f` albo `COMPOSE_FILE`, inaczej zostaje wolumen `feniks_edge-wal`) |

## 6. Integracja z zadaniami zespołu

- **US-19 (Makefile)** — cel `chaos` jest w [`Makefile`](../Makefile); parametry scenariusza przekazuje `ARGS`, np. `make chaos S=S1 ARGS="--seed 7 --degradacja-s 300 600"`.

- **US-22 (archiwizacja WAL i pgBackRest)** — skrypty wykrywają je w czasie działania (`archive_mode`, `pg_stat_archiver`, `pgbackrest --stanza=feniks info`): S7 wykonuje wtedy kopię pełną, S6 nie wymaga `--bez-pitr`, S1 zapisuje błędy archiwizacji w obserwacjach i uwagę o `archive_timeout`. Nie trzeba nic zmieniać w skryptach.
- **US-10, US-11 (usługa zamówień), loadgen** — S5 zabije `app-primary`, gdy kontener powstanie. Generator zapisu S1/S7 (`feniks_chaos.walgen`) zastępuje ruch biznesowy do czasu `loadgen`; w przebiegach AI ruch normalny powinien pochodzić z `loadgen` (profil PERF-01), a generator — tylko dla tempa narastania WAL.
- **US-34, US-35 (metryki)** — z nakładką S1 node-exporter-edge widzi wolumen WAL (`node_filesystem_avail_bytes{mountpoint="/wal"}`). Do tego czasu te same wielkości są w `obserwacje.jsonl`.
- **US-39 (zbiór danych AI)** — protokół z dokumentu 08, rozdział 3.3 składa się z wywołań: `S7 --czas-s 600` (10 min ruchu normalnego ze zdarzeniami niegroźnymi), potem `S1 --przed-s X`, gdzie X = wylosowana chwila startu scenariusza (10.–25. minuta) minus 10 min, z domyślną degradacją 5–20 min i obserwacją 3 min po awarii; przebieg normalny: `S7 --czas-s 2400`. Ziarna i chwilę startu losuje sterownik przebiegów (`make ai-collect`, US-39) i zapisuje je razem z identyfikatorami przebiegów.

## 7. Ograniczenia

- Wolumen tmpfs nakładki S1 istnieje, dopóki używa go choć jeden kontener (`db-primary`, `node-exporter-edge` albo `backup-scheduler`); bez nich (także po restarcie Dockera) Docker odmontowuje tmpfs i WAL przepada. Dlatego nakładka uruchamia `db-primary` przez [`wal-tmpfs-entrypoint.sh`](../db/scripts/wal-tmpfs-entrypoint.sh): przy zatrzymaniu, gdy tylko pg_control pokaże „shut down” (nie czeka na archiwizator, który przy zamykaniu Dockera potrafi wisieć na tunelu), kopiuje pg_wal na zwykły wolumen `edge-wal-kopia`, a przy starcie z pustym tmpfs przywraca go z tej kopii (kopię usuwa przy każdym starcie, więc nigdy nie użyje starszej). Po twardym zabiciu (`docker kill`, awaria hosta) kopii nie ma i baza nie wystartuje (laboratorium: `down -v`).
- Czas do awarii zależy od oszacowania pojemności na nowy WAL (wolne miejsce + segmenty przygotowane zawczasu + segmenty sprzed slotu i punktu kontrolnego − jeden segment); WAL z innych źródeł (punkty kontrolne, pełne obrazy stron, autovacuum) koryguje sprzężenie zwrotne co 5 s, więc rzeczywisty czas jest bliski planowi, ale nie równy. Rzeczywisty czas jest w zdarzeniu `awaria` (`czas_do_awarii_s`) — wzorcowy *T_fail* dla etykiet i tak pochodzi z sond. Z archiwizacją WAL (US-22) segmenty niezarchiwizowane też blokują odzysk, ale po odcięciu łącza slot zatrzymuje WAL od tego samego miejsca, więc nie zmienia to wyniku: na świeżym środowisku awaria 308,9 s po odcięciu przy planie 315,5 s. Na bazie po wcześniejszych scenariuszach (awaria S5, większe tabele generatora) WAL spoza generatora po punkcie kontrolnym skrócił ten czas do 235,2 s — dlatego S1 do awarii uruchamiaj na świeżym środowisku ([dowody](../evidence/US-38/2026-12-08T21-54-38Z/podsumowanie.md)).
- Czas PANIC pochodzi z zegara serwera bazy (maszyna wirtualna Dockera), a czas wstrzyknięcia — z zegara hosta; Docker Desktop synchronizuje je, różnica jest pomijalna wobec rozdzielczości cech AI (15 s).
- S6 z `--bez-pitr` niszczy dane bezpowrotnie — tylko w laboratorium z danymi syntetycznymi.

## 8. Testy

Testy jednostkowe (bez Dockera): log i schemat, plany z ziarna, parsowanie wyjścia narzędzi, zasady bezpieczeństwa dostępu do laboratorium, sprzątanie przy przerwaniu i kody wyjścia:

```bash
python -m pytest tests/chaos -v
```

Przebiegi na żywym laboratorium i ich dowody: [`evidence/US-38/`](../evidence/US-38/).
