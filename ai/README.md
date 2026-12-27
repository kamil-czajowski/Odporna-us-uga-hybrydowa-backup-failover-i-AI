# Część AI — wczesne ostrzeganie o awarii (US-39 – US-42, US-52)

Model szacuje co 15 s ryzyko, że ośrodek Edge stanie się niedostępny w ciągu **10 minut**. Wynik trafia
do Prometheusa jako `feniks_failure_risk{site="edge"}`, a alert **AL-11** odpala, gdy ryzyko przez 1 min
przekracza próg θ z karty modelu. Alert jest **doradczy** — o przełączeniu decyduje człowiek.
Projekt metody: [dokument 08](../docs/08-ai-ml.md); dowód wykonalności na danych syntetycznych:
[`poc/poc3-ai`](../poc/poc3-ai/).

## Zawartość

| Ścieżka | Co to jest |
|---|---|
| `feniks_ai/signals.py` | 11 sygnałów modelu jako zapytania PromQL (te same w eksporcie i w predyktorze); bez `req_rate` i `pg_conn` — patrz komentarz w pliku |
| `feniks_ai/dataset.py` | eksport przebiegu z Prometheusa do `dane.json` i odczyt zbioru danych (US-39) |
| `feniks_ai/features.py` | etykiety z sond (T_fail, H = 10 min) i 81 cech okien 1/5/15 min |
| `feniks_ai/methods.py` | B0 (progi jak AL-12/AL-13 + wolne WAL + pamięć) i M1 (HistGradientBoosting, kalibracja, θ) |
| `feniks_ai/train.py` | trening, ewaluacja na odłożonych przebiegach, model i karta modelu (US-40, US-41) |
| `feniks_ai/final_eval.py` | końcowa ocena gotowego modelu na nowych przebiegach, bez treningu (US-52) |
| `feniks_ai/report.py` | wykresy ryzyka do dowodów |
| `predictor/app.py` | usługa `ai-predictor` (US-42): ocena co 15 s, metryki na `:8000/metrics` |
| `model/` | model (`feniks-failure-risk.joblib`) i karta modelu (`model-card.json`) |
| `lab/campaign.sh` | kampania przebiegów laboratoryjnych S1/S7 (świeże środowisko przed każdym przebiegiem) |
| `tests/` | testy: etykiety, przyczynowość cech, eksport, spójność modelu i karty, kontrola SHA-256 |

## Przepływ

```bash
make up                                   # stos z profilami core,monitoring (COMPOSE_PROFILES)
COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml make ai-collect   # ok. 3,5 h: 6 × S1, 3 × S7
make ai-export                            # dane.json dla zakończonych przebiegów (gdy kampania przerwana)
make ai-train                             # model + karta do ai/model, dowody do evidence/US-41/<czas>
make ai-eval                              # ocena gotowego modelu na nowych przebiegach → evidence/US-52/<czas>
make ai-plot EVIDENCE=<czas>              # wykresy ryzyka (Python z ai/requirements-dev.txt)
COMPOSE_PROFILES=core,monitoring,ai make up   # predyktor z nowym modelem
```

`ai-export` i `ai-train` działają w kontenerze `ai-predictor` (sieć `net-mgmt` — Prometheus nie ma portu
na hoście; te same wersje bibliotek co w usłudze).

## Dane: przebiegi laboratoryjne zamiast generatora

W PoC-3 model uczył się na danych z generatora syntetycznego. Na M4 uczymy go na **prawdziwych przebiegach**
S1 i S7 z laboratorium, bo pomiary pokazały, że jeden z sygnałów PoC zachowuje się inaczej niż w generatorze:
w czasie przerwy łącza `pg_replication_lag_seconds` w DR wynosi 0 (replika nie dostaje WAL, więc nie ma
opóźnienia odtwarzania). W modelu zastąpiła go zaległość slotu `dr_slot` w bajtach (`repl_backlog`).
Generatora nie dopasowaliśmy do tych pomiarów, więc model końcowy z niego nie korzysta.

## Bezpieczeństwo

- Plik joblib może wykonać kod przy wczytaniu, więc predyktor najpierw liczy SHA-256 i porównuje z kartą
  modelu; przy niezgodności kończy pracę (zagrożenie T-19), a AL-16 sygnalizuje brak predykcji.
- Predyktor tylko czyta z Prometheusa (sieć `net-mgmt`), działa jako użytkownik 10001, niczego nie przełącza.
- Dane nie zawierają danych osobowych — to metryki laboratorium.
