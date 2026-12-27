# 08. AI/ML — wczesne ostrzeganie o awarii

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** AI/Monitoring · **Status:** wersja końcowa (M7); wyniki końcowe — [rozdział 10](#10-wyniki)

> **Co powstało:** metoda progowa B0 i model M1, uczone i oceniane na przebiegach laboratoryjnych S1 i S7, usługa `ai-predictor` i alert AL-11. **Nie powstały** (Won't według [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2)): metody B1 i M2 oraz scenariusze S2–S4. Nie używamy też danych z generatora syntetycznego — posłużyły tylko w dowodzie wykonalności PoC-3. Miejsca, w których projekt metody (rozdziały 3.3, 5 i 7) różni się od wykonania, są oznaczone.

## 1. Problem i uzasadnienie

Alerty progowe reagują, gdy jest już źle: p95 przekroczył 0,8 s albo usługa przestała odpowiadać. Wiele awarii narasta jednak minutami — zapełnia się dysk, rośnie pamięć procesu, pogarsza się łącze. Katalog tematu 07 wymaga **wczesnego ostrzegania o pogarszających się metrykach dostępności**. Kilka minut wyprzedzenia pozwala:

- wykonać **przełączenie planowe** zamiast awaryjnego — z RPO = 0 i krótszą niedostępnością (procedura RB-01P jest poza zakresem, ADR-012);
- usunąć przyczynę (zwolnić miejsce, zrestartować proces, przełączyć łącze), zanim klienci cokolwiek zauważą.

## 2. Sformułowanie zadania

**Klasyfikacja binarna z horyzontem:** dla chwili *t* oblicz prawdopodobieństwo, że w ciągu najbliższych **H = 10 min** ośrodek Edge stanie się niedostępny. Wynik to ryzyko *p(t)* ∈ [0, 1], liczone co 15 s.

Dlaczego tak:

- wynik ma bezpośrednie przełożenie na decyzję operatora (czy robić przełączenie planowe);
- horyzont 10 min jest dłuższy niż czas przełączenia planowego (≤ 60 s) i wystarcza na reakcję człowieka;
- etykiety da się wyznaczyć automatycznie z danych sond, bez ręcznego oznaczania.

## 3. Dane

### 3.1 Źródła

1. **Dane pomiarowe z laboratorium (jedyne źródło modelu końcowego)** — przebiegi z kontrolowanymi awariami, metryki z Prometheusa (interwał 5 s), eksport przez API `query_range` z krokiem 15 s.
2. **Dane syntetyczne (tylko PoC-3)** — generator szeregów czasowych w Pythonie. Pomiar na żywym środowisku pokazał, że część sygnałów zachowuje się inaczej niż w generatorze (rozdział 3.3), dlatego model końcowy z niego nie korzysta.

Wszystkie dane są syntetyczne lub pochodzą z laboratorium — nie zawierają danych osobowych.

### 3.2 Scenariusze

| ID | Scenariusz | Sposób wywołania | Typ | Prekursory w metrykach | Wykorzystanie |
|---|---|---|---|---|---|
| S1 | Przerwa tunelu WAN → narastanie WAL w Edge → zapełnienie wolumenu WAL → awaria bazy | Toxiproxy odcina proxy `dr-s3` i `edge-pg`; archiwizacja zawodzi | narastająca | błędy i wiek archiwizacji, rozmiar WAL, spadek wolnego miejsca, opóźnienie replikacji | AI (przykłady pozytywne), DR-04 |
| S2 (Won't) | Wyciek pamięci w aplikacji Edge → spowolnienie → zabicie procesu przez limit pamięci | laboratoryjny endpoint aplikacji alokuje pamięć w losowym tempie | narastająca | wzrost pamięci procesu, p95, błędy 5xx | AI |
| S3 (Won't) | Degradacja łącza Internet → Edge | Toxiproxy `edge-api`: rosnące opóźnienie i zrywanie połączeń | narastająca | czas sond, p95, przekroczenia czasu | AI |
| S4 (Won't) | Przeciążenie bazy Edge | rosnący ruch i długie transakcje blokujące | narastająca | liczba połączeń, p95, błędy | AI |
| S5 | Nagła awaria ośrodka („zanik zasilania”) | `docker kill` na `app-primary` i `db-primary` | nagła | brak — z definicji nieprzewidywalna | DR-01; kontrola: model nie powinien jej „przewidywać” |
| S6 | Uszkodzenie logiczne danych (symulacja ransomware lub błędu operatora) | skrypt z kontem administracyjnym nadpisuje i usuwa część zamówień | nagła, logiczna | brak w metrykach dostępności | DR-02 |
| S7 | Zdarzenia niegroźne | krótkie piki ruchu, kopia pełna (I/O), chwilowe drgania łącza, które same ustępują | brak awarii | podobne do prekursorów, ale bez awarii | AI (przykłady negatywne — odporność na fałszywe alarmy) |

**Stan implementacji (US-38).** Scenariusze S1, S5, S6 i S7 uruchamia `make chaos S=S1` (skrypt [`chaos/chaos.py`](../chaos/chaos.py)); każdy przebieg zapisuje log wstrzyknięć w JSON Lines (schemat `feniks-chaos/1`: czas UTC z milisekundami, przebieg, scenariusz, typ zdarzenia, ziarno, cele, parametry, wynik). Plan przebiegu (czasy i parametry zdarzeń, czas degradacji S1, odsetki S6) zależy wyłącznie od ziarna. Opis, parametry, schemat logu i polecenia przywracania: [`chaos/README.md`](../chaos/README.md); przebiegi na żywym laboratorium: [`evidence/US-38/`](../evidence/US-38/). Stan na stosie z archiwizacją WAL i kopiami (US-20, US-22):

- S1 doprowadza do awarii na wolumenie WAL tmpfs 192 MiB z nakładki `chaos/compose.s1.yml` (bez niej skrypt odmawia — zapełnienie dysku Dockera dotknęłoby wszystkich kontenerów); po odcięciu łącza WAL zatrzymują slot `dr_slot` i nieudana archiwizacja, a próbki co 5 s (`obserwacje.jsonl`) zapisują wolumen WAL, slot i błędy archiwizacji;
- ruch zapisu w S1 i piki S7 tworzy generator WAL w bazie `postgres` (schemat `feniks_chaos`); przebiegi AI nie zawierają ruchu użytkowników (rozdział 12);
- S7 wykonuje kopię pełną pgBackRest w `backup-scheduler`; S5 zabija `app-primary` i `db-primary`;
- S6 zapisuje cel PITR (`t_target`, xid, LSN) dla RB-02; bez archiwizacji WAL i kopii odmawia, chyba że operator świadomie doda `--bez-pitr`;
- przebiegi z 08.12.2026: S1 na świeżym środowisku zakończył się PANIC (ENOSPC) 300,7 s po odcięciu łącza bez archiwizacji i 308,9 s z archiwizacją, przy planie 315,5 s. Na bazie po wcześniejszych scenariuszach i awarii S5 — po 235,2 s, bo tuż po punkcie kontrolnym WAL przybywał szybciej, niż zapisywał generator. Dlatego S1 do awarii uruchamiamy na świeżym środowisku, a czas awarii bierzemy z pomiaru, nie z planu. Wolne miejsce WAL spadło poniżej 10% 23–60 s przed awarią, a `safe_wal_size` slotu wynosił do końca ok. 1,8–1,9 GiB. Cecha „wolne miejsce na wolumenie WAL” (rozdział 5) musi więc pochodzić z systemu plików, a nie z metryk slotu.

### 3.3 Protokół przebiegu laboratoryjnego

Tak zaplanowaliśmy kampanię w M2. Wykonaliśmy wersję skróconą — opisuje ją akapit „Stan na M4” poniżej.

1. Świeże środowisko i dane (ziarno zależne od numeru przebiegu).
2. 10 min ruchu normalnego (profil z testu PERF-01) z losowymi zdarzeniami S7.
3. Start scenariusza w losowej chwili między 10. a 25. minutą; parametry (tempo wycieku, tempo zapełniania, przyrost opóźnienia) losowane z zadanych zakresów; degradacja trwa 5–20 min aż do awarii.
4. 3 min po awarii, koniec przebiegu, zapis logu wstrzyknięć i eksport metryk.

Przebiegi normalne trwają 40 min i zawierają wyłącznie zdarzenia S7. Plan zakładał 24 przebiegi, ok. 16 h pracy laboratorium.

| Zbiór | Plan z M2 | Wykonane |
|---|---|---|
| Laboratorium: S1 | 5 | 7 w M4 (6 użytych) + 5 na ocenę końcową |
| Laboratorium: S2 / S3 / S4 | 5 / 4 / 4 | 0 — Won't (ADR-012) |
| Laboratorium: normalne z S7 | 6 | 3 w M4 + 2 na ocenę końcową (jeden przerwany po 57 min) |
| Syntetyczne | ≥ 500 | 0 — tylko w PoC-3 |

**Stan na M4 (11.12.2026, US-39) — kampania skrócona i bez generatora.** Na wstępną tabelę M4 zebraliśmy w jeden dzień przebiegi laboratoryjne S1 i S7 skryptem [`ai/lab/campaign.sh`](../ai/lab/campaign.sh) (`make ai-collect`). Przed każdym przebiegiem skrypt usuwa kontenery i wolumeny ośrodków i uruchamia `make up` z nakładką S1, więc każdy przebieg startuje na świeżej bazie. Monitoring działa bez przerwy. Odstępstwa od protokołu powyżej:

- **S1:** 15 min ruchu normalnego przed odcięciem łącza (w pierwszym przebiegu 5 min), czas od odcięcia do awarii z planu scenariusza 5–12 min zamiast 5–20 min, 2 min po awarii. Przy fazie normalnej 5 min okien bez zbliżającej się awarii było za mało (ok. 4 min na przebieg, ~70% okien z etykietą 1), dlatego kampanię przerwaliśmy po pierwszym przebiegu i uruchomiliśmy ponownie z dłuższą fazą normalną.
- **S7:** 15 min samych zdarzeń niegroźnych (piki zapisu, kopia pełna, drgania łącza) zamiast 40 min.
- **Ruch** w przebiegach tworzy generator ze scenariusza (ok. 1 żądanie/s i zapis WAL), nie `loadgen` z profilem PERF-01.
- **Bez danych syntetycznych.** W PoC-3 model uczył się na generatorze. Pomiar na żywym stosie pokazał, że sygnał „opóźnienie replikacji” zachowuje się inaczej niż w generatorze: przy przerwie łącza `pg_replication_lag_seconds` w DR wynosi 0, bo replika nic nie odbiera. W modelu zastąpiliśmy go zaległością slotu `dr_slot` w bajtach (rozdział 5). Generatora nie dopasowaliśmy do tych pomiarów, więc nie rozszerza zbioru, a testu symulacja–rzeczywistość nie wykonaliśmy.

Eksport (`make ai-export`) zapisuje dla każdego przebiegu plik `dane.json` (schemat `feniks-ai-dane/1`): sondę Edge co 5 s i sygnały modelu co 15 s (w eksporcie z 11.12.2026 — 13, w tym `req_rate`, którego model M4 nie używa) od zdarzenia `start` do `koniec` z logu wstrzyknięć. Od 27.12.2026 zapisuje też ryzyko podane na żywo przez predyktor, żeby było wiadomo, czy w danym przebiegu w ogóle działał. Zapytania PromQL są w [`ai/feniks_ai/signals.py`](../ai/feniks_ai/signals.py), wspólne dla eksportu i predyktora. Zbiór z sumami SHA-256: [`evidence/US-39/`](../evidence/US-39/).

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
| Aplikacja | p95 czasu odpowiedzi, odsetek 5xx, pamięć procesu, CPU | jak wyżej + stosunek p95 do wartości bazowej |
| Baza | opóźnienie replikacji, wiek archiwizacji, przyrost błędów archiwizacji, rozmiar WAL | jak wyżej |
| Zasoby | wolne miejsce na wolumenie WAL | jak wyżej + szacowany czas do zapełnienia = wolne / max(−nachylenie, ε), obcięty do 2 h |
| Pamięć procesu | pamięć vs limit kontenera | szacowany czas do przekroczenia limitu |
| Jakość danych | brakujące próbki w oknie | odsetek braków (w czasie degradacji eksporter potrafi nie odpowiadać — to też sygnał) |

Model końcowy używa 81 cech z 11 sygnałów (7 statystyk na sygnał i 4 cechy pochodne; zapytania w [`ai/feniks_ai/signals.py`](../ai/feniks_ai/signals.py)). Nie używa liczby żądań (powód w rozdziale 10.2) ani liczby połączeń z bazą (usterka D-12, rozdział 10.1). Braki pozostają jako NaN — HistGradientBoosting obsługuje je natywnie. Normalizacja nie jest potrzebna (modele drzewiaste).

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
- daje się wyjaśnić na poziomie całego modelu: ważność cech metodą permutacyjną. Wyjaśnienia pojedynczego alertu nie powstały.

**Dlaczego nie inaczej:**

- sieci rekurencyjne i transformery (LSTM itp.) potrzebują znacznie więcej danych, są trudniejsze do uzasadnienia i wyjaśnienia na obronie — zostawiamy je jako możliwy dalszy krok;
- sama detekcja anomalii (M2) nie odróżnia nietypowego, ale niegroźnego zdarzenia (S7) od zapowiedzi awarii; porównania M2 z M1 nie wykonaliśmy (Won't).

## 7. Podział danych i walidacja

Zasady z M2; w nawiasach — co wykonaliśmy inaczej.

- **Jednostką podziału jest cały przebieg**, nie pojedyncze okno. Sąsiednie okna są silnie skorelowane — losowy podział okien zawyżyłby wyniki przez wyciek informacji.
- **Zbiór testowy:** ok. 30% przebiegów laboratoryjnych odłożony przed treningiem i użyty jeden raz (w M4: 2 × S1 i 1 × S7, użyte więcej niż raz przy szukaniu artefaktów — dlatego ocena końcowa korzysta z całkiem nowych przebiegów, rozdział 10.1).
- **Trening:** pozostałe przebiegi laboratoryjne. **Walidacja:** GroupKFold według przebiegów (k = 4, bo przebiegów jest 6) — dobór hiperparametrów i progu θ.
- **Próg θ:** maksymalizuje F1 na walidacji przy ograniczeniu ≤ 2 fałszywych alarmów na 24 h; jest ustalany przed testem i potem się go nie zmienia.
- **Niewykonane:** test uogólnienia na nieznany typ awarii (leave-one-scenario-out) i test różnicy symulacja–rzeczywistość — jest jeden scenariusz narastający i brak danych syntetycznych w zbiorze.

## 8. Metryki i kryteria sukcesu

**Poziom okien:** precyzja, czułość, F1 przy progu θ oraz PR-AUC (przy niezrównoważonych klasach bardziej miarodajna niż ROC-AUC).

**Poziom zdarzeń — najważniejszy dla operatora:**

- **czułość zdarzeniowa** — odsetek awarii poprzedzonych alertem w oknie H;
- **wyprzedzenie** — czas od pierwszego alertu do awarii (mediana i 25. percentyl);
- **fałszywe alarmy na 24 h ruchu normalnego** — epizody alertu, po których w ciągu H nie nastąpiła awaria.

Epizod alertu to ciąg okien powyżej θ z regułą „co najmniej 1 min” (jak `for: 1m` w regule AL-11), łączony, gdy przerwa jest krótsza niż 2 min. Niepewność podajemy jako 95-procentowe przedziały ufności metodą bootstrap po przebiegach. Mierzymy też czas inferencji (cel < 1 s na ocenę, CPU).

| Kryterium (NFR-06) | Cel |
|---|---|
| Czułość zdarzeniowa dla awarii narastających (S1) | ≥ 0,8 |
| Mediana wyprzedzenia | ≥ 5 min oraz o ≥ 2 min lepsza niż B0 |
| Fałszywe alarmy | ≤ 2 na 24 h ruchu normalnego |
| Precyzja na poziomie okien | ≥ 0,7 |

Jeśli model nie osiągnie celów, raportujemy to uczciwie wraz z analizą przyczyn (np. które scenariusze zawodzą, czy problemem są dane czy cechy) — wynik negatywny z rzetelną ewaluacją też jest wynikiem.

## 9. Integracja z monitoringiem

```mermaid
flowchart TB
    A["Przebiegi laboratoryjne<br/>S1 i S7"] --> C["Eksport z Prometheusa, krok 15 s"]
    C --> D["Etykietowanie: awaria w ciągu 10 min"]
    D --> E["Cechy okien 1, 5 i 15 min"]
    E --> F["Podział według przebiegów<br/>GroupKFold + odłożony test"]
    F --> G["Trening M1, progi B0"]
    G --> H["Ewaluacja na odłożonych<br/>przebiegach laboratoryjnych"]
    H --> I["Model + karta modelu<br/>wersja, SHA-256"]
    I --> L["Ocena końcowa na nowych<br/>przebiegach, bez treningu"]
    I --> J["ai-predictor: ryzyko co 15 s"]
    J --> K["Prometheus: alert predykcyjny AL-11"]
```

- `ai-predictor` co 15 s pobiera z Prometheusa ostatnie 15 min potrzebnych szeregów, liczy cechy, wywołuje `predict_proba` i wystawia metrykę `feniks_failure_risk{site="edge"}`.
- Model jest ładowany z pliku i weryfikowany sumą SHA-256 zapisaną w karcie modelu; wersja trafia do metryki `feniks_model_info{version}`.
- Alert AL-11 (`feniks_failure_risk` powyżej progu z karty modelu przez 1 min) operator widzi na dashboardzie D1 i w Prometheusie. Treść zawiera poziom ryzyka, odsyła do paneli D1 i podaje sugerowaną reakcję. Powiadomień e-mail nie ma (Should, US-67), a alert nie wskazuje cech, które podniosły ryzyko.
- **Alert jest doradczy** — o przełączeniu decyduje człowiek. Automatycznej reakcji nie ma (US-28, Won't).
- Gdy predyktor nie działa, odpala AL-16, a alerty reaktywne działają niezależnie od AI.

**Usługa (US-42).** [`ai/predictor/app.py`](../ai/predictor/app.py) działa w profilu Compose `ai` (sieć `net-mgmt`, użytkownik 10001, limit 384 MiB) i wystawia na `:8000/metrics`: `feniks_failure_risk{site="edge"}`, `feniks_failure_risk_threshold{site="edge"}` (θ z karty modelu), `feniks_predictor_last_run_timestamp_seconds`, `feniks_model_info{version,sha256}`, histogram czasu oceny i licznik błędów. AL-11 porównuje ryzyko z metryką progu, a nie ze stałą w regule — po ponownym treningu reguła się nie zmienia. Przy niezgodnej sumie SHA-256 predyktor kończy pracę, zanim wczyta plik; kończy ją też, gdy model uczono na innych cechach lub zapytaniach niż w kodzie predyktora.

## 10. Wyniki

### 10.1 Ocena końcowa na nowych przebiegach (US-52)

**Plan, zapisany 27.12.2026 przed uruchomieniem pierwszego przebiegu.** Model, kalibracja i próg θ = 0,61 pozostają bez zmian od M4. Żaden przebieg nie był użyty w treningu, walidacji ani teście M4.

| Seria | Przebiegi | Po co |
|---|---|---|
| A — jak w treningu | 3 × S1, ziarna 2001–2003, degradacja 5–12 min | AI-01 i AI-02: wyprzedzenie w warunkach, na których model uczono |
| B — wolniejsza degradacja | 2 × S1, ziarna 3001–3002, degradacja 12–20 min (górna część zakresu z rozdziału 3.3, spoza danych uczących) | sprawdzenie tezy z M4, że wyprzedzenie ogranicza czas trwania degradacji, a nie model |
| C — bez awarii | 1 × S7, ziarno 4001, 2 h | fałszywe alarmy (AI-03) |

- O kryteriach NFR-06 rozstrzygają serie A i C. Serię B podajemy osobno.
- Raportujemy wszystkie przebiegi. Pomijamy tylko taki, w którym zawiodło laboratorium (środowisko nie wstało albo scenariusz nie wywołał awarii), i mówimy o tym wprost.
- Serie działają równolegle, każda w osobnym laboratorium na jednym laptopie.

**Zmiana planu przed startem serii B (27.12.2026, 13:00 UTC).** W pierwszym przebiegu serii A baza stanęła 8 min 53 s po odcięciu łącza. Dłużej się praktycznie nie da: przy `archive_timeout = 60 s` PostgreSQL co minutę zamyka segment WAL (16 MiB) i wolumen zapełnia się niezależnie od planu scenariusza. We wszystkich naszych przebiegach z tym ustawieniem trwało to najdłużej 8 min 54 s. Wynikają z tego dwie rzeczy:

- seria A ma w praktyce degradację 5–9 min, tak jak przebiegi z M4 (294–534 s), a nie do 12 min;
- w serii B podnosimy `archive_timeout` do 20 min — bez tego degradacja 12–20 min nie byłaby możliwa. To jedyna zmiana konfiguracji. Wpływa też na sygnał „wiek ostatniej archiwizacji WAL”, który w normalnym ruchu będzie większy niż w danych uczących.

**Fałszywy alarm w serii C i poprawka modelu (27.12.2026, 13:10 UTC, usterka D-12).** O 13:02, w trakcie serii C, model z M4 (`lab-20261211.1558`) zgłosił awarię, choć nic się nie działo: ryzyko wzrosło z 0,31 do 0,66–0,77. Przyczyną był jeden sygnał, liczba połączeń z bazą. Pula połączeń aplikacji sama zamyka połączenie, którego nikt nie używa przez 10 min, i liczba spadła z 3 na 2. W danych uczących podobny spadek (z 5–6 na 4) wypadł przypadkiem tuż przed awarią, więc model wziął go za jej zapowiedź. Usunęliśmy ten sygnał i nauczyliśmy model od nowa na tych samych danych z M4, z tym samym podziałem (`lab-20261227.1310`). Wyniki walidacji i testu M4 się nie zmieniły ([dowody](../evidence/US-41/2026-12-27T13-09-24Z/)).

Zasady oceny po tej zmianie, zapisane przed końcem przebiegów:

- o NFR-06 rozstrzyga nadal model z M4 na seriach A i C, razem z tym fałszywym alarmem — tak jak w planie;
- wyniki poprawionego modelu podajemy osobno, na tych samych przebiegach. Poprawka powstała po obejrzeniu danych do 13:07 UTC, dlatego niezależnym sprawdzeniem są dla niej tylko dane późniejsze niż 13:10 UTC.

**Przerwa w przebiegach (27.12.2026, 13:22–15:22 UTC).** Laboratoria zatrzymaliśmy ręcznie w trakcie dwóch przebiegów i oba powtórzyliśmy potem w całości:

- S1 z ziarnem 2003 nie doszedł jeszcze do odcięcia łącza, więc nie ma w nim czego oceniać;
- S7 z ziarnem 4001 trwał 57 z planowanych 120 min. Zawiera fałszywy alarm opisany wyżej, dlatego zostaje w ocenie obok powtórzonego przebiegu.

**Wyniki (27.12.2026).** Dane, oceny i alerty z Prometheusa: [`evidence/US-52/2026-12-27T17-22-51Z/`](../evidence/US-52/2026-12-27T17-22-51Z/README.md).

O celach NFR-06 rozstrzyga model z M4 na seriach A i C: 3 awarie i 3,5 h ruchu bez zbliżającej się awarii.

| Miara | B0 — progi | M1 — model z M4 | Cel | Spełniony |
|---|---|---|---|---|
| Awarie wykryte przed czasem | 1/3 | 3/3 (95% CI 0,29–1,00) | ≥ 0,8 | tak |
| Mediana wyprzedzenia | 55 s (jedna awaria) | **4 min 45 s** (95% CI 3 min 30 s – 7 min 40 s) | ≥ 5 min | **nie** |
| Przewaga mediany nad B0 | — | 3 min 50 s | ≥ 2 min | tak |
| Fałszywe alarmy | 0 | **5 w 3,5 h**, czyli 33,9 na 24 h (95% CI 11,0–79,2) | ≤ 2 na 24 h | **nie** |
| Precyzja okien | 1,00 | **0,43** | ≥ 0,7 | **nie** |
| Czułość okien | 0,03 | 0,63 | — | — |
| PR-AUC | — | 0,69 | — | — |

**Poprawiony model** (`lab-20261227.1310`, D-12) na tych samych przebiegach, policzony na zapisanych sygnałach, bo na żywo działał model z M4: wyprzedzenie bez zmian (3/3, 4 min 45 s), 0 fałszywych alarmów w 3,5 h (95% CI 0,0–25,0 na 24 h), precyzja okien 1,00, PR-AUC 0,68. Niezależnym sprawdzeniem są dla niego dwa przebiegi zebrane po poprawce: S1 z ziarnem 2003 (awaria wykryta 4 min 45 s przed czasem) i powtórzony S7 (razem 0 fałszywych alarmów w 2,2 h, PR-AUC 0,61).

**Fałszywy alarm powtórzył się z tej samej przyczyny.** W powtórzonym S7 pula aplikacji dwa razy zamknęła bezczynne połączenie (z 3 zostały 2), a ryzyko w modelu z M4 skakało do 0,66–0,77. Za pierwszym razem, o 16:02 UTC, trwało to 45 s, za krótko dla AL-11. Za drugim razem, od 16:22, trwało ok. 20 min i AL-11 odpalił cztery razy. W ocenie to 3 fałszywe alarmy. Poprawiony model na tych samych danych nie przekroczył 0,46, przy progu 0,61.

**Seria B, wolniejsza degradacja.** Od odcięcia łącza do awarii mijało 13 min 1 s i 11 min 50 s. AL-11 odpalił w obu przebiegach 105 s po odcięciu, czyli 11 min 16 s i 10 min 5 s przed awarią. W ocenie liczonej tak jak w tabeli wyżej obie wersje modelu wykryły 2 awarie z 2, z medianą wyprzedzenia 11 min 17 s, a progi B0 jedną, 2 min 40 s przed.

**Alerty, które naprawdę odpaliły w Prometheusie (AI-02):**

| Przebieg | Od odcięcia łącza do awarii | AL-11 (model) przed awarią | AL-04 (replika w tyle) przed awarią |
|---|---|---|---|
| A, ziarno 2001 | 8 min 53 s | 7 min 23 s | 6 min 38 s |
| A, ziarno 2002 | 4 min 57 s | 3 min 32 s | 2 min 27 s |
| A, ziarno 2003 | 5 min 57 s | 4 min 17 s | 3 min 27 s |
| B, ziarno 3001 | 13 min 1 s | 11 min 16 s | 9 min 56 s |
| B, ziarno 3002 | 11 min 50 s | 10 min 5 s | 9 min 30 s |

AL-12 (czas odpowiedzi) i AL-13 (błędy 5xx) w żadnym przebiegu nie odezwały się między odcięciem łącza a awarią. Porównania z AL-04 nie było w planie; dodaliśmy je, bo to najbliższy modelowi zwykły alert.

**Wnioski:**

1. **Model wykrył każdą awarię, prosty próg jedną z trzech.** W dwóch przebiegach dysk miał 17–25% wolnego jeszcze dwie sekundy przed zatrzymaniem bazy, więc reguła „poniżej 10%” nie zdążyła zadziałać. Wyższy próg też by nie wystarczył ([porównanie](../evidence/US-52/2026-12-27T17-22-51Z/README.md#dodatkowe-sprawdzenie-czy-wystarczyłby-wyższy-próg)).
2. **Celu 5 min nie osiągnęliśmy, zabrakło 15 s.** AL-11 odzywa się 85–100 s po odcięciu łącza, a baza stawała po 5–9 min. Przy wolniejszej degradacji (seria B) wyprzedzenie przekracza 10 min, więc ogranicza je czas do awarii, a nie model.
3. **Zysk nad zwykłym alertem jest mniejszy niż nad progami B0.** AL-04 (replika w tyle) odzywał się po modelu: o 45–65 s w serii A, o 80 i 35 s w serii B i o 23–30 s w próbach pokazów [M6](../evidence/M6/2026-12-27T15-49-19Z/README.md) i [M7](../evidence/M7/2026-12-27T16-16-59Z/README.md). Model daje więc zwykle najwyżej ok. minuty i mówi o skutku: „ta baza zaraz stanie”.
4. **Fałszywe alarmy były prawdziwym problemem.** Po poprawce nie było ich na żadnym z tych przebiegów, ale potwierdzenie limitu 2 na 24 h wymaga ok. 44 h ruchu bez alarmu.

### 10.2 Wyniki z M4 i historia modelu

**Dowód wykonalności (PoC-3, 23.11.2026) — tylko dane syntetyczne:** mediana wyprzedzenia M1 7,8 min wobec 1,6 min dla B0, czułość zdarzeniowa obu metod 18/18, 0 fałszywych alarmów w 14,8 h ruchu testowego. Szczegóły i ograniczenia: [dokument 13, rozdział 5](13-dowod-wykonalnosci.md) i [`evidence/poc/PoC-3/wyniki.md`](../evidence/poc/PoC-3/wyniki.md).

**Wyniki wstępne M4 (11.12.2026) — dane laboratoryjne, test na 3 odłożonych przebiegach (2 × S1, 1 × S7).** Model `lab-20261211.1558`, θ = 0,61; karta: [`ai/model/model-card.json`](../ai/model/model-card.json); dowody: [`evidence/US-41/2026-12-11T15-58Z/`](../evidence/US-41/2026-12-11T15-58Z/); dane: [`evidence/US-39/2026-12-11-kampania/`](../evidence/US-39/2026-12-11-kampania/).

| Metoda | PR-AUC | Precyzja | Czułość (okna) | Czułość zdarzeniowa | Mediana wyprzedzenia | Fałszywe alarmy / 24 h |
|---|---|---|---|---|---|---|
| B0 — progi | n/d | 1,00 (8/8) | 0,10 (8/80) | 2/2 (95% CI 0,16–1,00) | 0,9 min (50 i 60 s) | 0 w 0,62 h (95% CI 0–142) |
| M1 — HistGradientBoosting | 0,75 | 1,00 (45/45) | 0,56 (45/80) | 2/2 (95% CI 0,16–1,00) | **4,7 min** (230 i 330 s) | 0 w 0,62 h (95% CI 0–142) |

Kryteria NFR-06 dla M1: czułość zdarzeniowa ≥ 0,8 — spełnione (2/2); mediana wyprzedzenia ≥ 5 min — **niespełnione** (4,7 min); przewaga nad B0 ≥ 2 min — spełnione (3,75 min); fałszywe alarmy ≤ 2 / 24 h — 0 zaobserwowanych, ale 0,62 h ruchu nie wystarcza do potwierdzenia (rozdział 8); precyzja okien ≥ 0,7 — spełnione (1,00). Czas jednej oceny: 5 ms (CPU). Na walidacji (GroupKFold, 6 przebiegów) M1 wykrył 3 z 4 awarii przy θ = 0,61.

Jak to czytać:

- **M1 wykrywa prekursor, a nie zgaduje chwili awarii.** Ryzyko przekracza θ w ciągu 15–30 s po odcięciu łącza, a AL-11 odpala po `for: 1m`, czyli 75–90 s po odcięciu. B0 reaguje dopiero na objaw tuż przed awarią — w obu przebiegach testowych zadziałała wyłącznie reguła „wolne miejsce WAL < 10%”.
- **Na czym opiera się model.** Permutacja całych grup cech (wszystkie cechy jednego sygnału naraz) na przebiegach testowych nie obniża PR-AUC o więcej niż 0,02 dla żadnej grupy — informację niosą jednocześnie zaległość slotu `dr_slot`, p95 i sygnały WAL ([`waznosc-grup-sygnalow.txt`](../evidence/US-41/2026-12-11T15-58Z/waznosc-grup-sygnalow.txt)).
- **Wyprzedzenie ogranicza scenariusz, nie model.** Od odcięcia łącza do PANIC mija 5–7 min (294–415 s w przebiegach użytych w M4), więc przy reakcji po ok. 75 s maksymalne wyprzedzenie to ok. 4–6 min. Potwierdza to seria B z rozdziału 10.1: przy degradacji trwającej 12–13 min AL-11 odpalał ponad 10 min przed awarią.
- **Czułość okien 0,56** wynika z definicji etykiety: przy degradacji krótszej niż H część okien y = 1 przypada przed odcięciem łącza, kiedy nic jeszcze nie wskazuje awarii.
- **Próba jest bardzo mała** (2 awarie testowe, 0,6 h ruchu bez awarii) — przedziały ufności są szerokie. To wynik wstępny; ocena końcowa jest w rozdziale 10.1.

Zmiany w metodzie względem rozdziałów 4–7, wprowadzone przed ostatecznym treningiem:

- **bez sygnału „liczba żądań”** (`req_rate`) — w przebiegach nie ma ruchu użytkowników, więc metryka liczyła tylko kontrole zdrowia, a ich tempo zmieniało się w chwili odcięcia łącza. Pierwszy model końcowy oparł się niemal wyłącznie na tym artefakcie (permutacja tej jednej grupy obniżała PR-AUC o 0,74), choć wyniki testu wyglądały dobrze. Sygnał może wrócić dopiero po treningu z ruchem użytkowników;
- pominięty pierwszy przebieg S1 z 5-minutową fazą normalną (rozdział 3.3);
- okna y = 1 sprzed pierwszego wstrzyknięcia mają wagę 0 w uczeniu, kalibracji i PR-AUC walidacji (etykiety i ewaluacja bez zmian) — bez tego model dawał stałe ryzyko 0,74–0,83 niezależnie od stanu systemu;
- GroupKFold k = 4 zamiast 5 (6 przebiegów dev); przy remisie F1 wybieramy środek przedziału progów zamiast najniższego.

Test był przy tym używany więcej niż raz — przy wykrywaniu artefaktów. Dlatego ocena końcowa korzysta z nowych przebiegów, nieużytych przy tych decyzjach (rozdział 10.1).

## 11. Karta modelu

Pełna karta w formacie JSON, z której korzysta predyktor: [`ai/model/model-card.json`](../ai/model/model-card.json).

| Pole | Wartość |
|---|---|
| Nazwa i wersja | `feniks-failure-risk`, wersja `lab-20261227.1310` (do 27.12.2026: `lab-20261211.1558`, z sygnałem usuniętym w D-12) |
| Przeznaczenie | wczesne ostrzeganie o niedostępności ośrodka Edge w horyzoncie 10 min, w laboratoryjnym środowisku FENIKS |
| Poza zakresem | automatyczne decyzje bez udziału człowieka; inne systemy i środowiska produkcyjne bez ponownego treningu; awarie nagłe i inne typy degradacji niż S1 |
| Dane uczące | 6 przebiegów laboratoryjnych (S1 i S7) z 11.12.2026; bez danych syntetycznych |
| Dane testowe | M4: 3 odłożone przebiegi; ocena końcowa: przebiegi z rozdziału 10.1 |
| Cechy | 81 cech z 11 sygnałów (rozdział 5) |
| Próg | θ = 0,61, dobrany na walidacji |
| Metryki | rozdział 10.1 |
| Ograniczenia | rozdział 12 |
| Integralność | suma SHA-256 pliku modelu w karcie, sprawdzana przy starcie predyktora i przed oceną |
| Właściciel | AI/Monitoring (Mateusz Niejadlik) |

## 12. Ograniczenia i ryzyka

- **Dane laboratoryjne** nie odzwierciedlają produkcji; wyniki nie przenoszą się na nią 1:1.
- **Brak ruchu użytkowników w danych.** Model uczono i oceniano, gdy na usługę szły tylko sondy i zapisy generatora. Z prawdziwym ruchem (np. `make load`) trzeba zebrać nowe przebiegi i nauczyć go od nowa.
- **Awarie nagłe (S5) są nieprzewidywalne** z definicji — przed nimi chronią alerty reaktywne i przełączenie.
- **Jeden typ awarii.** Model zna tylko zapełnianie się wolumenu WAL po utracie łącza (S1). Jak zachowa się przy wycieku pamięci, przeciążeniu czy degradacji łącza klientów — nie wiemy.
- **Przypadkowe zależności.** Przy kilku przebiegach model łatwo bierze zbieg okoliczności za prawidłowość. Znaleźliśmy i usunęliśmy dwa takie sygnały: liczbę żądań (rozdział 10.2) i liczbę połączeń z bazą (rozdział 10.1). Kolejnych nie wykluczamy.
- **Dryf:** zmiana profilu ruchu lub infrastruktury wymaga ponownego treningu — procedura: `make ai-collect`, `make ai-train`, `make ai-eval`, nowa wersja w karcie modelu.
- **Mała próba:** kilka przebiegów laboratoryjnych daje szerokie przedziały ufności — dlatego je raportujemy.
- **Zależność od definicji etykiety:** inna definicja awarii lub inny horyzont H zmienią wyniki; parametry są jawne i stałe.
- **Braki danych w czasie degradacji** — traktujemy je jako sygnał, ale mogą też zaburzać cechy.
- **Zmęczenie alertami** — zbyt wiele fałszywych alarmów spowodowałoby ignorowanie AL-11, dlatego limit fałszywych alarmów jest częścią kryteriów sukcesu.

## 13. Bezpieczeństwo i etyka

- Brak danych osobowych w danych uczących i w telemetrii.
- Model nie wykonuje żadnych działań — wystawia tylko metrykę; decyzja należy do człowieka.
- Pochodzenie danych jest odtwarzalne (skrypty i ziarna w repozytorium), a plik modelu chroni suma SHA-256 (zagrożenie T-19).
- Alerty reaktywne pozostają podstawowym mechanizmem bezpieczeństwa; AI jest warstwą dodatkową.
