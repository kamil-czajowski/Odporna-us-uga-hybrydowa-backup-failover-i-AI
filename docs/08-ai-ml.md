# 08. AI/ML — wczesne ostrzeganie o awarii

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.2 · **Data:** 08.12.2026 · **Właściciel:** AI/Monitoring · **Status:** do przeglądu M2; scenariusze z rozdziału 3.2 zaimplementowane (US-38); wyniki: M4/M5

> **Zakres po M2:** priorytety elementów opisanych w tym dokumencie określa [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2) (zaakceptowana przez zespół 07.12.2026). Elementy Won't nie będą realizowane — tutaj: metody B1 i M2, scenariusze S2–S4. Elementy Should powstaną dopiero po Must — tutaj: test fałszywych alarmów AI-03. Opis zaktualizujemy razem z implementacją obszaru, najpóźniej przed M5.

## 1. Problem i uzasadnienie

Alerty progowe reagują, gdy jest już źle: p95 przekroczył 0,8 s albo usługa przestała odpowiadać. Wiele awarii narasta jednak minutami — zapełnia się dysk, rośnie pamięć procesu, pogarsza się łącze. Katalog tematu 07 wymaga **wczesnego ostrzegania o pogarszających się metrykach dostępności**. Kilka minut wyprzedzenia pozwala:

- wykonać **przełączenie planowe** (RB-01P) zamiast awaryjnego — z RPO = 0 i krótszą niedostępnością;
- usunąć przyczynę (zwolnić miejsce, zrestartować proces, przełączyć łącze), zanim klienci cokolwiek zauważą.

## 2. Sformułowanie zadania

**Klasyfikacja binarna z horyzontem:** dla chwili *t* oblicz prawdopodobieństwo, że w ciągu najbliższych **H = 10 min** ośrodek Edge stanie się niedostępny. Wynik to ryzyko *p(t)* ∈ [0, 1], liczone co 15 s.

Dlaczego tak:

- wynik ma bezpośrednie przełożenie na decyzję operatora (czy robić przełączenie planowe);
- horyzont 10 min jest dłuższy niż czas przełączenia planowego (≤ 60 s) i wystarcza na reakcję człowieka;
- etykiety da się wyznaczyć automatycznie z danych sond, bez ręcznego oznaczania.

## 3. Dane

### 3.1 Źródła

1. **Dane pomiarowe z laboratorium** — przebiegi z kontrolowanymi awariami, metryki z Prometheusa (interwał 5 s), eksport przez API `query_range` z krokiem 15 s.
2. **Dane syntetyczne** — generator szeregów czasowych w Pythonie (ustalone ziarno), którego parametry (tempo degradacji, poziom szumu, wzorzec ruchu) dopasowujemy do przebiegów laboratoryjnych. Rozszerza zbiór uczący o setki przebiegów.

Wszystkie dane są syntetyczne lub pochodzą z laboratorium — nie zawierają danych osobowych.

### 3.2 Scenariusze

