# M3 + M4 + M5 — cały projekt na jednym stosie

> Jeden stos (`make demo`) i jedna kolejność pokazu: M3 (środowisko, przepływ end-to-end) → M5 część 1 (uszkodzenie
> danych i PITR) → M4 (D1, alerty, AI w scenariuszu S1) → M5 część 2 (przełączenie na DR po awarii z S1).
> Na audyt i obronę są nowsze, krótsze scenariusze: [M6-audyt.md](M6-audyt.md) i [M7-obrona.md](M7-obrona.md).
> Osobne instrukcje: [M3-M4-demo.md](M3-M4-demo.md) (szczegóły M3 i M4), [M5-demo.md](M5-demo.md) (sam M5 na
> standardowym stosie, `make demo-m5`), [M4-prezentacja.md](M4-prezentacja.md) (liczby i pytania M4).

## 1. Dlaczego taka kolejność

- **S1 kończy się awarią bazy Edge** (WAL zapełnia mały wolumen, PANIC). Po S1 nie da się już pokazać M3 ani PITR,
  więc S1 idzie po nich.
- **Awaria z S1 to naturalny wstęp do failoveru:** AI ostrzega (AL-11), baza pada (AL-01, AL-02), operator decyduje
  i uruchamia `make failover` — to dokładnie półautomat z ADR-006.
- **PITR przed S1:** RB-02 podmienia bazę Edge i odbudowuje replikę. Na nakładce S1 skrypt sam przenosi WAL odtworzonej
  bazy na wolumen tmpfs (sprawdzone 12.12.2026). Predyktor nie traktuje PITR jako awarii (ryzyko zostaje na poziomie
  bazowym 0,31).
- **S1 najwcześniej 15 min po `make demo`** — predyktor potrzebuje 15 min historii metryk.

| Część | Czas | Co pokazuje |
|---|---|---|
| przygotowanie | ok. 1 min + 15 min czekania przed S1 | `make demo` |
| M3 | 5–7 min | `make status`, check-env, INT-01, API przez bramę, replika, odgrodzenie w bramie, kopie |
| M5 część 1 — PITR | 3 min | S6 → `make restore` → dane sprzed incydentu, złota suma |
| M4 — S1 | 7–9 min | odcięcie łącza → ryzyko AI → AL-11 → AL-04 → PANIC → AL-01, AL-02 |
| M5 część 2 — failover | 2 min | `make failover` → DR obsługuje ruch, SEC-09, raport |
| M5 — wyniki | 3 min | tabela RTO/RPO z `evidence/DR-01`, `DR-02`, testy SEC |

## 2. Przygotowanie (zacząć ≥ 20 min przed S1)

Jednorazowo (sekrety, CA, obrazy):

```bash
make init
```

Świeże środowisko — **usuwa wolumeny laboratorium**, buduje obrazy, stawia 18 kontenerów (nakładka S1, profile
`core,monitoring,ai,test`) i ładuje 5000 zamówień. Ok. 40–70 s:

```bash
make demo
```

`make demo` zapisuje pliki i profile Compose (`docker-compose.yml:chaos/compose.s1.yml`, `core,monitoring,ai,test`)
w pliku `.env`, więc `make …` i `docker compose …` w katalogu repozytorium trafiają w ten stos w każdym terminalu,
także po restarcie Dockera — bez ręcznego `export`.

Otwórz:

- Grafana <http://127.0.0.1:3000>, login `admin`, hasło: `pbcopy < secrets/grafana_admin_password`;
  dashboard **FENIKS → D1 — Ciągłość działania**, zakres „Last 30 minutes”, odświeżanie 5 s;
- dwa terminale w katalogu repozytorium (jeden na polecenia, drugi na `scripts/gateway.sh state` i logi).

Stan przed pokazem na D1: aktywny ośrodek **EDGE**, sondy zielone, ryzyko AI ok. 0,31 (poniżej θ = 0,61), w wierszu
„Przełączenie i zapisy kontrolne” pasek **EDGE**, tabela alertów pusta.

**Wyłączanie i włączanie po `make demo`.** Stos możesz zatrzymać i uruchomić ponownie bez utraty danych:

| Jak wyłączasz | Jak włączasz |
|---|---|
| `make stop` (albo Stop w Docker Desktop) | `make start` (albo Start w Docker Desktop) |
| zamknięcie Docker Desktop (Quit), restart Maca | otwórz Docker Desktop, potem `make start` |
| `make down` (usuwa kontenery, dane zostają) | `make up` |

