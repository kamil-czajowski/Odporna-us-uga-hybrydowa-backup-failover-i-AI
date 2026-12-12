# M4 — materiał do prezentacji (12.12.2026, 11:15–14:15)

> Wymagania M4 ([dokument 10](10-backlog-i-harmonogram.md), rozdział 2): **działająca analityka, alert, metryki jakości** —
> dashboard D1, alert reaktywny, rosnące ryzyko AI w scenariuszu S1, wstępna tabela B0/M1. Zakres Must według ADR-012.
> Praca jest na gałęzi przeglądowej (nie w `main`) — zespół przegląda ją przed scaleniem; reguły alertów (US-37)
> to szkic do przeglądu przez Krzysztofa (właściciel US-37).

## 1. Co pokazujemy — plan na ok. 15 minut

| Min | Co | Gdzie | Kto mówi |
|---|---|---|---|
| 0–2 | Stan po M3: środowisko od zera trzema poleceniami, INT-01 9/9 | `evidence/M3/` | Kamil |
| 2–5 | **D1 na żywo**: aktywny ośrodek, sondy, SLI, p95, replikacja, WAL, archiwizacja, ryzyko AI, tabela alertów | Grafana → FENIKS → D1 | Mateusz |
| 5–12 | **S1 na żywo**: odcięcie łącza → rośnie zaległość slotu → ryzyko AI > θ → **AL-11 (predykcyjny)** → AL-04/AL-07 (reaktywne) → PANIC bazy → **AL-02 EdgeSiteDown** | D1 + terminal | Mateusz |
| 12–14 | **Tabela B0/M1** i co z niej wynika (rozdział 4) | ten plik / dokument 08, §10 | Mateusz |
| 14–15 | Ograniczenia, co dalej w M5 | rozdział 6 | Bartek |

Jeśli demo na żywo zawiedzie: zrzuty D1 z próby generalnej w [`evidence/M4/`](../evidence/M4/) (kolejne minuty tego
samego scenariusza) i wykresy ryzyka z [`evidence/US-41/2026-12-11T15-58Z/`](../evidence/US-41/2026-12-11T15-58Z/).

## 2. Przygotowanie przed spotkaniem (co najmniej 20 min wcześniej)

S1 doprowadza do awarii tylko na świeżym środowisku z nakładką WAL 192 MiB, a predyktor potrzebuje 15 min historii
metryk (okno cech). Dlatego stos startujemy wcześniej, a S1 uruchamiamy z krótką fazą „przed”.

**Pokaz M3 i M4 (oraz M5 — [M3-M4-M5-demo.md](M3-M4-M5-demo.md)) na jednym stosie:** `make demo` (nakładka S1, profile z AI, 5000 zamówień zamiast 200 000) —
instrukcja i scenariusz M3 w [M3-M4-demo.md](M3-M4-demo.md). Poniżej wariant tylko dla M4, bez danych startowych.

```bash
git switch m4-monitoring-ai                             # gałąź z paczki; po przeglądzie i scaleniu: main
make init                                               # sekrety, CA, obrazy (w tym feniks/ai-predictor)
export COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml
docker compose --profile '*' down -v                    # świeże wolumeny (usuwa dane laboratorium)
COMPOSE_PROFILES=core,monitoring,ai make up
tests/monitoring/check-monitoring.sh                    # promtool + dashboard: 6 PASS
```

Bez `make seed` — S1 z nakładką nie potrzebuje danych startowych, a seed zapisuje ok. 139 MB WAL (prawie cały wolumen).

Grafana: <http://127.0.0.1:3000>, użytkownik `admin`, hasło: `cat secrets/grafana_admin_password`.
Dashboard: **FENIKS → D1 — Ciągłość działania** (odświeżanie 10 s, zakres 30 min).

Przed pokazem sprawdzić na D1: ośrodek **EDGE**, sondy „Usługa przez bramę” i „Edge” **TAK**, ryzyko AI bliskie 0 %,
w tabeli alertów najwyżej `PredictorDown`, jeśli predyktor wystartował przed chwilą. Po świeżym starcie ryzyko jest
przez kilka minut nieprzewidywalne (okna cech bez historii) — dlatego 15 min zapasu.

## 3. Demo S1 na żywo — scenariusz

```bash
make chaos S=S1 ARGS="--seed 2000 --przed-s 60 --degradacja-s 300 420"
```

