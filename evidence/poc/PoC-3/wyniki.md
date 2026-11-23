# PoC-3 — wczesne ostrzeganie na danych syntetycznych: wyniki

> **Projekt:** FENIKS — temat 07 · **Uruchomienie:** 2026-11-23 13:18 CET · **Właściciel:** AI/Monitoring · **Kod:** `poc/poc3-ai/` · **Plan:** dok. 13 (PoC-3), dok. 08
>
> Plik wygenerowany automatycznie przez `run_poc3.py` z tych samych liczb co `metrics.json`.

## Wynik w skrócie

- **Potok działa od danych do metryk:** generacja 100 przebiegów → etykiety (H = 10 min) → 95 cech okien → B0 i M1 → ewaluacja na odłożonych przebiegach; całość w 262 s na CPU laptopa.
- **Kryterium sukcesu z dok. 13: SPEŁNIONE.** Mediana wyprzedzenia: M1 7,8 min, B0 1,6 min (różnica 6,2 min, 95% CI [5,1; 6,8 min]); fałszywe alarmy: M1 0,0, B0 0,0 na 24 h (M1 0, B0 0 w 14,8 h; 95% CI dla M1 do 6,0 na 24 h — próba testowa jest za mała, by potwierdzić limit ≤ 2 na 24 h).
- **To dowód wykonalności, nie dowód jakości.** Dane są syntetyczne, a generator sam zawiera prekursory (trend wolnego miejsca WAL, archiwizacji i pamięci), których uczy się M1. O jakości rozstrzygnie dopiero AI-01 na przebiegach laboratoryjnych (M4/M5).

## Wyniki na zbiorze testowym: B0 kontra M1

Zbiór testowy: 30 przebiegów (9 × S1, 9 × S2, 12 normalnych), odłożony przed treningiem i użyty jeden raz. W nawiasach 95% przedziały ufności: bootstrap po przebiegach (2000 losowań), a dla czułości zdarzeniowej i fałszywych alarmów — przedziały dokładne (¹).

| Metryka | B0 — progi | M1 — HistGradientBoosting | Cel (NFR-06) |
|---|---|---|---|
| Czułość zdarzeniowa (S1 + S2) | 1,00 (18/18) [0,81; 1,00]¹ | 1,00 (18/18) [0,81; 1,00]¹ | ≥ 0,8 |
| Mediana wyprzedzenia | 1,6 min [1,5; 2,4] | 7,8 min [6,9; 8,5] | ≥ 5 min i ≥ 2 min lepiej niż B0 |
| 25. percentyl wyprzedzenia | 1,4 min | 6,2 min | — |
| Fałszywe alarmy / 24 h | 0,0 (0 epizodów) [0,0; 6,0]¹ | 0,0 (0 epizodów) [0,0; 6,0]¹ | ≤ 2 |
| Precyzja (okna) | 1,00 [1,00; 1,00] | 0,90 [0,86; 0,96] | ≥ 0,7 |
| Czułość (okna) | 0,18 | 0,83 | — |
| F1 (okna) | 0,31 | 0,87 | — |
| PR-AUC (okna) | n/d | 0,92 [0,89; 0,95] | — |

¹ Przedział dokładny: Clopper–Pearson dla czułości zdarzeniowej, Poisson (Garwood) dla fałszywych alarmów. Bootstrap przy wyniku na brzegu (wszystkie awarie wykryte, zero alarmów) daje przedział zerowej szerokości, który nie oddaje niepewności; wartości bootstrap są w `metrics.json`.

Fałszywy alarm to epizod alertu, po którym w ciągu H nie nastąpiła awaria. Mianownik: czas okien z y = 0 we wszystkich przebiegach testowych (14,8 h, w tym 8,0 h przebiegów normalnych). Tylko przebiegi normalne: B0 0,0, M1 0,0 na 24 h. Przy tej próbie jeden fałszywy alarm to 1,6 na 24 h.

Wyprzedzenie liczymy od chwili odpalenia alertu (dok. 08: „czas od pierwszego alertu do awarii”). Alert, który odpalił przed oknem H i trwał do awarii, daje wyprzedzenie > H — tak było w 0/18 wykryciach B0 i 5/18 wykryciach M1. Analiza wrażliwości — mediana wyprzedzenia obcięta do H: B0 1,6 min, M1 7,8 min.