WAL bazy Edge leży na tmpfs, który znika przy każdym z tych zatrzymań. Przy zatrzymaniu `db-primary` kopiuje pg_wal
na zwykły wolumen `edge-wal-kopia` — zaraz po punkcie kontrolnym zamknięcia, bez czekania na archiwizator — a przy
starcie z pustym tmpfs przywraca go ([db/scripts/wal-tmpfs-entrypoint.sh](../db/scripts/wal-tmpfs-entrypoint.sh),
usterka D-02). W logu: `docker compose logs db-primary | grep wal-tmpfs`. Po restarcie ryzyko AI potrzebuje ok. 15 min
historii metryk, więc przed S1 odczekaj. Kopii nie będzie tylko po twardym zabiciu (`docker kill`, awaria hosta,
wymuszone zamknięcie Dockera) — wtedy `make demo` od nowa.

## 3. M3 — środowisko i przepływ end-to-end (5–7 min)

Polecenia jak w [M3-M4-demo.md, rozdział 4](M3-M4-demo.md#4-demo-m3--środowisko-i-przepływ-end-to-end-ok-57-min):

```bash
make status
```

```bash
tests/infra/check-env.sh
```

(75 PASS, ok. 13 s)

```bash
tests/infra/check-e2e.sh
```

(9 PASS, ok. 45 s)

```bash
curl -s -o /dev/null -w '%{http_code}\n' --cacert secrets/pki/ca.crt https://localhost:8443/api/v1/orders
```

(401 — bez klucza)

```bash
curl -s --cacert secrets/pki/ca.crt -H "X-API-Key: $(cat secrets/api_key_loadgen)" -H 'Content-Type: application/json' -d '{"customer_id": 1, "items": [{"sku": "BHP-0001", "quantity": 2}]}' https://localhost:8443/api/v1/orders
```

(201 — zamówienie przez bramę do Edge)

```bash
docker compose exec -T -u postgres db-replica psql -XAt -d orders -c "select id, status, created_at from orders order by id desc limit 3"
```

(to samo zamówienie już w replice DR)

```bash
scripts/gateway.sh maint edge && scripts/gateway.sh state
```

```bash
scripts/gateway.sh ready edge && scripts/gateway.sh state
```

(odgrodzenie w bramie: 503 i z powrotem — tego samego mechanizmu używa failover)

```bash
docker compose exec -T -u postgres backup-scheduler pgbackrest --stanza=feniks info
```

Opcjonalnie testy bezpieczeństwa M3/M5 na żywo (40 PASS, ok. 15 s; tworzą jeden obiekt testowy w S3):

```bash
make test-sec
```

Nie uruchamiaj `tests/infra/check-backup.sh` (odcina łącze — zaburzyłby predyktor przed S1).

## 4. M5 część 1 — uszkodzenie danych i PITR (3 min)

„Błędny skrypt administratora” nadpisuje i usuwa część zamówień:

```bash
make chaos S=S6
```

Z ostatnich linii wyjścia przepisz **xid** (`--target=<xid>`) i **t_target** (albo odczytaj z
`chaos/runs/<czas>-S6/wstrzykniecia.jsonl`). Pokaż, że dane są uszkodzone — złota suma się nie zgadza:

```bash
python3 scripts/seed.py --verify
```

Odtworzenie tuż sprzed szkodliwej transakcji (ok. 10–15 s):

```bash
make restore XID=<xid> INCIDENT="<t_target>"
```

Na ekranie: MAINT obu stron bramy → archiwizacja WAL → odtworzenie z S3 w osobnej instancji (klucz tylko do odczytu)
→ walidacja (złota suma, `pg_amcheck`, brak zmian po incydencie) → podmiana bazy Edge (stary katalog zachowany)
→ zamówienie testowe 201 → odbudowa repliki → kopia pełna. Na D1 krótki czerwony odcinek na pasku zapisów.

```bash
python3 scripts/seed.py --verify
```

(złota suma znowu zgodna)

## 5. M4 — D1, alerty i AI w scenariuszu S1 (7–9 min)

**Najwcześniej 15 min po `make demo`.** Opowieść i liczby: [M4-prezentacja.md](M4-prezentacja.md).

```bash
make chaos S=S1 ARGS="--seed 2000 --przed-s 60 --degradacja-s 300 420"
```

Kolejno na D1: po 60 s odcięcie łącza WAN → rośnie zaległość slotu `dr_slot`, spada wolne miejsce na WAL → ryzyko AI
przekracza θ = 0,61 (ok. 15–30 s po odcięciu) → **AL-11** (predykcyjny) → AL-04 → **PANIC bazy Edge** po ok. 5–6 min
→ „Usługa przez bramę” czerwona, pasek zapisów **BRAK** → **AL-01** (15 s), **AL-02** (30 s).

Komentarz: AL-11 wyprzedził awarię o ok. 4 min — w tym czasie operator mógłby zareagować.

## 6. M5 część 2 — decyzja operatora i przełączenie na DR (2 min)

Gdy w tabeli alertów jest **AL-02 EdgeSiteDown** (firing), operator mówi „przełączamy”:

```bash
make failover REASON="AL-02 EdgeSiteDown po S1 — baza Edge PANIC"
```

Skrypt (ok. 5 s): decyzja → odgrodzenie (Edge w MAINT, kontenery Edge zatrzymane; bez tego nie promuje — blokada
split-brain) → stan repliki → `pg_promote()` jako `dr_operator` → `dr UP` w bramie → zamówienie testowe 201 → raport.
Na D1: aktywny ośrodek **DR**, pasek zapisów **DR**, alerty wygasają.

```bash
scripts/gateway.sh state
```

**Brak split-brain (SEC-09):** stary Edge wraca, ale nie dostaje ruchu:

```bash
docker compose start app-primary
```

```bash
scripts/gateway.sh state
```

(`edge MAINT` — utrwalone; brama nie wróci do Edge sama; zapisy kontrolne nadal z `site: dr`)

```bash
docker compose logs --no-log-prefix --tail 3 rpo-probe
```

**Uczciwie o RPO po S1:** S1 odciął łącze ok. 5 min przed awarią, więc replika nie ma zapisów z tego okresu — tu RPO
≈ czas odcięcia (ok. 5 min), powyżej celu 30 s. Dlatego jest AL-11: przy ostrzeżeniu AI operator przełączyłby się
planowo (switchover, RPO = 0) albo przywrócił łącze. Cel RPO ≤ 30 s dotyczy nagłej awarii ośrodka (DR-01, S5) — wyniki
w rozdziale 7.

Raport przełączenia:

```bash
cat evidence/RB-01/*/report.json
```

## 7. M5 — wyniki testów odbiorczych (3 min)

Pokazujemy z repozytorium (nie na żywo — każdy przebieg stawia świeże środowisko):

- DR-01 (S5 → AL-02 → `make failover`): `evidence/DR-01/<czas>/report.json` — RTO całkowite, techniczne, RPO, SEC-09;
- DR-02 (S6 → `make restore`): `evidence/DR-02/<czas>/report.json` — walidacja, RTO, RPO, zapisy odrzucone po incydencie;
- zestawienie: `make dr-report` → `evidence/DR-analiza/<czas>/podsumowanie.md` i `rto.svg`; tabela w
  [06 §10](06-backup-i-dr.md#10-wyniki-pomiarów);
- testy SEC: `evidence/SEC/<czas>/check-sec.txt`; usterki: [09 §9](09-plan-testow.md#9-lista-usterek-i-działań-korygujących).

## 8. Próba generalna 12.12.2026 (cały scenariusz na jednym stosie)

| Krok | Czas (UTC) | Wynik |
|---|---|---|
| `make demo` | 13:25:28–13:26:00 | 18 kontenerów, 5000 zamówień, złota suma zgodna |
| M3: check-env, check-e2e | 13:26 | 75/75 PASS, 9/9 PASS |
| S6 → `make restore XID=866` | 13:27:04 → 13:27:18 | walidacja ok, usługa po 7,2 s od decyzji, replika odbudowana, złota suma zgodna; ryzyko AI po PITR 0,31 (bez alarmu) |
| S1 — odcięcie łącza | 13:43:01 | ryzyko AI 0,30 → 0,91 |
| AL-11 firing | 13:44:48 | **3 min 50 s przed awarią** |
| PANIC bazy Edge | 13:48:38 | 338 s po odcięciu; AL-01 firing 13:48:56, AL-02 13:49:18 |
| `make failover` | 13:49:20 → 13:49:24 | 4,4 s, zamówienie testowe 201 w DR |
| klient bez obsługi | 13:48:38 → 13:49:23 | ok. 44 s (40 nieudanych zapisów kontrolnych) |
| RPO po S1 | — | 5 min 37 s, 340 utraconych zapisów kontrolnych (okres odcięcia łącza) |
| SEC-09 | 13:50 | po `docker compose start app-primary` brama: `edge MAINT`, zapisy w DR |

## 9. Po pokazie

Powrót do Edge (RB-04, DR-05) to zadanie Should (US-27) i nie ma go w skryptach. Stos do kolejnego pokazu: `make demo` (wszystko)
albo `make demo-m5` (sam M5, standardowy stos z pełnymi danymi).
