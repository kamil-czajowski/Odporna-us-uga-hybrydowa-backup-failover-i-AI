# M3 + M4 — jedno środowisko do pokazu na żywo

> Pokaz M3 (środowisko i przepływ end-to-end) i M4 (analityka, alerty, AI) na **jednym** stosie, postawionym
> jednym poleceniem `make demo`. Szczegóły M4 (oś czasu S1, liczby B0/M1, ograniczenia, pytania):
> [M4-prezentacja.md](M4-prezentacja.md). **Pokaz M3 + M4 + M5 na tym samym stosie:** [M3-M4-M5-demo.md](M3-M4-M5-demo.md);
> sam M5: [M5-demo.md](M5-demo.md). Pełne wyniki M3 od zera: [`evidence/M3/`](../evidence/M3/2026-12-09T22-18-42Z/podsumowanie.md).

## 1. Dlaczego jeden stos i czym różni się od przebiegu M3 z 09.12

Dwóch stosów nie da się uruchomić obok siebie: sieci mają stałe podsieci `10.207.x.0/24`, które są też w `pg_hba`,
w bramie i w łączu `vpn-link`. Demo S1 wymaga świeżej bazy z nakładką `chaos/compose.s1.yml` (WAL na wolumenie
192 MiB). Pełny `make seed` (200 000 zamówień, ok. 139 MB WAL) prawie zapełniłby ten wolumen. Dlatego `make demo`:

| | przebieg M3 (09.12, `evidence/M3/`) | `make demo` |
|---|---|---|
| pliki Compose | `docker-compose.yml` | `docker-compose.yml` + `chaos/compose.s1.yml` |
| profile | `core,monitoring` | `core,monitoring,ai,test` (z `ai-predictor` i sondą `rpo-probe` do M5) |
| dane startowe | 200 000 zamówień | **5000 zamówień** (`DEMO_ORDERS`), ziarno 42, złota suma zgodna |
| kontrole | check-env 75, INT-01 9, check-backup 37 | check-env 75/75 i INT-01 9/9 na żywo; check-backup tylko z dowodów |

Kolejność na spotkaniu: **najpierw M3, potem M4**. S1 kończy się awarią bazy Edge, a po niej M3 już nie da się pokazać.

## 2. Co gdzie stoi

Po `make demo` działa 18 kontenerów projektu `feniks` (`docker compose ps`). Z hosta są dostępne tylko trzy porty, wszystkie na 127.0.0.1:

| Adres | Co | Dostęp |
|---|---|---|
| <https://localhost:8443> | brama HAProxy → usługa zamówień (Edge, zapas DR) | TLS z lokalnego CA `secrets/pki/ca.crt`; API wymaga nagłówka `X-API-Key` (`secrets/api_key_loadgen`) |
| <http://127.0.0.1:3000> | Grafana, dashboard **FENIKS → D1 — Ciągłość działania** | `admin` / `cat secrets/grafana_admin_password` |
| `http://127.0.0.1:8475` | API Toxiproxy (łącze WAN `vpn-link`) — używa go `make chaos` | tylko z hosta |

Prometheus, bazy i magazyn S3 nie mają portów na hoście (segmentacja według dokumentu 03). Do nich zaglądamy przez
`make status` i `docker compose exec`.

| Strefa | Kontenery |
|---|---|
| Edge | `app-primary`, `db-primary` (WAL na tmpfs 192 MiB), `backup-scheduler`, `pg-exporter-edge`, `node-exporter-edge` |
| Cloud/DR | `app-standby`, `db-replica` (hot standby), `object-storage` (SeaweedFS, bucket z Object Lock), `pg-exporter-dr`, `node-exporter-dr` |
| Globalne | `gateway` (HAProxy), `vpn-link` (Toxiproxy — jedyna ścieżka Edge ↔ DR) |
| Monitoring i AI | `prometheus`, `grafana`, `alloy`, `blackbox`, `ai-predictor` |
| Klient testowy (M5) | `rpo-probe` — zapis kontrolny przez bramę co 1 s (RTO/RPO) |

## 3. Przygotowanie (zacząć co najmniej 25 min przed S1)

Jednorazowo, jeśli nie ma katalogu `secrets/` albo obrazów:

```bash
make init
```

Świeże środowisko. **Usuwa wolumeny laboratorium**, potem stawia stos i ładuje 5000 zamówień. Trwa ok. 70 s:

```bash
make demo
```

W **każdym** terminalu, z którego pokazujesz, ustaw pliki Compose i profile. Bez tego `docker compose` i skrypty
nie widzą nakładki ani predyktora:

```bash
export COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml COMPOSE_PROFILES=core,monitoring,ai,test
```

Predyktor potrzebuje 15 min historii metryk. Przez pierwsze minuty po starcie ryzyko AI bywa przypadkowe i może
krótko zapalić AL-11. Przed S1 sprawdź na D1: ośrodek **EDGE**, sondy **TAK**, ryzyko AI poniżej θ = 0,61, tabela
alertów pusta. W stanie normalnym model daje wartości schodkowe, zwykle 0–31 % (tak samo w próbie z 11.12). To nie
jest alarm. Alarm to przekroczenie czerwonej linii θ przez co najmniej 1 min.