| Scenariusz | Metoda | Wykryte awarie | Mediana wyprzedzenia | 25. percentyl |
|---|---|---|---|---|
| S1 — zapełnienie wolumenu WAL | B0 | 9/9 | 1,6 min | 1,5 min |
| S1 — zapełnienie wolumenu WAL | M1 | 9/9 | 8,1 min | 5,9 min |
| S2 — wyciek pamięci | B0 | 9/9 | 1,7 min | 1,3 min |
| S2 — wyciek pamięci | M1 | 9/9 | 7,6 min | 7,1 min |

## Ocena względem kryteriów

| Kryterium | Wartość (M1 na teście) | Spełnione |
|---|---|---|
| dok. 13: potok działa od danych do metryk | uruchomienie bez błędów, wszystkie metryki policzone | **tak** |
| dok. 13: M1 daje większe wyprzedzenie niż B0 | mediana 7,8 min vs 1,6 min | **tak** |
| dok. 13: porównywalna liczba fałszywych alarmów (M1 ≤ max(B0; 2 na 24 h)) | 0,0 vs 0,0 na 24 h | **tak** |
| NFR-06: czułość zdarzeniowa ≥ 0,8 | 1,00 (95% CI 0,81–1,00) | **tak** |
| NFR-06: mediana wyprzedzenia ≥ 5 min | 7,8 min | **tak** |
| NFR-06: mediana wyprzedzenia o ≥ 2 min lepsza niż B0 | różnica 6,2 min | **tak** |
| NFR-06: ≤ 2 fałszywe alarmy na 24 h | 0,0 (95% CI 0,0–6,0) | **tak** |
| NFR-06: precyzja okien ≥ 0,7 | 0,90 | **tak** |

Cele NFR-06 sprawdzamy tu tylko informacyjnie — ich właściwa weryfikacja to AI-01…AI-03 na danych laboratoryjnych. „Porównywalną liczbę fałszywych alarmów” z dok. 13 operacjonalizujemy jako: M1 nie gorszy niż B0 albo w limicie NFR-06 (≤ 2 na 24 h).

**Fałszywe alarmy — ostrożnie.** Punktowo M1 mieści się w limicie, ale wynik 0 epizodów w 14,8 h daje 95% CI 0,0–6,0 na 24 h — ta próba limitu ≤ 2 na 24 h nie potwierdza. Przy zerze alarmów potwierdzenie wymaga ≥ 44 h ruchu bez zbliżającej się awarii — wskazówka dla testu AI-03, który zakłada 2 h. Na walidacji (dev, 32,3 h) M1 miał 2 epizody (1,5 na 24 h; próg θ dobrano na tych danych z tym limitem), B0 — 0 (0,0 na 24 h).

## Wykres na slajd

![Przebieg S1-16: wolne miejsce WAL, wiek archiwizacji i ryzyko M1 na tle alertów B0 i M1](wykres-s1.png)

Przebieg `S1-16` — wybrany regułą: spośród testowych przebiegów S1, w których alarmowały obie metody, ten o wyprzedzeniu M1 najbliższym medianie w tej grupie (przebieg typowy, nie najlepszy). Wyprzedzenie w tym przebiegu: M1 8,1 min, B0 1,6 min.

## Dane i podział

- **Przebiegi:** 100 syntetycznych (ziarno 42): 30 × S1 (przerwa tunelu WAN → zapełnienie wolumenu WAL), 30 × S2 (wyciek pamięci → zabicie procesu), 40 × normalne. We wszystkich losowe zdarzenia S7: drgania łącza Internet 36, drgania łącza WAN 43, kopia pełna (I/O) 89, pik ruchu 77.
- **Protokół (dok. 08, §3.3):** start scenariusza w losowej chwili między 10. a 25. minutą, degradacja 5–20 min do awarii, 3 min po awarii koniec przebiegu; przebiegi normalne 40 min. Przed każdym przebiegiem 15 min historii (rozgrzewka, nieoceniana).
- **Czas degradacji do T_fail:** S1 4,6–20,3 min (mediana 13,0), S2 5,3–18,7 min (mediana 12,7).
- **Etykiety (dok. 08, §4):** T_fail z sond co 5 s (≥ 3 kolejne nieudane); zgodność z logiem wstrzyknięć 0…0 s; przebiegi normalne z awarią wg sond: 0. Okna oceniane: 13683, z etykietą 1: 2400 (17,5%; dok. 08 zakłada 10–20%). Okna od T_fail do końca przebiegu są maskowane.
- **Podział według przebiegów:** test = 30 przebiegów (30% każdego scenariusza, wylosowane przed treningiem): N-05, N-06, N-08, N-17, N-19, N-21, N-22, N-26, N-29, N-33, N-38, N-40, S1-08, S1-09, S1-13, S1-14, S1-16, S1-18, S1-19, S1-22, S1-29, S2-03, S2-05, S2-07, S2-09, S2-10, S2-14, S2-16, S2-23, S2-26. Dev = 70 przebiegów: GroupKFold (k = 5) według przebiegów, warstwowany po scenariuszu; w każdym treningu 20% przebiegów uczących służy do early stopping. Okna jednego przebiegu nigdy nie trafiają do dwóch zbiorów.

