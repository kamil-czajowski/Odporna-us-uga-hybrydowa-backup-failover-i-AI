# Raport z testu DR — [ID testu], przebieg [n]

> Szablon do kopiowania: `evidence/<ID testu>/<data>/RAPORT.md`. Wartości w nawiasach kwadratowych zastąp danymi z przebiegu.

| Pole | Wartość |
|---|---|
| Test | [np. DR-01 — przełączenie po awarii ośrodka (S5)] |
| Data i godzina startu (UTC) | [RRRR-MM-DDTGG:MM:SSZ] |
| Wykonawca / obserwator | [osoba] / [osoba] |
| Wersja systemu (commit) | [skrót SHA] |
| Środowisko | [maszyna demonstracyjna / inna — jaka] |
| Warunki wstępne spełnione | [tak / nie — które nie] |

## 1. Przebieg

| Zdarzenie | Znacznik czasu (UTC) | Źródło |
|---|---|---|
| Wstrzyknięcie awarii (`T_fail`) | | log skryptu chaos |
| Alert (`T_detect`) | | Alertmanager |
| Start procedury (`T_decision`) | | log skryptu procedury |
| Usługa przywrócona (`T_restored`) | | `rpo-probe` |

Kroki procedury i ich czasy: `timeline.jsonl`.

## 2. Wyniki

| Miara | Wartość | Cel | Spełniony |
|---|---|---|---|
| RTO całkowite (`T_restored − T_fail`) | | | |
| RTO techniczne (`T_restored − T_decision`) | | | |
| Czas wykrycia (`T_detect − T_fail`) | | ≤ 60 s | |
| RPO | | | |
| Utracone zapisy kontrolne | | | |
| (DR-02) Zapisy po `T_target` odrzucone przez PITR | | — | — |

## 3. Weryfikacja danych

- Złota suma kontrolna danych historycznych: [zgodna / niezgodna]
- Liczności tabel: [wartości przed / po]
- `pg_amcheck`: [wynik]

## 4. Ślad audytu

[Odnośnik do `timeline.jsonl` i zapytania w Loki; kto uruchomił procedurę i z jakim powodem.]

## 5. Odchylenia i usterki

| Usterka | Opis | Ważność | Wpis na liście usterek |
|---|---|---|---|
| | | | D-[nr] |

## 6. Wnioski

[Co zadziałało, co poprawić, czy wynik wpływa na model zagrożeń lub runbook.]

## 7. Dowody

Katalog: `evidence/[ID testu]/[data]/` — `report.json`, `timeline.jsonl`, `probe.jsonl`, `alerts.json`, `dashboard.png`, `logs.txt`, `SHA256SUMS`.
