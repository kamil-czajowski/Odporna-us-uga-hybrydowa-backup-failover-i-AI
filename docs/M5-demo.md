# M5 — pokaz przełączenia awaryjnego i odtworzenia PITR

> Odbiór M5: testy DR-01 (awaria Edge, failover) i DR-02 (uszkodzenie logiczne, PITR) z pomiarem RTO/RPO,
> testy bezpieczeństwa Must i lista usterek. Wyniki i dowody: [06 §10](06-backup-i-dr.md#10-wyniki-pomiarów),
> [09 §9](09-plan-testow.md#9-lista-usterek-i-działań-korygujących), katalogi `evidence/DR-01`, `DR-02`, `SEC`,
> `DR-analiza`. Cały projekt (M3 + M4 + M5) na jednym stosie: [M3-M4-M5-demo.md](M3-M4-M5-demo.md).

## 1. Kto przełącza: operator czy automat

Przełączenie jest **półautomatyczne** (ADR-006, dokument 11): monitoring wykrywa awarię i alarmuje, **decyzję
podejmuje operator**, a całą procedurę RB-01 wykonuje jedno polecenie. Automatyczne przełączanie z alertu (US-28)
jest poza zakresem (Won't, ADR-012). Powód: przy dwóch ośrodkach i asynchronicznej replikacji automat nie odróżni
awarii Edge od przerwy łącza WAN, a pomyłka oznacza split-brain — dwie bazy przyjmujące zapisy.

| Kto | Co robi | Kiedy |
|---|---|---|
| monitoring | AL-11 (AI) ostrzega przed awarią; AL-01 ServiceDownViaGateway i AL-02 EdgeSiteDown — awaria trwa | 15–30 s po awarii |
| operator | patrzy na D1 i alerty, decyduje: przełączamy | po alercie |
| `make failover REASON="…"` | odgrodzenie Edge, promocja repliki DR, kontrola bramy, zamówienie testowe, raport | ok. 5 s (próba 12.12: 4,7 s) |
| brama HAProxy | sama kieruje ruch do `dr` (serwer zapasowy), gdy `edge` jest w MAINT, a `dr` zdrowy | automatycznie |

## 2. Przygotowanie (ok. 2 min)

```bash
make demo-m5
```

Polecenie **usuwa wolumeny** (świeże środowisko), stawia standardowy stos (WAL na dysku, bez nakładki S1) z profilami
`core,monitoring,ai,test` i ładuje pełne dane (200 000 zamówień). Pliki i profile Compose zapisuje w `.env`, więc
`make …` i `docker compose …` działają w każdym terminalu bez `export`. Stos można zatrzymać i uruchomić ponownie:
`make stop` / `make start` (albo zamknięcie i otwarcie Docker Desktop, potem `make start`).

Nowość względem M3/M4 — usługa **`rpo-probe`** (profil `test`): co 1 s zapisuje przez bramę
`POST /api/v1/heartbeat` i zapamiętuje, który ośrodek zatwierdził zapis. Z jej logu liczymy RTO i RPO.

Na D1 (<http://127.0.0.1:3000>, FENIKS → D1) doszedł wiersz **„Przełączenie i zapisy kontrolne”**:

- **Ośrodek, który potwierdza zapisy kontrolne** — pasek EDGE (zielony) → BRAK (czerwony) → DR (pomarańczowy);
  długość czerwonego odcinka to w przybliżeniu RTO;
- **Wiek ostatniego potwierdzonego zapisu** — rośnie w czasie przerwy, linia 30 s to cel RPO;
- **Nieudane zapisy kontrolne (15 min)** — przy próbie co 1 s to mniej więcej sekundy niedostępności.

Przed pokazem: `make status` (replikacja `streaming`, brama `edge UP`, `dr DOWN` — zapas nie przyjmuje zapisów, dopóki nie zostanie wypromowany) i na D1 pasek EDGE.

## 3. Pokaz 1 — awaria Edge i przełączenie (DR-01, ok. 3 min)

1. **Awaria ośrodka Edge** (zanik zasilania: `docker kill` aplikacji i bazy):

   ```bash
   make chaos S=S5 ARGS="--po-awarii-s 5"
   ```

2. **Wykrycie** — na D1: „Usługa przez bramę” i „Edge” czerwone, pasek zapisów BRAK. Po ok. 15 s AL-01, po ok. 30 s
   AL-02 (tabela alertów na D1, obok wykresu ryzyka). Klient dostaje 503 — pierwsze żądanie po awarii czeka na odpowiedź do ok. 4 s, kolejne ułamek sekundy.
3. **Decyzja i przełączenie** — operator mówi „przełączamy” i uruchamia:

   ```bash
   make failover REASON="AL-02 EdgeSiteDown — Edge nie odpowiada"
   ```

   Skrypt wypisuje kroki z czasem: decyzja → odgrodzenie (Edge w MAINT, kontenery Edge zatrzymane) → stan repliki
   (LSN) → `pg_promote()` jako `dr_operator` → `dr UP` w bramie → zamówienie testowe 201 → raport.
4. **Wynik** — na D1 pasek zapisów DR, „Aktywny ośrodek” = DR, kafelek „DR przyjmuje zapisy” = TAK, alerty wygasają. Raport:

   ```bash
   cat evidence/RB-01/*/report.json | tail -30
   ```

   `rto_techniczne_skrypt_s` to czas od decyzji do zamówienia testowego. W próbie 12.12.2026: awaria 13:20:26 UTC,
   AL-02 firing po 34 s, przełączenie 4,7 s, klient bez obsługi łącznie ok. 39 s, żaden potwierdzony zapis nie zginął.
5. **Brak split-brain (SEC-09)** — stary Edge wraca, ale nie dostaje ruchu:

   ```bash
   docker compose start db-primary app-primary
   scripts/gateway.sh state          # edge: MAINT — utrwalone, brama nie wraca do Edge sama
   ```

   Zapisy kontrolne nadal potwierdza DR. Stary primary może wrócić tylko jako replika (RB-04, Should).

**Gdy skrypt odmówi** (kod 2): replika nie działa albo Edge nie dał się odgrodzić — wtedy przełączenie byłoby
groźniejsze niż przerwa. Skrypt nie promuje repliki i mówi dlaczego.

## 4. Pokaz 2 — uszkodzenie danych i PITR (DR-02, ok. 6 min)

Po pokazie 1 Edge jest odgrodzony, więc przed PITR potrzebne jest świeże środowisko: `make demo-m5` (ok. 2 min),
albo — prościej — pokaż PITR jako pierwszy.

1. Kopia pełna powstaje sama zaraz po starcie (`make status`, sekcja kopii).
2. **Uszkodzenie logiczne** — „błędny skrypt administratora” nadpisuje i usuwa część zamówień:

   ```bash
   make chaos S=S6
   ```

   Z wyjścia przepisz `xid` i `t_target` (są też w `chaos/runs/<czas>-S6/wstrzykniecia.jsonl`).
3. **Odtworzenie** tuż sprzed szkodliwej transakcji:

   ```bash
   make restore XID=<xid> INCIDENT="<t_target>"
   ```

   Skrypt: obie strony bramy w MAINT (503) → archiwizacja bieżącego WAL → odtworzenie kopii z S3 do osobnej instancji
   (`backup-verifier`, klucz tylko do odczytu) → walidacja (złota suma, `pg_amcheck`, brak zmian po incydencie) →
   podmiana bazy Edge (stary katalog zostaje w wolumenie `feniks_edge-pgdata-przed-pitr-<czas>`) → usługa działa →
   odbudowa repliki DR i nowa kopia pełna. Przy niezgodnej walidacji skrypt **nie podmienia** bazy.
4. Raport: `evidence/RB-02/<czas>/report.json` (kroki, walidacja, `rto_techniczne_skrypt_s`, nowa linia czasu).

## 5. Pozostałe polecenia M5

| Polecenie | Co robi | Czas |
|---|---|---|
| `make verify` | RB-05: `pgbackrest verify` i odtworzenie ostatniej kopii z walidacją danych | 3–5 min |
| `make test-sec` | SEC-01, 02, 04, 10, 12 na żywo i SEC-06 (pytest) → `evidence/SEC/<czas>` | ok. 2 min |
| `make test-dr T=DR-01 RUNS=3` | pełne przebiegi DR-01, każdy na świeżym środowisku → `evidence/DR-01/<czas>` | ok. 8 min / przebieg |
| `make test-dr T=DR-02 RUNS=3` | pełne przebiegi DR-02 → `evidence/DR-02/<czas>` | ok. 12 min / przebieg |
| `make dr-report` | min / mediana / p90 / maks. RTO i RPO, tabela i wykres → `evidence/DR-analiza/<czas>` | sekundy |

`make test-dr` usuwa wolumeny na początku każdego przebiegu — nie uruchamiaj go w trakcie pokazu.

## 6. Powrót do stanu wyjściowego

Powrót do Edge (RB-04, DR-05) to zadanie Should (US-27) i nie ma go w skryptach. W laboratorium
po pokazie: `make demo-m5` (świeże środowisko) albo `make demo` (stos M3/M4).