## Parametry

| Parametr | Wartość |
|---|---|
| Horyzont H | 10 min; ryzyko i cechy co 15 s |
| Okna cech | 1, 5 i 15 min; 13 metryk × 7 statystyk (ostatnia wartość, średnia 1 min, maksimum i odchylenie 5 min, nachylenie 5 i 15 min, zmiana względem średniej 15 min) + 4 cechy pochodne (p95 do wartości bazowej, czas do zapełnienia WAL, czas do limitu pamięci — obcięte do 2 h, odsetek braków) |
| B0 | p95 > 0,8 s (2 min) lub 5xx > 5% (2 min) lub wolne miejsce WAL < 10% lub pamięć > 90% limitu |
| Epizod alertu | M1: ryzyko > θ przez ≥ 1 min (`for: 1m`); B0: czasy trwania reguł; łączenie przy przerwie < 2 min |
| M1 | `HistGradientBoostingClassifier`, `class_weight="balanced"`, early stopping (maks. 500 iteracji, 20 bez poprawy), kalibracja izotoniczna |
| Siatka M1 (16 kombinacji) | `learning_rate` ∈ {0.05, 0.1}, `max_depth` ∈ {3, 6}, `max_leaf_nodes` ∈ {15, 31}, `l2_regularization` ∈ {0.0, 1.0}; przy `max_depth=3` drzewo ma najwyżej 8 liści, więc `max_leaf_nodes` 15 i 31 dają ten sam model (pary kombinacji identyczne) |
| Wybrane hiperparametry | `learning_rate=0.05`, `max_depth=6`, `max_leaf_nodes=31`, `l2_regularization=1.0`; model końcowy: 66 iteracji |
| Próg θ | **0,49** — maks. F1 okien na walidacji przy ≤ 2 fałszywych alarmach / 24 h |
| Ziarno | 42 (generator, podziały, model, bootstrap) |

## Walidacja (zbiór dev, przewidywania out-of-fold)

PR-AUC out-of-fold najlepszej kombinacji: 0,852 (po kalibracji 0,846). Przy θ = 0,49: F1 okien 0,82, precyzja 0,93, czułość 0,74, fałszywe alarmy 1,5 na 24 h (2 epizody w 32,3 h), czułość zdarzeniowa 1,00, mediana wyprzedzenia 7,0 min. Ograniczenie ≤ 2 / 24 h spełnione. Próg ustalono przed testem i potem go nie zmieniano.

## Diagnostyka

- **Przyczyny fałszywych alarmów** (dopasowane do logu wstrzyknięć): test — B0: brak; M1: brak. Walidacja (dev) — B0: brak; M1: brak zdarzenia S7 (szum): 1, kopia pełna (I/O) + pik ruchu: 1.
- **B0 w S1 — reguła aktywna przy pierwszym trafnym alercie:** wolne miejsce WAL < 10%: 9.
- **B0 w S2 — reguła aktywna przy pierwszym trafnym alercie:** pamięć > 90% limitu: 9.
- **Ważność grup cech M1** (spadek PR-AUC na teście po permutacji wszystkich cech danej metryki, 5 powtórzeń): pamięć procesu 0,371; rozmiar WAL 0,182; wolne miejsce WAL 0,114; liczba żądań 0,009; błędy archiwizacji 0,007; p95 0,006. Model opiera się głównie na trendach pamięci i zajętości WAL — tych samych sygnałach, które ekstrapoluje B1 (`predict_linear`); dlatego porównanie z B1 w AI-01 jest konieczne.
- **Czas jednej oceny ryzyka** (cechy z 15 min historii + `predict_proba` + kalibracja, CPU): mediana 3,3 ms, 95. percentyl 5,7 ms (cel dok. 08: < 1 s). Cechy z samej 15-minutowej historii są identyczne jak w potoku: **tak**.