| Czas | Co się dzieje | Co widać na D1 | Co mówimy |
|---|---|---|---|
| 0–60 s od startu | ruch normalny | wszystko zielone, ryzyko ~0 % | „stan normalny, Edge obsługuje ruch” |
| ok. 60 s od startu (= 0) | **odcięcie łącza WAN** (Toxiproxy: `edge-pg`, `dr-s3`) | rośnie „Zaległość replikacji (slot dr_slot)” | „replika i archiwum WAL przestają odbierać; WAL rośnie w Edge” |
| +30 s | ryzyko M1 przekracza θ = 0,61 (w próbie: 0,92) | panel „Ryzyko…” powyżej czerwonej linii | „model widzi prekursor — z metryk, nie z logu chaosu” |
| +1,5 min | **AL-11 PredictedFailureRisk** firing (`for: 1m`) | tabela alertów | „ostrzeżenie predykcyjne — ok. 5 min przed awarią” |
| +2 min | **AL-04 ReplicationLagHigh** (slot > 16 MiB) | tabela alertów | „alert reaktywny — RPO zagrożone” |
| ~1 min przed awarią | wolne miejsce WAL < 10 % — tu reaguje B0 | panel „Wolne miejsce na WAL” | „metoda progowa reaguje dopiero teraz” |
| tuż przed awarią | **AL-07 WalArchiveStale** (wiek archiwum > 5 min i błędy) | panel archiwizacji | „kopie WAL w S3 nieaktualne” |
| 5–7 min | **PANIC bazy Edge** (brak miejsca na WAL) | sondy Edge i brama NIE, aktywny ośrodek BRAK | „awaria; AL-01 i AL-02 po 20–45 s” |

**Próba generalna 11.12.2026** (ten sam stos i model, ziarno 2000, faza normalna 15 min zamiast 60 s, bo stos był
świeżo odtworzony): odcięcie 16:14:28 → ryzyko 0,92 o 16:15:00 → **AL-11 16:16:00** → AL-04 16:16:40 → wolne WAL
< 10 % 16:20:24 → AL-07 16:21:00 → **PANIC 16:21:22** → AL-01 16:21:45, AL-02 16:22:05. **AL-11 wyprzedził awarię
o 5 min 22 s**, sygnał B0 — o 58 s. Zrzuty D1 i dane: [`evidence/M4/2026-12-11-proba-demo-S1/`](../evidence/M4/2026-12-11-proba-demo-S1/).
Klatka do slajdu, gdyby demo na żywo zawiodło: `2-AL-11-ryzyko-16-16.png` (Edge działa, ryzyko 92 %, AL-11 firing).

Po awarii środowisko zostaje w stanie awarii do decyzji operatora (failover to M5). Powrót do pracy:
`docker compose --profile '*' down -v` i ponownie `make up`.

## 4. Liczby do slajdu — wstępna tabela B0/M1

Kampania laboratoryjna 11.12.2026: **10 przebiegów** (7 × S1 do awarii, 3 × S7 zdarzenia niegroźne), każdy na świeżym
środowisku; do treningu 9 (pierwszy S1 miał za krótką fazę normalną). Test: 3 odłożone przebiegi (2 × S1, 1 × S7).

| Metoda | Wykryte awarie | Mediana wyprzedzenia | Fałszywe alarmy | Precyzja okien | PR-AUC |
|---|---|---|---|---|---|
| B0 — progi (p95, 5xx, wolne WAL < 10 %, pamięć) | 2/2 | **0,9 min** | 0 w 0,62 h | 1,00 | — |
| M1 — HistGradientBoosting + kalibracja | 2/2 | **4,7 min** | 0 w 0,62 h | 1,00 | 0,75 |

- Kryteria NFR-06: spełnione 4 z 5 (czułość, przewaga nad B0 o 3,75 min, precyzja, brak fałszywych alarmów);
  **niespełniona mediana wyprzedzenia ≥ 5 min (4,7 min)** — ograniczona długością degradacji w S1 (5–7 min od odcięcia do awarii).
- Czas oceny: 5 ms na CPU. Model 200 KB, 88 cech z 12 sygnałów, θ = 0,61 z walidacji.
- Wykres do pokazania: [`ryzyko-2026-12-11T14-03-49Z-S1.png`](../evidence/US-41/2026-12-11T15-58Z/ryzyko-2026-12-11T14-03-49Z-S1.png).

## 5. Co zostało zrobione (zakres Must, ADR-012)

| Zadanie | Stan | Gdzie |
|---|---|---|
| US-34 Prometheus, eksportery, sondy, remote-write | gotowe | `monitoring/prometheus/`, `monitoring/blackbox/` |
| US-35 jeden agent Alloy | gotowe | `monitoring/alloy/config.alloy` |
| US-36 dashboard D1 jako kod | gotowe (bez paneli kopii, testu odtworzenia i RTO/RPO — M5) | `monitoring/grafana/dashboards/` |
| US-37 reguły AL-01, 02, 04, 07, 11, 12, 13 widoczne w Grafanie | **szkic do przeglądu Krzysztofa**; testy promtool zaliczone | `monitoring/prometheus/rules/`, `tests/monitoring/` |
| US-38 scenariusze S1, S5, S6, S7 | gotowe wcześniej (Kamil) | `chaos/` |
| US-39 zbiór danych | gotowe — dane laboratoryjne; generator syntetyczny przeniesiony do M5 | `evidence/US-39/`, `ai/lab/` |
| US-40 B0 | gotowe | `ai/feniks_ai/methods.py` |
| US-41 M1, ewaluacja, karta modelu | gotowe (wstępne) | `ai/model/`, `evidence/US-41/` |
| US-42 `ai-predictor` i AL-11 | gotowe | `ai/predictor/`, profil Compose `ai` |

