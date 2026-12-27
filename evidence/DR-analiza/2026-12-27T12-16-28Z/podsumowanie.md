# Analiza pomiarów RTO/RPO (US-51)

Wygenerowano 2026-12-27T12:16:28.046Z z `evidence/DR-01/*/report.json` i `evidence/DR-02/*/report.json` (`scripts/dr_report.py`). Statystyki: minimum, mediana, 90. percentyl (najbliższa ranga), maksimum.

## DR-01

Przebiegi: 6, zaliczone: 6. Cele: rto_calkowite_s ≤ 300 s, rto_techniczne_s ≤ 60 s, rpo_s ≤ 30 s.

| Miara | n | min | mediana | p90 | maks. | cel | spełniony (maks.) |
|---|---|---|---|---|---|---|---|
| RTO całkowite | 6 | 38,0 s | 41,5 s | 43,5 s | 43,5 s | ≤ 300 s | tak |
| RTO techniczne | 6 | 3,8 s | 4,7 s | 5,3 s | 5,3 s | ≤ 60 s | tak |
| TTD (wykrycie) | 6 | 32,9 s | 37,4 s | 38,5 s | 38,5 s | — | — |
| RPO | 6 | 0,0 s | 0,0 s | 0,0 s | 0,0 s | ≤ 30 s | tak |
| utracone zapisy | 6 | 0 | 0 | 0 | 0 | — | — |

| Przebieg | Wynik | RTO całk. | RTO techn. | RPO | utracone | katalog |
|---|---|---|---|---|---|---|
| 1 | zaliczony | 42,7 s | 5,3 s | 0,0 s | 0 | `evidence/DR-01/2026-12-12T13-52-07Z` |
| 2 | zaliczony | 43,5 s | 5,1 s | 0,0 s | 0 | `evidence/DR-01/2026-12-12T13-55-02Z` |
| 3 | zaliczony | 38,4 s | 4,3 s | 0,0 s | 0 | `evidence/DR-01/2026-12-12T13-57-56Z` |
| 4 | zaliczony | 41,7 s | 4,3 s | 0,0 s | 0 | `evidence/DR-01/2026-12-27T12-01-22Z` |
| 5 | zaliczony | 38,0 s | 5,0 s | 0,0 s | 0 | `evidence/DR-01/2026-12-27T12-04-14Z` |
| 6 | zaliczony | 41,2 s | 3,8 s | 0,0 s | 0 | `evidence/DR-01/2026-12-27T12-07-06Z` |

## DR-02

Przebiegi: 6, zaliczone: 6. Cele: rto_calkowite_s ≤ 1800 s, rpo_s ≤ 300 s.

| Miara | n | min | mediana | p90 | maks. | cel | spełniony (maks.) |
|---|---|---|---|---|---|---|---|
| RTO całkowite | 6 | 19,2 s | 23,1 s | 26,1 s | 26,1 s | ≤ 1800 s | tak |
| RTO techniczne | 6 | 8,3 s | 11,8 s | 15,2 s | 15,2 s | — | — |
| RPO | 6 | 0,0 s | 0,0 s | 0,0 s | 0,0 s | ≤ 300 s | tak |
| utracone zapisy | 6 | 0 | 0 | 0 | 0 | — | — |
| odrzucone po incydencie (PITR) | 6 | 10 | 11 | 11 | 11 | — | — |

| Przebieg | Wynik | RTO całk. | RTO techn. | RPO | utracone | katalog |
|---|---|---|---|---|---|---|
| 1 | zaliczony | 24,5 s | 13,2 s | 0,0 s | 0 | `evidence/DR-02/2026-12-12T13-21-46Z` |
| 2 | zaliczony | 20,8 s | 9,4 s | 0,0 s | 0 | `evidence/DR-02/2026-12-12T14-00-46Z` |
| 3 | zaliczony | 26,1 s | 15,2 s | 0,0 s | 0 | `evidence/DR-02/2026-12-12T14-02-54Z` |
| 4 | zaliczony | 21,7 s | 10,9 s | 0,0 s | 0 | `evidence/DR-02/2026-12-27T12-09-59Z` |
| 5 | zaliczony | 24,5 s | 12,8 s | 0,0 s | 0 | `evidence/DR-02/2026-12-27T12-12-09Z` |
| 6 | zaliczony | 19,2 s | 8,3 s | 0,0 s | 0 | `evidence/DR-02/2026-12-27T12-14-21Z` |

![RTO na przebieg](rto.svg)