## Odchylenia od dokumentu 08 i uzasadnienie

| # | Dok. 08 | PoC-3 | Dlaczego |
|---|---|---|---|
| 1 | Dane laboratoryjne + syntetyczne (≥ 500 przebiegów); test na przebiegach laboratoryjnych | 100 przebiegów syntetycznych; test na odłożonych przebiegach syntetycznych | zakres PoC z dok. 13; laboratorium powstaje od Sprintu 1 |
| 2 | Scenariusze S1–S7 | S1, S2 i zdarzenia S7 | zakres PoC z dok. 13 |
| 3 | Metody B0, B1, M1, M2 | B0 i M1 | zakres PoC z dok. 13; B1 i M2 w AI-01 (M4) |
| 4 | Test leave-one-scenario-out i test różnicy symulacja–rzeczywistość | nie wykonano | wymagają więcej scenariuszy i danych laboratoryjnych |
| 5 | Eksport z Prometheusa (sondy i metryki co 5 s, `query_range` z krokiem 15 s) | metryki generowane od razu w krokach 15 s; sondy co 5 s tylko do wyznaczenia T_fail; nazwy metryk exporterów robocze | brak środowiska; dok. 07 potwierdza nazwy przy przypinaniu wersji (M4) |
| 6 | — | 15 min historii przed startem przebiegu, nieoceniane | okna 15 min pełne od t = 0 — predyktor w działaniu zawsze ma historię |
| 7 | ok. 70 cech | 95 cech: 13 metryk × 7 statystyk + 4 pochodne; wartość bazowa p95 = mediana z 15 min | pełny zestaw statystyk z dok. 08 dla każdej metryki; w przebiegu brak dłuższej historii na bazę |
| 8 | GroupKFold (k = 5) | GroupKFold (k = 5) według przebiegów, warstwowany po scenariuszu | każdy fałd ma S1, S2 i przebiegi normalne |
| 9 | Early stopping (domyślnie: losowe 10% wierszy) | early stopping na 20% przebiegów uczących (`X_val`) | losowe wiersze z tych samych przebiegów to wyciek informacji (dok. 08, §7) |
| 10 | Kalibracja izotoniczna na walidacji; kryterium doboru hiperparametrów nieokreślone | izotoniczna na przewidywaniach out-of-fold, potem trening na całym dev; wybór hiperparametrów wg PR-AUC OOF | jak `CalibratedClassifierCV(ensemble=False)`; PR-AUC właściwe przy niezrównoważonych klasach |
| 11 | Fałszywe alarmy na 24 h ruchu normalnego | mianownik: czas okien z y = 0 we wszystkich przebiegach testowych; dodatkowo wariant tylko normalnych | fałszywy alarm może też paść przed oknem H w przebiegu z awarią — liczymy go uczciwie |
| 12 | Wyprzedzenie od pierwszego alertu | od chwili odpalenia alertu (po `for`), tylko z wykrytych awarii | tak działa AL-11; nie wykryta awaria obniża czułość, nie medianę |
| 13 | Metryki okien przy progu θ | M1: p > θ (bez `for`); B0: stan alertu B0 z czasami trwania reguł | B0 nie ma progu ciągłego; zdarzeniowo obie metody przez te same epizody |
| 14 | Bootstrap po przebiegach | losowanie przebiegów w obrębie scenariusza, sparowane dla B0 i M1; dla czułości zdarzeniowej i fałszywych alarmów dodatkowo przedziały dokładne (Clopper–Pearson, Poisson) | stała liczba S1/S2/normalnych w próbie; bootstrap przy 18/18 wykryciach i 0 alarmach daje przedział zerowej szerokości |

## Ograniczenia — czego PoC-3 nie dowodzi

