# M4 — próba generalna demo: S1 na żywo z predyktorem AI (11.12.2026)

> **Przebieg:** 11.12.2026, 15:59–16:24 UTC · **Stos:** profile `core,monitoring,ai`, nakładka `chaos/compose.s1.yml`,
> świeże wolumeny ośrodków · **Model:** `lab-20261211.1558` (θ = 0,61) · **Scenariusz:**
> `chaos/chaos.py S1 --seed 2000 --przed-s 900 --degradacja-s 300 720 --po-awarii-s 180`
> (wylosowana degradacja 553 s)

Przebieg nie należał do zbioru uczącego ani testowego (nowe ziarno, uruchomiony po treningu).

## Oś czasu

| Czas UTC | Od odcięcia łącza | Zdarzenie | Źródło |
|---|---|---|---|
| 16:14:28 | 0 s | odcięcie łącza WAN (S1) | `wstrzykniecia.jsonl` |
| 16:14:45 | +17 s | ryzyko M1 0,47 | `ryzyko.json` |
| 16:15:00 | +32 s | ryzyko M1 0,92 (> θ = 0,61) | `ryzyko.json` |
| **16:16:00** | **+92 s** | **AL-11 PredictedFailureRisk — firing (5 min 22 s przed awarią)** | `alerty-firing.json` |
| 16:16:40 | +2 min 12 s | AL-04 ReplicationLagHigh — firing | `alerty-firing.json` |
| 16:20:24 | +5 min 56 s | wolne miejsce WAL < 10 % — tu zadziałałaby reguła B0 | `wstrzykniecia.jsonl` |
| 16:21:00 | +6 min 32 s | AL-07 WalArchiveStale — firing | `alerty-firing.json` |
| 16:21:22 | +6 min 54 s | **PANIC bazy Edge** (brak miejsca na WAL) | `wstrzykniecia.jsonl` |
| 16:21:45 | awaria + 23 s | AL-01 ServiceDownViaGateway — firing | `alerty-firing.json` |
| 16:22:05 | awaria + 43 s | AL-02 EdgeSiteDown — firing | `alerty-firing.json` |
| 16:23:35 | awaria + 2 min 13 s | AL-12 HighLatency, AL-13 HighErrorRate — firing | `alerty-firing.json` |

Wyprzedzenie AL-11 względem awarii: **5 min 22 s**; reguły progowe B0 (AL-12, AL-13) w tym scenariuszu reagują
dopiero po awarii, a próg wolnego miejsca WAL — ok. 1 min przed nią.

## Zrzuty D1

Godzina w nazwie pliku to początek wykonywania zrzutu; strona renderuje się ok. 15 s później
(logowanie i 12 s oczekiwania na panele).

| Plik | Stan |
|---|---|
| `1-przed-odcieciem-16-13.png` | stan normalny: EDGE, sondy zielone, ryzyko ~0 % |
| `2-AL-11-ryzyko-16-16.png` | Edge działa, ryzyko 92 %, AL-11 firing, AL-04 pending — **kluczowa klatka** |
| `3-przed-awaria-16-20.png` | ok. 20 s przed awarią: zaległość slotu ~140 MiB, wiek archiwum > 5 min, AL-04, AL-07 i AL-11 firing |
| `4-po-awarii-16-23.png` | aktywny ośrodek BRAK, sondy czerwone, AL-01 i AL-02 firing |

## Ustalenia

- **Tuż po odtworzeniu ośrodków ryzyko wynosiło 1** (do 15:59:25): 15-minutowe okno historii predyktora
  obejmowało jeszcze awarię z ostatniego przebiegu kampanii. Spadło poniżej θ o 15:59:30 i do odcięcia łącza
  było bliskie 0. W tym samym czasie (15:59:10–15:59:30) AL-01 krótko wszedł w firing — to restart ośrodków,
  nie część scenariusza. Na spotkaniu stos startujemy ≥ 15 min przed pokazem.
- Po awarii ryzyko na chwilę spadło (0,32 o 16:22), bo predyktor nie dostaje już części sygnałów z Edge,
  i wróciło powyżej θ o 16:23:30. Ocena po awarii nie jest celem modelu (okna po T_fail są maskowane).
- Część wykresu ryzyka sprzed 15:59 pochodzi z poprzedniego modelu (θ = 0,50, linia przerywana niżej) — zrzuty
  obejmują 30 min.
- Panel „Predyktor — czas oceny i świeżość” pokazuje 10–23 s od ostatniej oceny — to efekt zbierania metryk
  co 15 s, a nie opóźnienia predyktora.
