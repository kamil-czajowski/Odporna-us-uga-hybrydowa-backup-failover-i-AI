# PoC-3 — wczesne ostrzeganie na danych syntetycznych

Dowód wykonalności części AI systemu FENIKS (dokument 13, PoC-3): czy model uczony na telemetrii potrafi ostrzec o narastającej awarii ośrodka Edge **wcześniej** niż zwykłe alerty progowe, przy porównywalnej liczbie fałszywych alarmów.

Potok jest mały, powtarzalny i działa w całości na laptopie (CPU):

```text
generator przebiegów (S1, S2, S7) → etykiety z horyzontem H = 10 min → cechy okien 1/5/15 min
→ B0 (reguły progowe) i M1 (HistGradientBoosting) → ewaluacja na odłożonych przebiegach
```

Wyniki, parametry i odchylenia od planu: [`evidence/poc/PoC-3/wyniki.md`](../../evidence/poc/PoC-3/wyniki.md).

## Uruchomienie

Wymagany Python 3.12+ (PoC wykonano na 3.13). Z katalogu `poc/poc3-ai/`:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python run_poc3.py
```

Pełny przebieg trwa ok. 5 min na laptopie (Apple M4, CPU) — większość to przeszukiwanie siatki hiperparametrów. Wyniki trafiają do `evidence/poc/PoC-3/`:

| Plik | Zawartość |
|---|---|
| `metrics.json` | wszystkie metryki z przedziałami ufności, parametry, podział, wyniki per przebieg; sekcja `wyniki` jest deterministyczna, `meta` zawiera datę, wersje i czasy |
| `wyniki.md` | raport po polsku — generowany z tych samych liczb co `metrics.json` |
| `wykres-s1.png` | wykres na slajd: testowy przebieg S1, sygnały surowe, ryzyko M1, progi, pierwsze alerty B0 i M1, awaria |
| `run.log` | log konsoli |
| `SHA256SUMS` | sumy kontrolne (`shasum -a 256 -c SHA256SUMS`) |

Opcje: `--quick` — szybki test kodu (20 przebiegów, mała siatka, ziarno 7, wyniki do `_quick/`, ok. 30 s); `--seed N`; `--out KATALOG`.

## Jak to działa

| Etap | Co robi | Odniesienie |
|---|---|---|
| Generator (`poc3/generator.py`) | 100 przebiegów: 30 × S1 (przerwa tunelu WAN → WAL nie jest archiwizowany ani odbierany przez replikę → zapełnienie wolumenu WAL → awaria bazy), 30 × S2 (wyciek pamięci w losowym tempie → presja GC → zabicie procesu), 40 × normalne. Wszędzie losowe zdarzenia niegroźne S7: piki ruchu, kopia pełna (I/O), drgania łącza WAN lub Internet. Sondy Edge co 5 s, 13 metryk w krokach 15 s, braki próbek. | dok. 08, §3.2–3.3; nazwy metryk: dok. 07, §3 |
| Etykiety (`poc3/features.py`) | T_fail = pierwsza z ≥ 3 kolejnych nieudanych sond; y = 1 w [T_fail − 10 min, T_fail); okna od awarii do końca przebiegu maskowane | dok. 07, §5; dok. 08, §4 |
| Cechy (`poc3/features.py`) | 13 metryk × 7 statystyk (ostatnia wartość, średnia 1 min, maksimum i odchylenie 5 min, nachylenie 5 i 15 min, zmiana względem średniej 15 min) + czas do zapełnienia WAL, czas do limitu pamięci, p95 do wartości bazowej, odsetek braków — 95 cech | dok. 08, §5 |
| Podział (`poc3/methods.py`) | według przebiegów: 30% testu odłożone przed treningiem; GroupKFold (k = 5) na reszcie; early stopping też na osobnych przebiegach | dok. 08, §7 |
| B0 (`poc3/methods.py`) | p95 > 0,8 s (2 min) lub 5xx > 5% (2 min) lub wolne miejsce WAL < 10% lub pamięć > 90% limitu | dok. 08, §6 |
| M1 (`poc3/methods.py`) | `HistGradientBoostingClassifier`, zrównoważone wagi klas, early stopping, siatka 16 kombinacji, kalibracja izotoniczna; próg θ = maks. F1 na walidacji przy ≤ 2 fałszywych alarmach / 24 h | dok. 08, §6–7 |
| Ewaluacja (`poc3/evaluation.py`) | epizody alertów (`for: 1m` dla M1, łączenie przy przerwie < 2 min); czułość zdarzeniowa, mediana i 25. percentyl wyprzedzenia, fałszywe alarmy / 24 h, precyzja/czułość/F1/PR-AUC okien; 95% CI metodą bootstrap po przebiegach | dok. 08, §8 |
| Raport (`poc3/report.py`, `poc3/plot.py`) | `metrics.json`, `wyniki.md`, wykres, `SHA256SUMS` | dok. 09, §8; dok. 12, §7 |

Parametry są w jednym miejscu: `poc3/config.py`.

## Co PoC-3 dowodzi, a czego nie

**Dowodzi (wykonalność):**

- cały łańcuch części AI — od telemetrii nazwanej jak w dok. 07, przez etykiety i cechy z dok. 08, po metryki zdarzeniowe — da się zbudować i uruchomić od początku do końca w kilka minut na laptopie;
- podział według przebiegów, dobór progu wyłącznie na walidacji i ewaluacja zdarzeniowa działają w praktyce i dają liczby porównywalne z celami NFR-06;
- na danych z narastającymi prekursorami model może ostrzegać wcześniej niż progi — wynik porównania B0 i M1 jest w `wyniki.md`;
- ocena ryzyka trwa milisekundy (cel dok. 08: < 1 s).

**Nie dowodzi (jakość):**

- jakości na prawdziwych danych — generator sam koduje prekursory, których uczy się M1, a jego parametry nie są jeszcze dopasowane do przebiegów laboratoryjnych. To zadanie testu AI-01 (M4/M5);
- przewagi M1 nad prostą ekstrapolacją trendu B1 (`predict_linear`, AL-10) — nie była porównywana;
- skuteczności dla S3/S4 (degradacja łącza, przeciążenie bazy); awarie nagłe (S5) są z definicji nieprzewidywalne;
- stabilności wyników — próba testowa jest mała, dlatego raportujemy przedziały ufności.

## Powtarzalność

- Ziarno 42; każdy przebieg ma własne ziarno z `numpy.random.SeedSequence(42).spawn(...)`, więc wynik nie zależy od kolejności ani liczby wątków (sprawdzone: identyczne przewidywania przy 1, 2, 4 i 10 wątkach).
- Dwa uruchomienia dają identyczną sekcję `wyniki` w `metrics.json`; różnią się tylko `meta` (data, czasy).
- Wersje przypięte w `requirements.txt` (`pip freeze`, Python 3.13, macOS arm64). Na innej platformie pip może nie znaleźć identycznych kół — wtedy wyniki mogą się minimalnie różnić.
- Zbiór danych nie jest zapisywany — odtwarza się go z ziarna. `.gitignore` wyklucza `.venv/`, `__pycache__/` i `_quick/`.

## Struktura

```text
poc/poc3-ai/
├── README.md
├── requirements.txt
├── run_poc3.py          # punkt wejścia: 8 etapów, log, zapis dowodów
└── poc3/
    ├── config.py        # wszystkie parametry
    ├── generator.py     # syntetyczne przebiegi S1, S2, normalne + S7
    ├── features.py      # etykiety (T_fail z sond) i cechy okien
    ├── methods.py       # B0, M1, podział według przebiegów, walidacja, θ
    ├── evaluation.py    # epizody, metryki okien i zdarzeń, bootstrap
    ├── plot.py          # wykres na slajd
    └── report.py        # metrics.json, wyniki.md, SHA256SUMS
```