Kontrola monitoringu (promtool, reguły, dashboard — 6 PASS):

```bash
tests/monitoring/check-monitoring.sh
```

## 4. Demo M3 — środowisko i przepływ end-to-end (ok. 5–7 min)

Stan usług, bramy, replikacji, kopii i danych startowych:

```bash
make status
```

Kontrola środowiska: sieci, segmentacja, TLS, role, sekrety. 75 kontroli, ok. 13 s:

```bash
tests/infra/check-env.sh
```

**INT-01 na żywo**: zamówienie przez bramę z kluczem API → replika w DR → segment WAL w S3 → kopia. 9 kontroli,
ok. 45 s (czeka na archiwizację WAL):

```bash
tests/infra/check-e2e.sh
```

Ręcznie, dla publiczności. TLS weryfikowany lokalnym CA; bez klucza → 401, z kluczem → 201:

```bash
curl -s -o /dev/null -w '%{http_code}\n' --cacert secrets/pki/ca.crt https://localhost:8443/api/v1/orders
```

```bash
curl -s --cacert secrets/pki/ca.crt -H "X-API-Key: $(cat secrets/api_key_loadgen)" -H 'Content-Type: application/json' -d '{"customer_id": 1, "items": [{"sku": "BHP-0001", "quantity": 2}]}' https://localhost:8443/api/v1/orders
```

To samo zamówienie w replice DR (wstaw numer z odpowiedzi):

```bash
docker compose exec -T -u postgres db-replica psql -XAt -d orders -c "select id, status, created_at from orders order by id desc limit 3"
```

Odgrodzenie Edge w bramie (ADR-006). `maint` → klienci dostają 503, `ready` → wracają:

```bash
scripts/gateway.sh maint edge && scripts/gateway.sh state
```

```bash
scripts/gateway.sh ready edge && scripts/gateway.sh state
```

Kopie w S3 (pgBackRest, szyfrowane, bucket z Object Lock):

```bash
docker compose exec -T -u postgres backup-scheduler pgbackrest --stanza=feniks info
```

Nie uruchamiaj na żywo `tests/infra/check-backup.sh`. Robi kilka kopii pełnych i na minutę odcina `edge-pg`, czyli
wywołuje to samo, co S1, i zaburzyłby predyktor przed demo M4. Jego wynik (37/37) i pełne liczby M3 pokazujemy z
[`evidence/M3/`](../evidence/M3/2026-12-09T22-18-42Z/podsumowanie.md).

## 5. Demo M4 — D1, alerty i AI w scenariuszu S1 (ok. 10 min)

Według [M4-prezentacja.md](M4-prezentacja.md), rozdziały 1, 3 i 4. W Grafanie otwórz D1, a w terminalu (z ustawionym `export`):

```bash
make chaos S=S1 ARGS="--seed 2000 --przed-s 60 --degradacja-s 300 420"
```

Oczekiwany przebieg: odcięcie łącza po 60 s → rośnie zaległość slotu → ryzyko AI > θ = 0,61 → **AL-11** (predykcyjny)
→ AL-04 → wolne WAL < 10 % (sygnał B0) → AL-07 → **PANIC bazy Edge** po 5–7 min → AL-01, AL-02.

**Próba na wspólnym stosie, 12.12.2026** (`make demo` o 08:09, kroki M3 z rozdziału 4 o 08:20, S1 o 08:25 z
parametrami jak wyżej): check-env 75/75, INT-01 9/9, curl 401/201, brama 503 w `maint` i 200 po `ready`. Ryzyko AI
0,31 aż do odcięcia łącza, bez fałszywego alarmu po krokach M3.

| Czas | Zdarzenie |
|---|---|
| 08:26:05 | odcięcie łącza WAN |
| 08:26:21 | ryzyko 0,92 (> θ) |
| 08:27:20 | **AL-11 PredictedFailureRisk firing** |
| 08:28:20 | AL-04 ReplicationLagHigh firing |
| 08:30:50 | AL-07 WalArchiveStale pending (awaria przyszła przed `for`) |
| 08:31:34 | **PANIC bazy Edge** (329 s od odcięcia) |
| 08:32:00 / 08:32:15 | AL-01 ServiceDownViaGateway, AL-02 EdgeSiteDown firing |

AL-11 wyprzedził awarię o **4 min 14 s**. Degradacja była krótsza niż w próbie z 11.12 (329 s zamiast ok. 414 s),
bo długość degradacji losuje się z przedziału 300–420 s.

Gdyby demo zawiodło, zrzuty D1 są w [`evidence/M4/2026-12-11-proba-demo-S1/`](../evidence/M4/2026-12-11-proba-demo-S1/).

## 6. Po pokazie

Środowisko zostaje w stanie awarii (failover to M5). Sprzątanie, z nakładką, żeby usunąć też wolumen WAL:

```bash
docker compose --profile '*' down -v
```

Nowe podejście do pokazu: znów `make demo`, a S1 najwcześniej po 15 min.
