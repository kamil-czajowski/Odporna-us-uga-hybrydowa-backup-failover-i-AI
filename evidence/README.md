# Dowody z testów

Każdy przebieg ma osobny katalog z czasem UTC w nazwie. Wyniki i wnioski opisuje [dokument 09](../docs/09-plan-testow.md#10-wyniki-końcowe),
tutaj są surowe zapisy: raporty JSON, logi, zrzuty. Od M3 w katalogu jest też `SHA256SUMS`, sprawdzany tak:

```bash
cd evidence/DR-01/2026-12-27T12-01-22Z && shasum -a 256 -c SHA256SUMS
```

## Najważniejsze na audyt i obronę

| Pytanie | Katalog |
|---|---|
| Jak szybko wraca usługa po awarii ośrodka? | [`DR-01/`](DR-01/): 6 przebiegów; statystyki w [`DR-analiza/`](DR-analiza/) |
| Jak szybko cofamy uszkodzenie danych? | [`DR-02/`](DR-02/): 6 przebiegów |
| Czy przełączenie i odtworzenie działa po ostatnich poprawkach? | [`regresja/`](regresja/) |
| Czy zabezpieczenia działają? | [`SEC/`](SEC/): testy SEC, w tym [atak na prawdziwą kopię](SEC/2026-12-27T17-02-43Z-kopia-po-ataku/README.md); [`US-33/`](US-33/): przegląd konfiguracji i próby negatywne |
| Czy kopie da się odtworzyć? | [`RB-05/`](RB-05/): weryfikacja kopii i próbne odtworzenie |
| Czy środowisko wstaje od zera? | [`INT-02/`](INT-02/) |
| Jak dobry jest model AI? | [`US-52/`](US-52/): ocena końcowa; [`US-41/`](US-41/): trening i test z M4; [`US-39/`](US-39/): dane |
| Czy pokazy były przećwiczone? | [`M6/`](M6/), [`M7/`](M7/), wcześniejsze: [`M3/`](M3/), [`M4/`](M4/), [`M3-M4-M5/`](M3-M4-M5/) |

W [`M6/2026-12-27T11-57-12Z/`](M6/2026-12-27T11-57-12Z/) jest zapis konsoli z pełnej regresji przed audytem, a w
[`M6/2026-12-27T15-49-19Z/`](M6/2026-12-27T15-49-19Z/README.md) próba całego pokazu.

## Pozostałe

| Katalog | Co zawiera |
|---|---|
| [`RB-01/`](RB-01/), [`RB-02/`](RB-02/) | raporty skryptów `make failover` i `make restore` z pokazów |
| [`D-03/`](D-03/), [`D-13/`](D-13/) | usterki: zachowanie przed poprawką i po niej |
| [`przeglad-kodu/`](przeglad-kodu/) | przegląd kodu przed audytem: próby przed poprawkami i po nich |
| [`US-20-22/`](US-20-22/), [`US-38/`](US-38/) | budowa kopii zapasowych i scenariuszy awarii (grudzień) |
| [`poc/`](poc/) | dowód wykonalności PoC-1…3 z listopada |
