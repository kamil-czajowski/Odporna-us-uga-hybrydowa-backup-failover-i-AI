# Model ryzyka awarii (US-41, US-42)

- `feniks-failure-risk.joblib` — model M1 (HistGradientBoosting + kalibracja izotoniczna), próg θ, lista cech
  i zapytań PromQL, wersja. Ładowany przez `ai-predictor` **dopiero po** sprawdzeniu SHA-256 z karty modelu
  (zagrożenie T-19: plik joblib może wykonać kod przy wczytaniu).
- `model-card.json` — karta modelu: przeznaczenie, dane, hiperparametry, θ, wyniki B0 i M1 na odłożonych
  przebiegach, kryteria NFR-06, ograniczenia, suma SHA-256.

Wersja `lab-20261227.1310` powstała z tych samych danych i podziału co model z M4 (`lab-20261211.1558`), ale bez
sygnału „liczba połączeń z bazą”, który dawał fałszywe alarmy (usterka D-12, dokument 08, rozdział 10.1).

Oba pliki powstają poleceniem `make ai-train` (dokument 08, rozdział 12). Nowy model = nowy commit obu plików;
reguła AL-11 bierze θ z metryki `feniks_failure_risk_threshold`, więc nie wymaga zmiany.