| ID | Scenariusz | Sposób wywołania | Typ | Prekursory w metrykach | Wykorzystanie |
|---|---|---|---|---|---|
| S1 | Przerwa tunelu WAN → narastanie WAL w Edge → zapełnienie wolumenu WAL → awaria bazy | Toxiproxy odcina proxy `dr-s3` i `edge-pg`; archiwizacja zawodzi | narastająca | błędy i wiek archiwizacji, rozmiar WAL, spadek wolnego miejsca, opóźnienie replikacji | AI (przykłady pozytywne), DR-04 |
| S2 (Won't) | Wyciek pamięci w aplikacji Edge → spowolnienie → zabicie procesu przez limit pamięci | laboratoryjny endpoint aplikacji alokuje pamięć w losowym tempie | narastająca | wzrost pamięci procesu, p95, błędy 5xx | AI |
| S3 (Won't) | Degradacja łącza Internet → Edge | Toxiproxy `edge-api`: rosnące opóźnienie i zrywanie połączeń | narastająca | czas sond, p95, przekroczenia czasu | AI |
| S4 (Won't) | Przeciążenie bazy Edge | `loadgen` zwiększa ruch, równoległe długie transakcje blokujące | narastająca | liczba połączeń, p95, błędy | AI |
| S5 | Nagła awaria ośrodka („zanik zasilania”) | `docker kill` na `app-primary` i `db-primary` | nagła | brak — z definicji nieprzewidywalna | DR-01; kontrola: model nie powinien jej „przewidywać” |
| S6 | Uszkodzenie logiczne danych (symulacja ransomware lub błędu operatora) | skrypt z kontem administracyjnym nadpisuje i usuwa część zamówień | nagła, logiczna | brak w metrykach dostępności | DR-02 |
| S7 | Zdarzenia niegroźne | krótkie piki ruchu, kopia pełna (I/O), chwilowe drgania łącza, które same ustępują | brak awarii | podobne do prekursorów, ale bez awarii | AI (przykłady negatywne — odporność na fałszywe alarmy) |

**Stan implementacji (08.12.2026, US-38).** Scenariusze S1, S5, S6 i S7 uruchamia `python3 chaos/chaos.py <S1|S5|S6|S7>` (docelowo `make chaos S=S1`, US-19); każdy przebieg zapisuje log wstrzyknięć w JSON Lines (schemat `feniks-chaos/1`: czas UTC z milisekundami, przebieg, scenariusz, typ zdarzenia, ziarno, cele, parametry, wynik). Plan przebiegu (czasy i parametry zdarzeń, czas degradacji S1, odsetki S6) zależy wyłącznie od ziarna. Opis, parametry, schemat logu i polecenia przywracania: [`chaos/README.md`](../chaos/README.md); przebiegi na żywym laboratorium: [`evidence/US-38/`](../evidence/US-38/). Stan na stosie z archiwizacją WAL i kopiami (US-20, US-22):

- S1 doprowadza do awarii na wolumenie WAL tmpfs 192 MiB z nakładki `chaos/compose.s1.yml` (bez niej skrypt odmawia — zapełnienie dysku Dockera dotknęłoby wszystkich kontenerów); po odcięciu łącza WAL zatrzymują slot `dr_slot` i nieudana archiwizacja, a próbki co 5 s (`obserwacje.jsonl`) zapisują wolumen WAL, slot i błędy archiwizacji;
- ruch zapisu w S1 i piki S7 tworzy generator WAL w bazie `postgres` (schemat `feniks_chaos`) — w przebiegach AI ruch normalny dostarczy `loadgen`;
- S7 wykonuje kopię pełną pgBackRest w `backup-scheduler`; S5 zapisuje `app-primary` jako pominięty do czasu US-10/US-11;
- S6 zapisuje cel PITR (`t_target`, xid, LSN) dla RB-02; bez archiwizacji WAL i kopii odmawia, chyba że operator świadomie doda `--bez-pitr`;
- przebiegi z 08.12.2026: S1 na świeżym środowisku zakończył się PANIC (ENOSPC) 300,7 s po odcięciu łącza bez archiwizacji i 308,9 s z archiwizacją, przy planie 315,5 s. Na bazie po wcześniejszych scenariuszach i awarii S5 — po 235,2 s, bo tuż po punkcie kontrolnym WAL przybywał szybciej, niż zapisywał generator. Dlatego S1 do awarii uruchamiamy na świeżym środowisku, a czas awarii bierzemy z pomiaru, nie z planu. Wolne miejsce WAL spadło poniżej 10% 23–60 s przed awarią, a `safe_wal_size` slotu wynosił do końca ok. 1,8–1,9 GiB. Cecha „wolne miejsce na wolumenie WAL” (rozdział 5) musi więc pochodzić z systemu plików, a nie z metryk slotu.

### 3.3 Protokół przebiegu laboratoryjnego

1. Świeże środowisko i dane (`make reset`, ziarno zależne od numeru przebiegu).
2. 10 min ruchu normalnego (profil z testu PERF-01) z losowymi zdarzeniami S7.
3. Start scenariusza w losowej chwili między 10. a 25. minutą; parametry (tempo wycieku, tempo zapełniania, przyrost opóźnienia) losowane z zadanych zakresów; degradacja trwa 5–20 min aż do awarii.
4. 3 min po awarii, koniec przebiegu, zapis logu wstrzyknięć i eksport metryk.

Przebiegi normalne trwają 40 min i zawierają wyłącznie zdarzenia S7. Całość automatyzuje `make ai-collect RUNS=24` (ok. 16 h pracy laboratorium, rozłożone na kilka nocy na maszynie, która nie przechodzi w uśpienie).

| Zbiór | Liczba przebiegów (cel) |
|---|---|
| Laboratorium: S1 / S2 / S3 / S4 | 5 / 5 / 4 / 4 |
| Laboratorium: normalne z S7 | 6 |
| Syntetyczne | ≥ 500 |

**Stan na M4 (11.12.2026, US-39) — kampania skrócona i bez generatora.** Na wstępną tabelę M4 zebraliśmy w jeden dzień przebiegi laboratoryjne S1 i S7 skryptem [`ai/lab/campaign.sh`](../ai/lab/campaign.sh) (`make ai-collect`). Przed każdym przebiegiem skrypt usuwa kontenery i wolumeny ośrodków i uruchamia `make up` z nakładką S1, więc każdy przebieg startuje na świeżej bazie. Monitoring działa bez przerwy. Odstępstwa od protokołu powyżej:

- **S1:** 15 min ruchu normalnego przed odcięciem łącza (w pierwszym przebiegu 5 min), czas od odcięcia do awarii z planu scenariusza 5–12 min zamiast 5–20 min, 2 min po awarii. Przy fazie normalnej 5 min okien bez zbliżającej się awarii było za mało (ok. 4 min na przebieg, ~70% okien z etykietą 1), dlatego kampanię przerwaliśmy po pierwszym przebiegu i uruchomiliśmy ponownie z dłuższą fazą normalną.
- **S7:** 15 min samych zdarzeń niegroźnych (piki zapisu, kopia pełna, drgania łącza) zamiast 40 min.
- **Ruch** w przebiegach tworzy generator ze scenariusza (ok. 1 żądanie/s i zapis WAL), nie `loadgen` z profilem PERF-01.
- **Bez danych syntetycznych.** W PoC-3 model uczył się na generatorze. Pomiar na żywym stosie pokazał, że sygnał „opóźnienie replikacji” zachowuje się inaczej niż w generatorze: przy przerwie łącza `pg_replication_lag_seconds` w DR wynosi 0, bo replika nic nie odbiera. W modelu zastąpiliśmy go zaległością slotu `dr_slot` w bajtach (rozdział 5). Generator trzeba dopasować do tych pomiarów, zanim rozszerzy zbiór — przenosimy to razem z testem symulacja–rzeczywistość do M5.

Eksport (`make ai-export`) zapisuje dla każdego przebiegu plik `dane.json` (schemat `feniks-ai-dane/1`): sondę Edge co 5 s i sygnały modelu co 15 s (w eksporcie z 11.12.2026 — 13, w tym `req_rate`, którego model M4 nie używa) od zdarzenia `start` do `koniec` z logu wstrzyknięć. Zapytania PromQL są w [`ai/feniks_ai/signals.py`](../ai/feniks_ai/signals.py), wspólne dla eksportu i predyktora. Zbiór z sumami SHA-256: [`evidence/US-39/`](../evidence/US-39/).

## 4. Etykietowanie

- Moment awarii *T_fail* wyznaczamy z sond (definicja w [dokumencie 07](07-monitoring.md): ≥ 3 kolejne nieudane sondy Edge).
- *y(t) = 1*, gdy *t* ∈ [*T_fail* − H, *T_fail*); *y(t) = 0* w pozostałych chwilach.
- Okna w trakcie awarii i powrotu do normy są **maskowane** (pomijane w treningu i ewaluacji) — wtedy działają alerty reaktywne, a predykcja nie ma sensu.
- Okien z etykietą 1 jest ok. 10–20% — klasy są niezrównoważone, co uwzględniamy w treningu i metrykach.

## 5. Cechy

Rozdzielczość 15 s; okna 1, 5 i 15 min; wyłącznie ośrodek Edge.

| Grupa | Metryki źródłowe | Cechy |
|---|---|---|
| Dostępność | czas sondy Edge, odsetek udanych sond | ostatnia wartość, średnia, maksimum, odchylenie, nachylenie (regresja liniowa w oknie), zmiana względem średniej 15-min |
| Aplikacja | p95 czasu odpowiedzi, odsetek 5xx, liczba żądań, pamięć procesu, CPU | jak wyżej + stosunek p95 do wartości bazowej |
| Baza | liczba połączeń, opóźnienie replikacji, wiek archiwizacji, przyrost błędów archiwizacji, rozmiar WAL | jak wyżej |
| Zasoby | wolne miejsce na wolumenie WAL | jak wyżej + szacowany czas do zapełnienia = wolne / max(−nachylenie, ε), obcięty do 2 h |
| Pamięć procesu | pamięć vs limit kontenera | szacowany czas do przekroczenia limitu |
| Jakość danych | brakujące próbki w oknie | odsetek braków (w czasie degradacji eksporter potrafi nie odpowiadać — to też sygnał) |

Łącznie ok. 70 cech (model M4: 88 cech z 12 sygnałów — 7 statystyk na sygnał i 4 cechy pochodne; zapytania w `ai/feniks_ai/signals.py`). Braki pozostają jako NaN — HistGradientBoosting obsługuje je natywnie. Normalizacja nie jest potrzebna (modele drzewiaste).

## 6. Metody

| ID | Metoda | Opis | Rola |
|---|---|---|---|
| B0 | Reguły progowe | alarm, gdy p95 > 0,8 s (2 min) **lub** 5xx > 5% (2 min) **lub** wolne miejsce WAL < 10% **lub** pamięć > 90% limitu — odpowiada typowym alertom AL-12/AL-13 | prosta metoda bazowa wymagana przez standard |
| B1 (Won't) | Ekstrapolacja trendu | `predict_linear` na wolnym miejscu i pamięci (osiągnięcie limitu w ciągu 30 min) + opóźnienie replikacji rosnące nieprzerwanie przez 5 min — odpowiada AL-10 | „mądra” metoda bez ML |
| M1 | **HistGradientBoostingClassifier** (scikit-learn) | wagi klas zrównoważone, early stopping, kalibracja prawdopodobieństw (izotoniczna, na walidacji); przeszukiwanie learning_rate, max_depth, max_leaf_nodes, l2_regularization | **model główny** |
| M2 (Won't) | IsolationForest | uczony wyłącznie na oknach normalnych, bez etykiet; wynik anomalii z progiem | pokazuje, ile daje nadzór względem samej detekcji anomalii |

**Dlaczego M1:**

- dane są tabelaryczne, a zbiór mały — boosting drzew to sprawdzony wybór dla takich danych;
- uczy się nieliniowych zależności i interakcji (np. „rośnie opóźnienie replikacji **i** spada wolne miejsce”), których nie wyrażą pojedyncze progi;
- natywnie obsługuje braki danych, które pojawiają się właśnie w czasie degradacji;
- trenuje się w sekundy na CPU, inferencja trwa milisekundy;
- daje się wyjaśnić: ważność cech metodą permutacyjną dla całego modelu, a w alercie — cechy o największym odchyleniu od profilu normalnego.

**Dlaczego nie inaczej:**

- sieci rekurencyjne i transformery (LSTM itp.) potrzebują znacznie więcej danych, są trudniejsze do uzasadnienia i wyjaśnienia na obronie — zostawiamy je jako możliwy dalszy krok;
- sama detekcja anomalii (M2) nie odróżnia nietypowego, ale niegroźnego zdarzenia (S7) od zapowiedzi awarii — sprawdzamy to empirycznie, porównując M2 z M1.

## 7. Podział danych i walidacja

- **Jednostką podziału jest cały przebieg**, nie pojedyncze okno. Sąsiednie okna są silnie skorelowane — losowy podział okien zawyżyłby wyniki przez wyciek informacji.
- **Zbiór testowy:** ok. 30% przebiegów laboratoryjnych (co najmniej jeden z każdego scenariusza S1–S4 oraz dwa normalne), odłożony przed jakimkolwiek treningiem i użyty jeden raz.
- **Trening:** dane syntetyczne + pozostałe przebiegi laboratoryjne. **Walidacja:** GroupKFold (k = 5) według przebiegów — dobór hiperparametrów i progu θ.
- **Próg θ:** maksymalizuje F1 na walidacji przy ograniczeniu ≤ 2 fałszywych alarmów na 24 h; jest ustalany przed testem i potem się go nie zmienia.
- **Test uogólnienia:** leave-one-scenario-out — np. trening bez S3 i test na S3. Sprawdzamy, czy model rozpoznaje typ awarii, którego nie widział.
- **Test różnicy symulacja–rzeczywistość:** porównanie wyników modelu uczonego tylko na danych syntetycznych z modelem uczonym na danych mieszanych, oba na tych samych przebiegach testowych z laboratorium.

## 8. Metryki i kryteria sukcesu

**Poziom okien:** precyzja, czułość, F1 przy progu θ oraz PR-AUC (przy niezrównoważonych klasach bardziej miarodajna niż ROC-AUC).

**Poziom zdarzeń — najważniejszy dla operatora:**

- **czułość zdarzeniowa** — odsetek awarii poprzedzonych alertem w oknie H;
- **wyprzedzenie** — czas od pierwszego alertu do awarii (mediana i 25. percentyl);
- **fałszywe alarmy na 24 h ruchu normalnego** — epizody alertu, po których w ciągu H nie nastąpiła awaria.

Epizod alertu to ciąg okien powyżej θ z regułą „co najmniej 1 min” (jak `for: 1m` w regule AL-11), łączony, gdy przerwa jest krótsza niż 2 min. Niepewność podajemy jako 95-procentowe przedziały ufności metodą bootstrap po przebiegach. Mierzymy też czas inferencji (cel < 1 s na ocenę, CPU).

| Kryterium (NFR-06) | Cel |
|---|---|
| Czułość zdarzeniowa dla awarii narastających (S1–S4) | ≥ 0,8 |
| Mediana wyprzedzenia | ≥ 5 min oraz o ≥ 2 min lepsza niż B0 |
| Fałszywe alarmy | ≤ 2 na 24 h ruchu normalnego |
| Precyzja na poziomie okien | ≥ 0,7 |

Jeśli model nie osiągnie celów, raportujemy to uczciwie wraz z analizą przyczyn (np. które scenariusze zawodzą, czy problemem są dane czy cechy) — wynik negatywny z rzetelną ewaluacją też jest wynikiem.

## 9. Integracja z monitoringiem

```mermaid
flowchart TB
    A["Przebiegi laboratoryjne<br/>normalne, S1–S4, S7"] --> C["Eksport z Prometheusa, krok 15 s"]
    B["Generator syntetyczny<br/>ustalone ziarno"] --> D
    C --> D["Etykietowanie: awaria w ciągu 10 min"]
    D --> E["Cechy okien 1, 5 i 15 min"]
    E --> F["Podział według przebiegów<br/>GroupKFold + odłożony test"]
    F --> G["Trening B0, B1, M1, M2"]
    G --> H["Ewaluacja na odłożonych<br/>przebiegach laboratoryjnych"]
    H --> I["Model + karta modelu<br/>wersja, SHA-256"]
    I --> J["ai-predictor: ryzyko co 15 s"]
    J --> K["Prometheus: alert predykcyjny AL-11"]
```

- `ai-predictor` co 15 s pobiera z Prometheusa ostatnie 15 min potrzebnych szeregów, liczy cechy, wywołuje `predict_proba` i wystawia metrykę `feniks_failure_risk{site="edge"}`.
- Model jest ładowany z pliku i weryfikowany sumą SHA-256 zapisaną w karcie modelu; wersja trafia do metryki `feniks_model_info{version}`.
- Alert AL-11 (`feniks_failure_risk > θ` przez 1 min) trafia przez Alertmanager do operatora. Treść zawiera poziom ryzyka, trzy cechy najbardziej odbiegające od profilu normalnego (jako wskazówkę diagnostyczną) i sugerowaną reakcję (RB-01P).
- **Alert jest doradczy** — o przełączeniu decyduje człowiek. Automatyczna reakcja jest rozszerzeniem (US-28) i wymaga potwierdzenia.
- Gdy predyktor nie działa, odpala AL-16, a alerty reaktywne działają niezależnie od AI.

**Stan implementacji (11.12.2026, US-42).** Usługa [`ai/predictor/app.py`](../ai/predictor/app.py) działa w profilu Compose `ai` (sieć `net-mgmt`, użytkownik 10001, limit 384 MiB) i wystawia na `:8000/metrics`: `feniks_failure_risk{site="edge"}`, `feniks_failure_risk_threshold{site="edge"}` (θ z karty modelu), `feniks_predictor_last_run_timestamp_seconds`, `feniks_model_info{version,sha256}`, histogram czasu oceny i licznik błędów. Różnice względem opisu powyżej:

- AL-11 porównuje ryzyko z metryką progu, a nie ze stałą w regule — po ponownym treningu reguła się nie zmienia;
- alert trafia na razie do Grafany (D1) i Prometheusa; Alertmanager z Mailpit to Should (US-67);
- treść alertu odsyła do paneli D1; wskazanie cech najbardziej odbiegających od normy przenosimy do M5;
- przy niezgodnej sumie SHA-256 predyktor kończy pracę, zanim wczyta plik; kończy ją też, gdy model uczono na innych cechach lub zapytaniach niż w kodzie predyktora.

## 10. Wyniki

Tabela zostanie uzupełniona po ewaluacji (wersja wstępna — M4, końcowa — M5).

**Wyniki wstępne z dowodu wykonalności (PoC-3, 23.11.2026) — tylko dane syntetyczne, tylko B0 i M1, nie wpisujemy ich do tabeli:** mediana wyprzedzenia M1 7,8 min wobec 1,6 min dla B0, czułość zdarzeniowa obu metod 18/18, 0 fałszywych alarmów w 14,8 h ruchu testowego. Szczegóły, ograniczenia i 14 odstępstw od tego dokumentu: [dokument 13, rozdział 5](13-dowod-wykonalnosci.md) i [`evidence/poc/PoC-3/wyniki.md`](../evidence/poc/PoC-3/wyniki.md).

**Wyniki wstępne M4 (11.12.2026) — dane laboratoryjne, test na 3 odłożonych przebiegach (2 × S1, 1 × S7).** Model `lab-20261211.1558`, θ = 0,61; karta: [`ai/model/model-card.json`](../ai/model/model-card.json); dowody: [`evidence/US-41/2026-12-11T15-58Z/`](../evidence/US-41/2026-12-11T15-58Z/); dane: [`evidence/US-39/2026-12-11-kampania/`](../evidence/US-39/2026-12-11-kampania/).

| Metoda | PR-AUC | Precyzja | Czułość (okna) | Czułość zdarzeniowa | Mediana wyprzedzenia | Fałszywe alarmy / 24 h |
|---|---|---|---|---|---|---|
| B0 — progi | n/d | 1,00 (8/8) | 0,10 (8/80) | 2/2 (95% CI 0,16–1,00) | 0,9 min (50 i 60 s) | 0 w 0,62 h (95% CI 0–142) |
| M1 — HistGradientBoosting | 0,75 | 1,00 (45/45) | 0,56 (45/80) | 2/2 (95% CI 0,16–1,00) | **4,7 min** (230 i 330 s) | 0 w 0,62 h (95% CI 0–142) |

Kryteria NFR-06 dla M1: czułość zdarzeniowa ≥ 0,8 — spełnione (2/2); mediana wyprzedzenia ≥ 5 min — **niespełnione** (4,7 min); przewaga nad B0 ≥ 2 min — spełnione (3,75 min); fałszywe alarmy ≤ 2 / 24 h — 0 zaobserwowanych, ale 0,62 h ruchu nie wystarcza do potwierdzenia (rozdział 8); precyzja okien ≥ 0,7 — spełnione (1,00). Czas jednej oceny: 5 ms (CPU). Na walidacji (GroupKFold, 6 przebiegów) M1 wykrył 3 z 4 awarii przy θ = 0,61.

Jak to czytać:

- **M1 wykrywa prekursor, a nie zgaduje chwili awarii.** Ryzyko przekracza θ w ciągu 15–30 s po odcięciu łącza, a AL-11 odpala po `for: 1m`, czyli 75–90 s po odcięciu. B0 reaguje dopiero na objaw tuż przed awarią — w obu przebiegach testowych zadziałała wyłącznie reguła „wolne miejsce WAL < 10%”.
- **Na czym opiera się model.** Permutacja całych grup cech (wszystkie cechy jednego sygnału naraz) na przebiegach testowych nie obniża PR-AUC o więcej niż 0,02 dla żadnej grupy — informację niosą jednocześnie zaległość slotu `dr_slot`, p95 i sygnały WAL ([`waznosc-grup-sygnalow.txt`](../evidence/US-41/2026-12-11T15-58Z/waznosc-grup-sygnalow.txt)).
- **Wyprzedzenie ogranicza scenariusz, nie model.** Od odcięcia łącza do PANIC mija 5–7 min (294–534 s w kampanii), więc przy reakcji po ok. 75 s maksymalne wyprzedzenie to ok. 4–6 min. Cel 5 min wymaga dłuższych degradacji (plan dokumentu: 5–20 min) — w M5.
- **Czułość okien 0,56** wynika z definicji etykiety: przy degradacji krótszej niż H część okien y = 1 przypada przed odcięciem łącza, kiedy nic jeszcze nie wskazuje awarii.
- **Próba jest bardzo mała** (2 awarie testowe, 0,6 h ruchu bez awarii) — przedziały ufności są szerokie. To wynik wstępny M4, nie ocena jakości modelu.

Zmiany w metodzie względem rozdziałów 4–7, wprowadzone przed ostatecznym treningiem:

- **bez sygnału „liczba żądań”** (`req_rate`) — w przebiegach nie ma ruchu użytkowników, więc metryka liczyła tylko kontrole zdrowia, a ich tempo zmieniało się w chwili odcięcia łącza. Pierwszy model końcowy oparł się niemal wyłącznie na tym artefakcie (permutacja tej jednej grupy obniżała PR-AUC o 0,74), choć wyniki testu wyglądały dobrze. Wraca z ruchem z `loadgen`;
- pominięty pierwszy przebieg S1 z 5-minutową fazą normalną (rozdział 3.3);
- okna y = 1 sprzed pierwszego wstrzyknięcia mają wagę 0 w uczeniu, kalibracji i PR-AUC walidacji (etykiety i ewaluacja bez zmian) — bez tego model dawał stałe ryzyko 0,74–0,83 niezależnie od stanu systemu;
- GroupKFold k = 4 zamiast 5 (6 przebiegów dev); przy remisie F1 wybieramy środek przedziału progów zamiast najniższego.

Test był przy tym używany więcej niż raz — przy wykrywaniu artefaktów. Uczciwa ocena wymaga nowych przebiegów testowych, nieużytych przy tych decyzjach (M5).

## 11. Karta modelu (szablon)

| Pole | Wartość |
|---|---|
| Nazwa i wersja | `feniks-failure-risk` v{numer}, data treningu |
| Przeznaczenie | wczesne ostrzeganie o niedostępności ośrodka Edge w horyzoncie 10 min, w laboratoryjnym środowisku FENIKS |
| Poza zakresem | automatyczne decyzje bez udziału człowieka; inne systemy i środowiska produkcyjne bez ponownego treningu |
| Dane uczące | liczba przebiegów laboratoryjnych i syntetycznych, scenariusze, ziarna, wersja generatora |
| Dane testowe | identyfikatory odłożonych przebiegów |
| Cechy | lista z dokumentu (rozdział 5), wersja kodu cech |
| Metryki | tabela z rozdziału 10 wraz z przedziałami ufności, próg θ |
| Ograniczenia | rozdział 12 |
| Integralność | suma SHA-256 pliku modelu, commit kodu treningowego |
| Właściciel | AI/Monitoring (Mateusz Niejadlik) |

## 12. Ograniczenia i ryzyka

- **Dane laboratoryjne i syntetyczne** nie odzwierciedlają w pełni produkcji; wyniki nie przenoszą się 1:1 (różnicę symulacja–rzeczywistość mierzymy w rozdziale 7).
- **Awarie nagłe (S5) są nieprzewidywalne** z definicji — przed nimi chronią alerty reaktywne i przełączenie.
- **Pokrycie scenariuszy:** model zna tylko typy degradacji, które zasymulowaliśmy; test leave-one-scenario-out ocenia, jak radzi sobie z nieznanym typem.
- **Dryf:** zmiana profilu ruchu lub infrastruktury wymaga ponownego treningu — procedura: `make ai-collect`, `make ai-train`, `make ai-eval`, nowa wersja w karcie modelu.
- **Mała próba:** kilkadziesiąt przebiegów laboratoryjnych daje szerokie przedziały ufności — dlatego je raportujemy.
- **Zależność od definicji etykiety:** inna definicja awarii lub inny horyzont H zmienią wyniki; parametry są jawne i stałe.
- **Braki danych w czasie degradacji** — traktujemy je jako sygnał, ale mogą też zaburzać cechy.
- **Zmęczenie alertami** — zbyt wiele fałszywych alarmów spowodowałoby ignorowanie AL-11, dlatego limit fałszywych alarmów jest częścią kryteriów sukcesu.

## 13. Bezpieczeństwo i etyka

- Brak danych osobowych w danych uczących i w telemetrii.
- Model nie wykonuje żadnych działań — wystawia tylko metrykę; decyzja należy do człowieka.
- Pochodzenie danych jest odtwarzalne (skrypty i ziarna w repozytorium), a plik modelu chroni suma SHA-256 (zagrożenie T-19).
- Alerty reaktywne pozostają podstawowym mechanizmem bezpieczeństwa; AI jest warstwą dodatkową.
