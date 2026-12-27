# Końcowa ocena modelu lab-20261227.1310 na nowych przebiegach

Wygenerowano 2026-12-27T17:22:57Z (`python -m feniks_ai final`, `make ai-eval`). Model, kalibracja i próg θ = 0,61 bez zmian od treningu (2026-12-27); żaden z 5 przebiegów nie był użyty przy treningu ani w teście z M4.

**Sprzed treningu tego modelu** (nie są dla niego niezależnym sprawdzeniem, alertów na żywo z nich nie liczymy): 2026-12-27T12-26-02Z-S1, 2026-12-27T12-26-02Z-S7, 2026-12-27T12-52-22Z-S1.

## AI-01: B0 i M1 na tych samych przebiegach

| Miara | B0 — progi | M1 — model |
|---|---|---|
| Awarie wykryte przed czasem | 1/3 | 3/3 |
| Mediana wyprzedzenia (95% CI) | 0 min 55 s (0 min 55 s–0 min 55 s) | 4 min 45 s (3 min 30 s–7 min 40 s) |
| Precyzja okien | 1,00 | 1,00 |
| Czułość okien | 0,03 | 0,63 |
| PR-AUC | — | 0,683 |
| Fałszywe alarmy | 0 w 3,54 h | 0 w 3,54 h |
| … na 24 h (95% CI) | 0,0 (0,0–25,0) | 0,0 (0,0–25,0) |

## Kryteria NFR-06 (M1)

| Kryterium | Wartość | Cel | Spełnione |
|---|---|---|---|
| czulosc_zdarzeniowa | 1,00 | >= 0.8 | tak |
| mediana_wyprzedzenia_s | 285,00 | >= 300 | **nie** |
| przewaga_nad_B0_s | 230,00 | >= 120 | tak |
| fa_24h | 0,00 | <= 2.0 | tak |
| precyzja_okien | 1,00 | >= 0.7 | tak |

Potwierdzenie limitu fałszywych alarmów wymagałoby 44 h ruchu bez ani jednego alarmu.

Alerty na żywo (AI-02) pominięte: podczas przebiegów w laboratorium działała inna wersja modelu.
