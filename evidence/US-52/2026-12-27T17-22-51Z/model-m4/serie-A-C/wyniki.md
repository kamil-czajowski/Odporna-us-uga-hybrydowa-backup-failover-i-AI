# Końcowa ocena modelu lab-20261211.1558 na nowych przebiegach

Wygenerowano 2026-12-27T17:22:54Z (`python -m feniks_ai final`, `make ai-eval`). Model, kalibracja i próg θ = 0,61 bez zmian od treningu (2026-12-11); żaden z 5 przebiegów nie był użyty przy treningu ani w teście z M4.

## AI-01: B0 i M1 na tych samych przebiegach

| Miara | B0 — progi | M1 — model |
|---|---|---|
| Awarie wykryte przed czasem | 1/3 | 3/3 |
| Mediana wyprzedzenia (95% CI) | 0 min 55 s (0 min 55 s–0 min 55 s) | 4 min 45 s (3 min 30 s–7 min 40 s) |
| Precyzja okien | 1,00 | 0,43 |
| Czułość okien | 0,03 | 0,63 |
| PR-AUC | — | 0,686 |
| Fałszywe alarmy | 0 w 3,54 h | 5 w 3,54 h |
| … na 24 h (95% CI) | 0,0 (0,0–25,0) | 33,9 (11,0–79,2) |

## Kryteria NFR-06 (M1)

| Kryterium | Wartość | Cel | Spełnione |
|---|---|---|---|
| czulosc_zdarzeniowa | 1,00 | >= 0.8 | tak |
| mediana_wyprzedzenia_s | 285,00 | >= 300 | **nie** |
| przewaga_nad_B0_s | 230,00 | >= 120 | tak |
| fa_24h | 33,92 | <= 2.0 | **nie** |
| precyzja_okien | 0,43 | >= 0.7 | **nie** |

Potwierdzenie limitu fałszywych alarmów wymagałoby 44 h ruchu bez ani jednego alarmu.

## AI-02: alerty, które odpaliły w Prometheusie w czasie awarii

| Przebieg | Awaria po odcięciu łącza | AL-11 przed awarią | AL-12 przed awarią | AL-13 przed awarią | Predyktor działał |
|---|---|---|---|---|---|
| 2026-12-27T12-26-02Z-S1 | 8 min 54 s | 7 min 25 s | — | — | 99% czasu |
| 2026-12-27T12-52-22Z-S1 | 4 min 59 s | 3 min 35 s | — | — | 100% czasu |
| 2026-12-27T15-22-35Z-S1 | 5 min 59 s | 4 min 20 s | — | — | 99% czasu |

## AI-03: ruch bez awarii (S7)

Przebiegi (predyktor działał): 2026-12-27T12-26-02Z-S7 (100% czasu), 2026-12-27T15-22-37Z-S7 (100% czasu). Epizody AL-11 odpalone na żywo: **4**.
