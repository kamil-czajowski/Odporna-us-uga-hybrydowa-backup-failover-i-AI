# US-38 — scenariusze S1, S5, S6, S7 na stosie z US-20 i US-22

> **Projekt:** FENIKS — temat 07 · **Zadanie:** US-38 (#38) · **Przebiegi:** 08.12.2026, 21:54–22:19 UTC · **Wykonawca:** Cloud/DevOps (Claude Code) · **Gałąź:** `feat/US-38-scenariusze-awarii` na `feat/US-20-22-replikacja-kopie` (#74) · **Kod:** [`chaos/`](../../../chaos/README.md)

## Cel

Przebiegi z katalogu [`2026-12-08T21-10-58Z`](../2026-12-08T21-10-58Z/podsumowanie.md) wykonano przed US-22: bez archiwizacji WAL i bez pgBackRest. Ten katalog sprawdza, jak scenariusze działają na stosie z archiwizacją WAL, kopiami i archive-get (US-20, US-22). Pytania były trzy:

- czy S7 wykonuje prawdziwą kopię pełną;
- czy S6 rozpoznaje, że PITR jest możliwy;
- czy S1 nadal kończy się awarią bazy.

## Wynik w skrócie

- **6 przebiegów, wszystkie z wynikiem zgodnym z planem** (kod 0). 6 logów jest zgodnych ze schematem `feniks-chaos/1` ([`walidacja.txt`](walidacja.txt)).
- **Integracja wymagała jednej poprawki.**
  - W nakładce S1 pg_wal w wolumenie danych jest dowiązaniem do `/pgwal/pg_wal`, a `backup-scheduler` nie miał tego wolumenu. Każda kopia kończyła się więc błędem `ERROR [041] unable to get info for missing path/file '…/pg_wal'` ([`dodatkowe/S1-nakladka-bez-poprawki-kopia.txt`](dodatkowe/S1-nakladka-bez-poprawki-kopia.txt)).
  - Poprawka: wolumen `edge-wal` tylko do odczytu także w `backup-scheduler` ([`chaos/compose.s1.yml`](../../../chaos/compose.s1.yml)).
  - Po poprawce pierwsza kopia pełna przy starcie usługi przechodzi ([`dodatkowe/pgbackrest-info-na-starcie.txt`](dodatkowe/pgbackrest-info-na-starcie.txt)).
- **S7:** kopia pełna pgBackRest w `backup-scheduler` trwała 1,5 s, kod 0, liczba kopii wzrosła z 1 do 2. Wcześniej to zdarzenie było `pominiete`.
- **S6:** PITR jest możliwy: archiwizacja włączona, 16 zarchiwizowanych segmentów, 2 kopie. Przebieg nie wymagał więc `--bez-pitr`. Cel odtworzenia: `t_target` = 2026-12-08T22:01:43.426456Z, xid 47779, LSN 0/ED36350.
- **S1 do awarii, świeże środowisko:** PANIC `No space left on device` po **308,9 s** od odcięcia łącza, przy planie 315,5 s (−2,1%).
- **S1 do awarii po S5:** baza po zabiciu i ponownym starcie, z danymi wcześniejszych scenariuszy. PANIC po 235,2 s (−25,4%) — wyjaśnienie w rozdziale 3.

## 1. Środowisko

| Element | Wartość |
|---|---|
| Host | Docker Desktop 29.7.2, Compose 5.3.1, arm64, 7,75 GiB pamięci dla Dockera; Python 3.13.12 |
| Usługi | 13 z dokumentu 12 (rozdział 5) i `backup-scheduler`. We wszystkich przebiegach nakładka `chaos/compose.s1.yml` (`COMPOSE_FILE`); potem `tests/infra/lab/bootstrap.sh` |
| Kopie | pgBackRest 2.60.1, stanza `feniks`, `archive_mode=on`, `archive_timeout=60s`. Pierwsza kopia pełna powstaje przy starcie `backup-scheduler` |
| Dane S6 | schemat `db/init/20-schema.sql` z #59 wczytany ręcznie do bazy `orders` (poza tą gałęzią), dane syntetyczne z [`../2026-12-08T21-10-58Z/dodatkowe/S6-dane-testowe.sql`](../2026-12-08T21-10-58Z/dodatkowe/S6-dane-testowe.sql) |
| Sekrety | testowe, poza repozytorium. Pliki tego katalogu sprawdzono pod kątem wszystkich wartości sekretów — 0 trafień |

## 2. Przebiegi

| Nr | Katalog | Scenariusz i opcje | Ziarno | Wynik | Rezultat |
|---|---|---|---|---|---|
| 1 | [`2026-12-08T21-54-38Z-S7`](2026-12-08T21-54-38Z-S7/) | S7 `--czas-s 240 --liczba 3` | 27 | `ok` | drgania łącza 110 ± 14 ms przez 13,9 s; pik zapisu 75 s (23,1 MiB WAL); kopia pełna w `backup-scheduler` w 1,5 s |
| 2 | [`2026-12-08T21-58-38Z-S1`](2026-12-08T21-58-38Z-S1/) | S1, wariant DR-04: `--przerwa-s 60 --przed-s 30 --po-awarii-s 90` | 4 | `ok` | przerwa 60,1 s; slot zatrzymał 19,2 MiB WAL; replika połączyła się i nadrobiła zaległość 5,7 s po przywróceniu łącza |
| 3 | [`2026-12-08T22-01-43Z-S6`](2026-12-08T22-01-43Z-S6/) | S6, bez `--bez-pitr` | 11 | `uszkodzenie` | 337 zamówień nadpisanych, 80 usuniętych razem z 240 pozycjami; `pitr_mozliwy: true` |
| 4 | [`2026-12-08T22-01-43Z-S5`](2026-12-08T22-01-43Z-S5/) | S5 `--po-awarii-s 20` | 5 | `awaria` | `db-primary` zabity sygnałem KILL o 22:01:43.770Z (kod 137, `OOMKilled=false`); `app-primary` pominięty, bo kontener nie istnieje |
| 5 | [`2026-12-08T22-02-11Z-S1`](2026-12-08T22-02-11Z-S1/) | S1 `--degradacja-s 300 360` po S5 i ponownym starcie bazy | 3 | `awaria` | PANIC po 235,2 s (plan 315,5 s) |
| 6 | [`2026-12-08T22-12-44Z-S1`](2026-12-08T22-12-44Z-S1/) | S1 `--degradacja-s 300 360` na świeżym środowisku | 3 | `awaria` | PANIC po 308,9 s (plan 315,5 s) |

Przebiegi 1–5 działały na jednym środowisku (21:54–22:10 UTC). Po S5 bazę uruchomiono ponownie poleceniem z `koniec.parametry.przywracanie`, czyli `docker compose up -d db-primary` z nakładką. Replika wróciła do streamingu, zanim ruszył S1. Przebieg 6 to procedura z README: `down -v`, `up --build`, `bootstrap.sh` i S1.

**S5:** przed zabiciem bazy LSN wynosił 0/ED64000, a replika miała 20 s później odebrany i odtworzony WAL do 0/ED651B8. Nie zgubiła żadnego WAL — w chwili awarii nie było ruchu zapisu.

## 3. S1 — porównanie przebiegów do awarii

| Pomiar | Przebieg 5 (po S5) | Przebieg 6 (świeże środowisko) | Przed US-22 ([przebieg 6 z 21:27Z](../2026-12-08T21-10-58Z/podsumowanie.md)) |
|---|---|---|---|
| Wolne miejsce na WAL przy odcięciu łącza | 112 MiB z 192 MiB | 112 MiB z 192 MiB | 128 MiB z 192 MiB |
| Czas do awarii (odcięcie → PANIC) | 235,2 s | **308,9 s** | 300,7 s |
| Odchylenie od planu (315,5 s) | −25,4% | **−2,1%** | −4,7% |
| Ostrzeżenia `checkpoints are occurring too frequently` | 3 | 0 | — |
| Kontener po awarii | `exited`, kod 1, `OOMKilled=false`, `oom_kill` = 0 | `exited`, kod 1, `OOMKilled=false`, `oom_kill` = 0 | jak obok |
| Archiwizacja po odcięciu | `archive-push` zawodzi (kod 103), segmenty czekają w pg_wal | jak obok | wyłączona |

**Archiwizacja nie zmienia przebiegu S1.** Po odcięciu łącza slot `dr_slot` i nieudana archiwizacja zatrzymują WAL praktycznie od tego samego miejsca. W obu przebiegach przez pierwsze ok. 45 s po odcięciu `wal_do_odzysku_bajty` wynosi 16 MiB. To jeden segment sprzed odcięcia, zarchiwizowany jeszcze przed przerwą — liczba zarchiwizowanych segmentów się nie zmienia. Po najbliższym punkcie kontrolnym wartość spada do 0. Oszacowanie pojemności nie liczy więc segmentów, które czekają na archiwizację. Na świeżym środowisku awaria nastąpiła 2,1% przed planem.

**Przebieg 5 odbiegł od planu przez WAL spoza generatora.** Ostatnia próbka przed awarią (22:07:01.929Z) pokazała 48 MiB wolnego miejsca. PANIC nastąpił 4,6 s później, więc w tym czasie ubyło co najmniej 32 MiB — przy tempie generatora ok. 0,5 MiB/s. Ostatni punkt kontrolny ruszył 0,65 s przed PANIC, a w całym przebiegu baza trzy razy zgłosiła zbyt częste punkty kontrolne. Pasuje to do pełnych obrazów stron (wpisy WAL po pierwszej zmianie strony po punkcie kontrolnym). Baza miała za sobą awarię S5 i większe tabele generatora po wcześniejszych scenariuszach. Regulator tempa próbkuje co 5 s, więc takiego skoku nie wyrówna.

**Wniosek dla AI (US-39):** przed S1 do awarii trzeba stawiać świeże środowisko, tak jak opisują README i dokument 12. Czas awarii w zdarzeniu `awaria` (`czas_do_awarii_s`) jest zmierzony. Wzorcowy T_fail dla etykiet pochodzi z sond, nie z planu.

## 4. Testy statyczne

[`testy.txt`](testy.txt):

- `ruff check .` — bez uwag;
- walidacja Compose z nakładką S1 i bez niej — OK;
- `pytest tests` — 223 passed (Python 3.13);
- `pytest tests/chaos` — 196 passed na Pythonie 3.12.16, w kontenerze z UID bez wpisu w `/etc/passwd`. To ten przypadek ujawnił, że `getpass.getuser()` zgłasza wyjątek; poprawka jest w `cli.py`.

## 5. Powtórzenie

Z katalogu głównego repozytorium, z sekretami testowymi (`tests/infra/make-test-secrets.sh`):

```bash
export COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml FENIKS_OPERATOR="Cloud/DevOps"
```

```bash
docker compose --profile '*' down -v && docker compose up -d --build db-primary db-replica vpn-link object-storage backup-scheduler prometheus grafana alloy pg-exporter-edge pg-exporter-dr node-exporter-edge node-exporter-dr blackbox && tests/infra/lab/bootstrap.sh
```

```bash
python3 chaos/chaos.py S7 --seed 27 --czas-s 240 --liczba 3 && python3 chaos/chaos.py S1 --seed 4 --przerwa-s 60 --przed-s 30 --po-awarii-s 90
```

Schemat z #59 (do czasu scalenia: `git fetch origin feat/us-10-11-api-zamowien`) i dane testowe dla S6:

```bash
git show origin/feat/us-10-11-api-zamowien:db/init/20-schema.sql | docker exec -i -u postgres feniks-db-primary-1 psql -X -q -v ON_ERROR_STOP=1 -d orders
```

```bash
docker exec -i -u postgres feniks-db-primary-1 psql -X -q -v ON_ERROR_STOP=1 -d orders < evidence/US-38/2026-12-08T21-10-58Z/dodatkowe/S6-dane-testowe.sql
```

```bash
python3 chaos/chaos.py S6 --seed 11 && python3 chaos/chaos.py S5 --seed 5 --po-awarii-s 20
```

S1 do awarii — na świeżym środowisku (polecenia `down -v`, `up` i `bootstrap.sh` jak wyżej):

```bash
python3 chaos/chaos.py S1 --seed 3 --degradacja-s 300 360
```

```bash
docker compose --profile '*' down -v
```

## 6. Pliki

| Plik | Zawartość |
|---|---|
| `<przebieg>/wstrzykniecia.jsonl` | log wstrzyknięć `feniks-chaos/1` |
| `<przebieg>/obserwacje.jsonl` | próbki co 5 s (S1, S7): wolumen WAL, slot, archiwizacja, pamięć kontenera, generator |
| `<przebieg>/db-primary.log` | log bazy głównej w czasie S1 |
| `2026-12-08T22-01-43Z-S6/S6-zmiany.jsonl` | każda zmiana S6: wiersz przed i po (dane syntetyczne) |
| `dodatkowe/S1-nakladka-bez-poprawki-kopia.txt` | błąd 041 kopii w nakładce bez wolumenu WAL w `backup-scheduler` |
| `dodatkowe/pgbackrest-info-*.txt` | stan repozytorium na starcie, przed S1 i na starcie przebiegu 6 |
| `dodatkowe/backup-scheduler.log` | log `backup-scheduler` z przebiegów 1–5 (opcje z sekretami jako `<redacted>`) |
| `walidacja.txt`, `testy.txt` | walidacja logów i testy statyczne |

Sumy kontrolne: [`SHA256SUMS`](SHA256SUMS), sprawdzenie: `shasum -a 256 -c SHA256SUMS`.