Dodatkowo: AL-16 PredictorDown, cele `make ai-collect/ai-export/ai-train/ai-plot`, zadanie CI `testy-ai`,
aktualizacja dokumentów 07 i 08. Testy: promtool 6/6, pytest `ai/tests` 13/13, `tests/infra/test_compose.py` 27/27, ruff bez uwag.

## 6. Ograniczenia — mówimy otwarcie

- **Mała próba.** 2 awarie testowe i 0,6 h ruchu bez awarii — przedziały ufności szerokie (czułość 0,16–1,00;
  fałszywe alarmy 0–142 na 24 h). To wynik wstępny, nie ocena jakości. W M5: więcej przebiegów, dłuższe S7.
- **Jeden typ awarii** (S1). S2–S4 są poza zakresem (ADR-012), więc model nie zna innych degradacji.
- **Skrócona degradacja** (5–7 min zamiast 5–20) — stąd wyprzedzenie poniżej 5 min.
- **Brak ruchu użytkowników w przebiegach.** Znaleźliśmy przez to artefakt: pierwszy model końcowy opierał się na
  liczbie żądań HTTP, która w laboratorium liczy tylko kontrole zdrowia. Wykryliśmy to ważnością permutacyjną
  i usunęliśmy sygnał. Dobra historia na pytanie „skąd wiecie, że model nie oszukuje?”.
- **Test był użyty więcej niż raz** — przy wykrywaniu artefaktów (opisane w dokumencie 08, §10). Uczciwy test
  wymaga nowych przebiegów — M5.
- **Po odtworzeniu ośrodka ryzyko bywa wysokie przez chwilę** (w próbie generalnej: 30 s), bo 15-minutowe okno historii obejmuje jeszcze
  awarię. Do poprawy w M5 (np. reset po zmianie wersji bazy albo maskowanie okna).
- **Bez Alertmanagera i Mailpit** (Should, US-67) — alerty widać w Grafanie i Prometheusie, nie ma powiadomień e-mail.
- **US-37 to szkic** — reguły napisane i przetestowane, ale wymagają przeglądu właściciela.

## 7. Pytania, których się spodziewamy

| Pytanie | Odpowiedź |
|---|---|
| Czemu nie dane syntetyczne jak w PoC-3? | Pomiar pokazał, że „opóźnienie repliki w sekundach” przy przerwie łącza wynosi 0 — generator zakładał inaczej. Wolimy prawdziwe przebiegi; generator dopasujemy w M5. |
| Skąd model wie o awarii — nie z logu chaosu? | Tylko z 12 metryk Prometheusa (zapytania w `ai/feniks_ai/signals.py`). Log służy wyłącznie do etykiet i ewaluacji. |
| Co jeśli predyktor padnie? | AL-16 PredictorDown; alerty reaktywne działają niezależnie. |
| Czy model coś przełącza? | Nie — tylko wystawia metrykę; AL-11 jest doradczy, decyzja należy do człowieka (RB-01). |
| Czy plik modelu można podmienić? | Predyktor sprawdza SHA-256 z karty modelu przed wczytaniem (T-19) i kończy pracę przy niezgodności. |
| Czemu model nie używa natężenia ruchu? | Pierwsza wersja (commit `c3ba2b3`) opierała się głównie na `req_rate`, a w laboratorium to tylko ruch kontroli zdrowia — ważność permutacyjna to wykazała. Usunęliśmy sygnał i przetrenowaliśmy; obecny model korzysta z p95 i zaległości slotu, żadna grupa sygnałów nie jest krytyczna. |
| Czemu θ = 0,61? | Maksymalne F1 na walidacji przy limicie fałszywych alarmów; ustalony przed testem. Reguła AL-11 bierze θ z metryki predyktora, więc nowy model nie wymaga zmiany reguły. |

## 8. Pliki do otwarcia w czasie spotkania

- [`docs/08-ai-ml.md`](08-ai-ml.md), rozdział 10 — tabela i interpretacja;
- [`docs/07-monitoring.md`](07-monitoring.md), rozdziały 6–7 — D1 i reguły z odstępstwami;
- [`ai/model/model-card.json`](../ai/model/model-card.json) — karta modelu;
- [`evidence/US-39/2026-12-11-kampania/README.md`](../evidence/US-39/2026-12-11-kampania/README.md) — przebiegi i ustalenia;
- [`evidence/M4/`](../evidence/M4/) — próba generalna demo (zrzuty D1).