- **Dane syntetyczne:** generator sam koduje prekursory, których uczy się M1 (zapełnianie WAL w S1 jest prawie liniowe, wyciek pamięci w S2 monotoniczny). Wynik M1 jest więc raczej górnym oszacowaniem — w laboratorium sygnały będą mniej regularne.
- **Brak porównania z B1:** dla S1 i S2 prosta ekstrapolacja trendu (`predict_linear`, AL-10) może dać wyprzedzenie zbliżone do M1. Przewagę ML nad B1 trzeba wykazać w AI-01 — PoC-3 tego nie robi.
- **Parametry generatora dobrane z góry** (zakresy z dok. 08 i rozsądne założenia), a nie dopasowane do przebiegów laboratoryjnych, jak przewiduje dok. 08, §3.1.
- **Tylko dwa typy awarii.** S3/S4 (łącze, przeciążenie bazy) nie mają jednego „licznika” jak wolne miejsce czy pamięć i mogą być trudniejsze; awarie nagłe (S5) są z definicji nieprzewidywalne.
- **Wynik zależy od definicji etykiety** (3 nieudane sondy, H = 10 min) i od reguły epizodów — parametry są jawne i stałe.
- **Czas inferencji** zmierzono w jednym procesie, bez pobierania szeregów z Prometheusa.
- **Mała próba testowa:** 18 awarii i 14,8 h bez zbliżającej się awarii — jeden fałszywy alarm zmienia wynik o 1,6 na 24 h, a czułość 18/18 ma dolną granicę 95% CI 0,81.
- **Fałszywe alarmy B0 zależą od generatora:** B0 miał 0 epizodów fałszywych alarmów w 47,0 h (test + walidacja), bo piki ruchu w generatorze rzadko utrzymują p95 > 0,8 s przez 2 min. W laboratorium ta liczba może być inna — porównanie fałszywych alarmów B0 i M1 jest tu mało rozstrzygające.

## Przebieg prac

- Parametry generatora, cech, metod i ewaluacji ustalono przed treningiem jakiegokolwiek modelu, na podstawie dok. 07, 08 i 13.
- Przed pierwszym uruchomieniem sprawdzono wyłącznie dane (zakresy sygnałów, czasy degradacji, odsetek etykiet, brak awarii w przebiegach normalnych) i poprawiono jedną niespójność generatora: wiek archiwizacji zerował się mimo nieudanych prób archiwizacji przy drganiach WAN. Wyników B0 i M1 wtedy nie oglądano.
- Kod testowano trybem `--quick` (20 przebiegów, inne ziarno: 7), który nie używa danych z ziarna 42.
- Hiperparametry i próg θ wybrano wyłącznie na walidacji (dev); zbiór testowy posłużył tylko do końcowej ewaluacji i diagnostyki.
- Pierwsze pełne uruchomienie z ziarnem 42 dało wynik z tego raportu. Po nim zmieniono wyłącznie raportowanie: dodano dokładne przedziały ufności dla czułości zdarzeniowej i fałszywych alarmów (bootstrap dawał przedziały zerowej szerokości przy 18/18 wykryciach i 0 alarmach), przyczyny fałszywych alarmów na walidacji, uwagę o identycznych parach kombinacji siatki i poprawki tekstu. Generator, cechy, model, próg θ i wartości metryk się nie zmieniły.
- Pliki w tym katalogu pochodzą z uruchomienia w świeżym środowisku (nowy `.venv` z `requirements.txt`). Metryki są identyczne jak w pierwszym uruchomieniu, a kolejne uruchomienia dały identyczną sekcję `wyniki` w `metrics.json` (poza tą listą) i identyczny bajtowo wykres.

## Środowisko i odtworzenie

- Python 3.13.12 (Darwin 27.0.0 arm64); numpy 2.5.5, scipy 1.18.1, scikit-learn 1.9.1, matplotlib 3.11.2.
- Czas wykonania: 262 s. Wyniki są deterministyczne (ziarno 42): ponowne uruchomienie daje identyczną sekcję `wyniki` w `metrics.json`.
- Odtworzenie (z katalogu `poc/poc3-ai/`):

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python run_poc3.py
```

## Pliki dowodowe

| Plik | Zawartość |
|---|---|
| `metrics.json` | wszystkie metryki, przedziały ufności, parametry, podział, wyniki per przebieg (sekcja `wyniki` deterministyczna; `meta` — data, wersje, czasy) |
| `wyniki.md` | ten raport |
| `wykres-s1.png` | wykres na slajd |
| `run.log` | log konsoli z uruchomienia |
| `SHA256SUMS` | sumy kontrolne powyższych plików (`shasum -a 256 -c SHA256SUMS`) |
