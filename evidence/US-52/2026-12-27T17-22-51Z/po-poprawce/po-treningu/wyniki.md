# Końcowa ocena modelu lab-20261227.1310 na nowych przebiegach

Wygenerowano 2026-12-27T17:22:58Z (`python -m feniks_ai final`, `make ai-eval`). Model, kalibracja i próg θ = 0,61 bez zmian od treningu (2026-12-27); żaden z 2 przebiegów nie był użyty przy treningu ani w teście z M4.

## AI-01: B0 i M1 na tych samych przebiegach

| Miara | B0 — progi | M1 — model |
|---|---|---|
| Awarie wykryte przed czasem | 0/1 | 1/1 |
| Mediana wyprzedzenia (95% CI) | — | 4 min 45 s (4 min 45 s–4 min 45 s) |
| Precyzja okien | — | 1,00 |
| Czułość okien | 0,00 | 0,57 |
| PR-AUC | — | 0,608 |
| Fałszywe alarmy | 0 w 2,19 h | 0 w 2,19 h |
| … na 24 h (95% CI) | 0,0 (0,0–40,5) | 0,0 (0,0–40,5) |

## Kryteria NFR-06 (M1)

| Kryterium | Wartość | Cel | Spełnione |
|---|---|---|---|
| czulosc_zdarzeniowa | 1,00 | >= 0.8 | tak |
| mediana_wyprzedzenia_s | 285,00 | >= 300 | **nie** |
| przewaga_nad_B0_s | — | >= 120 | **nie** |
| fa_24h | 0,00 | <= 2.0 | tak |
| precyzja_okien | 1,00 | >= 0.7 | tak |

Potwierdzenie limitu fałszywych alarmów wymagałoby 44 h ruchu bez ani jednego alarmu.

Alerty na żywo (AI-02) pominięte: podczas przebiegów w laboratorium działała inna wersja modelu.
