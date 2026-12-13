# US-39 — zbiór danych z przebiegów laboratoryjnych (kampania 11.12.2026)

> **Przebiegi:** 11.12.2026, 12:28–15:53 UTC · **Skrypt:** `ai/lab/campaign.sh` (`make ai-collect`) ·
> **Eksport:** `python -m feniks_ai export` (`make ai-export`) · **Stos:** gałąź `claude/great-johnson-mec3al`,
> profile `core,monitoring`, nakładka `chaos/compose.s1.yml`

Każdy przebieg startuje na świeżych wolumenach ośrodków (`docker compose rm` + `make up`); monitoring działa
bez przerwy. Katalog `przebiegi/<id>/` zawiera:

- `wstrzykniecia.jsonl` — log scenariusza z `chaos/chaos.py` (schemat `feniks-chaos/1`);
- `dane.json` — eksport z Prometheusa (schemat `feniks-ai-dane/1`): sonda Edge co 5 s i 13 sygnałów co 15 s (model M4 używa 12 — bez `req_rate`, patrz `ai/feniks_ai/signals.py`)
  od zdarzenia `start` do `koniec`, wraz z treścią zapytań PromQL.

Kolumny: *start scen.* — pierwsze wstrzyknięcie [s od startu]; *degradacja* — od odcięcia łącza do PANIC bazy
(z logu); *T_fail* — z sond (≥ 3 kolejne nieudane sondy Edge); *okna* — oceniane kroki 15 s (bez okien po awarii);
*y = 1* — okna w horyzoncie 10 min przed T_fail.

| Przebieg | Scen. | Ziarno | Wynik | Start scen. [s] | Degradacja [s] | T_fail [s] | Okna | y = 1 |
|---|---|---|---|---|---|---|---|---|
| `2026-12-11T12-28-26Z-S1` | S1 | 1001 | awaria | 300 | 534 | 840 | 56 | 40 |
| `2026-12-11T12-45-35Z-S7` | S7 | 1011 | ok | 204 |  |  | 61 | 0 |
| `2026-12-11T13-01-11Z-S1` | S1 | 1012 | awaria | 900 | 294 | 1200 | 80 | 40 |
| `2026-12-11T13-23-43Z-S1` | S1 | 1013 | awaria | 900 | 415 | 1320 | 88 | 40 |
| `2026-12-11T13-48-14Z-S7` | S7 | 1014 | ok | 409 |  |  | 61 | 0 |
| `2026-12-11T14-03-49Z-S1` | S1 | 1015 | awaria | 900 | 415 | 1320 | 88 | 40 |
| `2026-12-11T14-28-23Z-S1` | S1 | 1016 | awaria | 900 | 296 | 1205 | 81 | 40 |
| `2026-12-11T14-50-55Z-S7` | S7 | 1017 | ok | — (plan bez zdarzeń) |  |  | 61 | 0 |
| `2026-12-11T15-06-31Z-S1` | S1 | 1018 | awaria | 900 | 352 | 1255 | 84 | 40 |
| `2026-12-11T15-29-56Z-S1` | S1 | 1019 | awaria | 900 | 390 | 1295 | 87 | 40 |

## Ustalenia

- **Wszystkie 7 przebiegów S1 skończyło się awarią**, a T_fail z sond był 3–9 s po PANIC z logu (sonda co 5 s,
  3 nieudane z rzędu). Żaden S7 nie dał serii nieudanych sond.
- **Pierwszy przebieg S1 miał 5 min ruchu normalnego** zamiast 15. Przy horyzoncie 10 min okien bez zbliżającej się
  awarii było w nim ok. 4 min, a okna z etykietą 1 przypadały na początek przebiegu, gdy 15-minutowe okna cech
  są jeszcze niepełne. Wstępny trening uczył się wtedy „początek przebiegu = awaria”. Kampanię przerwaliśmy
  i wznowiliśmy z `PRZED_S=900`; ten przebieg zostaje w zbiorze, ale trening go pomija (`train.py`).
- **Degradacja trwała 294–534 s** — krócej niż horyzont 10 min. Część okien z etykietą 1 wypada więc przed
  odcięciem łącza, kiedy w metrykach nie ma jeszcze śladu awarii (98 z 240 okien y = 1 w przebiegach do treningu).
- **Opóźnienie repliki w sekundach jest w S1 bezużyteczne:** `pg_replication_lag_seconds` w DR wynosi 0, bo replika
  nic nie dostaje. Zaległość slotu `dr_slot` (`repl_backlog`) rośnie od pierwszych sekund po odcięciu łącza
  do ok. 125 MiB przed awarią.
- **Braki próbek** (7–9 kroków na przebieg S1) dotyczą metryk bazy i przypadają na chwilę awarii
  — postgres_exporter traci połączenie z bazą po PANIC.

## Jak powtórzyć

```bash
export COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml
make up
make ai-collect                    # PLAN="S7 S1 S1 S7 S1 S1 S7 S1 S1", PRZED_S=900; ok. 3,5 h
sha256sum -c evidence/US-39/2026-12-11-kampania/SHA256SUMS          # zgodność tego zbioru
```

Nowa kampania da inne wartości metryk (inne chwile, obciążenie hosta), ale te same plany scenariuszy dla tych
samych ziaren.
