# M7 — obrona: scenariusz na 22 minuty

> **Obrona:** niedziela 31.01.2027, 08:00–11:00 · **Artefakty:** do piątku 29.01.2027, 08:00 (48 h przed spotkaniem) ·
> **Format z planu przedmiotu:** 5 min koncepcja i architektura, 10 min pokaz, 7 min pytania

Próba z 27.12.2026 z czasami i zrzutami: [`evidence/M7/`](../evidence/M7/2026-12-27T16-16-59Z/README.md). Slajdy: [`prezentacja/`](../prezentacja/) (PPTX z notatkami i PDF). Nagranie zapasowe: {{gdzie leży nagranie — dysk zespołu albo pendrive}}.

## 1. Plan minut

| Minuta | Co | Slajd / ekran | Kto mówi (propozycja) |
|---|---|---|---|
| 0:00 | osoba przy ekranie uruchamia scenariusz S1 w drugim terminalu | terminal, niewidoczny dla sali | {{kto prowadzi ekran}} |
| 0–2 | problem, rozwiązanie w jednym zdaniu | 1–2 | Bartek |
| 2–4 | architektura: dwa ośrodki, łącze, kopie, monitoring | 3 | Bartek |
| 4–5 | zabezpieczenia i to, przed czym chronią | 4 | Krzysztof |
| 5–8 | **Pokaz 1:** AI ostrzega, operator przywraca łącze, awarii nie ma | slajd 5, potem D1 | Mateusz |
| 8–12 | **Pokaz 2:** nagła awaria ośrodka i przełączenie | D1, terminal | Kamil |
| 12–14 | **Pokaz 3:** skradziony klucz nie usuwa kopii | terminal | Krzysztof |
| 14–15 | wyniki, ograniczenia, wnioski | 6–8 | Bartek |
| 15–22 | pytania | slajdy zapasowe 9–14 | każdy ze swojego obszaru |

Podział głosów jest propozycją i wynika z planu pokazu M5. Zespół może go zmienić — ważne, żeby każda osoba mówiła o swojej części, bo udział w obronie jest warunkiem zaliczenia.

## 2. Przygotowanie — co najmniej 25 minut przed wejściem

```bash
git switch main && git pull && make init
```

```bash
make demo
```

- [ ] minęło 15 min od `make demo` (predyktor potrzebuje historii metryk)
- [ ] D1: <http://127.0.0.1:3000/d/feniks-d1?from=now-15m&to=now&refresh=5s>, login `admin`, hasło w `secrets/grafana_admin_password`; ośrodek **EDGE**, tabela alertów pusta
- [ ] dwa terminale w katalogu repozytorium: jeden na scenariusz S1, drugi na pokaz; duża czcionka
- [ ] slajdy otwarte na pierwszym (na komputerze bez PowerPointa: PDF), nagranie zapasowe gotowe do odtworzenia
- [ ] zasilacz, wyłączone usypianie i powiadomienia

## 3. Pokaz krok po kroku

### 0:00 — start scenariusza (terminal 1)

```bash
make chaos S=S1 ARGS="--seed 2000 --przed-s 150 --degradacja-s 900 960"
```

| Czas od startu | Co się dzieje |
|---|---|
| 2:30 | scenariusz odcina łącze między ośrodkami |
| ok. 4:00 | AL-11 — model ostrzega |
| ok. 4:30–5:00 | AL-04 — opóźnienie replikacji |
| 7:30 | planowe Ctrl+C |
| **8:30** | **ostatni bezpieczny moment na Ctrl+C**, nawet jeśli slajdy się przeciągną |
| od ok. 9:30 | może skończyć się miejsce na WAL i baza Edge stanie |

Scenariusz wypisze uwagę, że baza stanie wcześniej, niż wynika z `--degradacja-s`. To prawidłowe: PostgreSQL co minutę zamyka segment WAL (16 MiB), a wolnego miejsca jest na siedem takich segmentów. W przebiegach z podobnym ustawieniem baza stawała 7–9 minut po odcięciu łącza, dlatego przywracamy je najpóźniej po sześciu.

### Pokaz 1 — ostrzeżenie AI (5–8 min)

Na D1 pokazujemy kolejno: zaległość replikacji rośnie, ryzyko AI jest powyżej linii progu, w tabeli jest **AL-11**. Wolne miejsce na WAL prawie się jeszcze nie zmieniło, więc model ostrzega, zanim widać to na dysku. Usługa cały czas działa.

*Mówimy:* „Kilka minut temu łącze do ośrodka zapasowego przestało działać. Klienci niczego nie widzą, czas odpowiedzi i błędy są w normie. Zwykły alert AL-04 mówi tylko, że replika się opóźnia. Model mówi o skutku: ocenia na ponad 90%, że ta baza stanie w ciągu dziesięciu minut. Operator ma czas zareagować — przywracamy łącze.”

W terminalu 1 **Ctrl+C** — narzędzie, które odcięło łącze, przywraca je (komunikat `make: … Error 130` to zwykły skutek przerwania). Po ok. 15 s zaległość replikacji spada do zera i gaśnie AL-04. AL-11 gaśnie niecałą minutę po przywróceniu łącza, bo model patrzy też na ostatnie minuty — nie trzeba na to czekać. Po tych 15 s kontrola w terminalu 2:

```bash
make status
```

Replika znowu odbiera dane, a awarii nie było.

### Pokaz 2 — nagła awaria i przełączenie (8–12 min)

*Mówimy:* „Nagłej awarii żaden model nie przewidzi. Od tego jest ośrodek zapasowy.”

```bash
make chaos S=S5 ARGS="--po-awarii-s 5"
```

Na D1: pasek zapisów **BRAK**, po 20–30 s AL-01, po 35–40 s **AL-02 EdgeSiteDown**. Dopiero wtedy decyzja:

```bash
make failover REASON="AL-02 EdgeSiteDown"
```

Po ok. 5 s zapisy przyjmuje **DR**. Stary Edge wraca, ale nie dostaje ruchu:

```bash
docker compose start db-primary app-primary && scripts/gateway.sh state
```

Po chwili ryzyko AI znów rośnie do ok. 90%, a po minucie mogą wrócić AL-11 i AL-04. To nie jest nowa awaria usługi: stara baza nie ma już repliki, więc dziennik odkłada się na jej dysku. Ruch obsługuje DR.

*Mówimy:* „W testach powtórzyliśmy to 6 razy. Od awarii do działającej usługi mijało najwyżej 43,5 s, z czego większość to czekanie na pewny alarm. Nie zginął żaden potwierdzony zapis.”

### Pokaz 3 — skradziony klucz (12–14 min)

```bash
make test-sec
```

Trwa ok. 10 s. Pokazujemy sekcję **SEC-02**: klucz z serwera Edge może zapisać kopię, ale próba jej usunięcia kończy się odmową.

*Mówimy:* „Zakładamy najgorsze: ktoś przejął serwer i ma klucz do kopii. Może dopisywać pliki, a nawet ukryć kopie, ale magazyn przez siedem dni nie pozwoli usunąć starych wersji. W osobnym teście ukryliśmy wszystkie kopie i mimo to odtworzyliśmy bazę.”

## 4. Gdy coś nie zadziała

| Sytuacja | Co robimy |
|---|---|
| AL-11 zapalił się, zanim scenariusz odciął łącze | mówimy wprost, że to fałszywy alarm, i pokazujemy na D1, że łącze działa; dalej według planu — po odcięciu ryzyko i tak rośnie do ponad 90% |
| AL-11 nie pojawił się do 5. minuty | mówimy o tym wprost, pokazujemy wykres ryzyka ze slajdu 7 i przechodzimy do pokazu 2 |
| środowisko nie działa | nagranie zapasowe: ten sam pokaz z komentarzem |
| `make failover` odmawia (kod 2) | czytamy powód z ekranu — skrypt nie promuje repliki, gdy nie odetnie Edge; potem nagranie |
| zostało mniej czasu | pomijamy pokaz 3, wynik SEC-02 jest na slajdzie 4 |

## 5. Pytania, na które warto być gotowym

### Architektura i DR — Bartek, Kamil

- **Dlaczego przełączenie nie jest automatyczne?** Dwa ośrodki nie potrafią same rozstrzygnąć, czy padł sąsiad, czy tylko łącze. Automat mógłby zostawić dwie bazy przyjmujące zapisy. Człowiek podejmuje jedną decyzję, resztę robi skrypt w ok. 5 s.
- **Z czego składa się RTO?** Ok. 35 s to potwierdzenie awarii przez alert, ok. 5 s — przełączenie. Szybszy alert oznaczałby więcej fałszywych przełączeń.
- **Dlaczego RPO wynosi 0, skoro replikacja jest asynchroniczna?** Zero to wynik pomiaru, nie gwarancja. Przy sprawnym łączu replika jest zwykle o milisekundy za bazą główną (widać to w `make status`), a zapisy kontrolne idą co sekundę, więc w żadnej próbie nic nie zginęło. Zapis z ostatnich milisekund przed awarią mógłby zginąć. Gdy łącze nie działa, strata rośnie — po scenariuszu S1 było to 5 min 37 s.
- **Jak wrócić do Edge?** Procedurę opisujemy w dokumencie 06, ale nie ma jej w skrypcie. To zadanie Should, którego nie zrobiliśmy.
- **Czy to prawdziwa chmura?** Nie, laboratoryjna symulacja, dopuszczona przez standard przedmiotu. W prawdziwej chmurze zmieniłyby się adresy, sieć i magazyn S3; procedury zostałyby te same.

### Bezpieczeństwo — Krzysztof

- **Co, jeśli atakujący ma klucz break-glass?** Wtedy może skasować kopie. Zna go sam magazyn, a poza nim tylko skrypty uruchamiane przez operatora; aplikacje i bazy go nie dostają. W laboratorium leży jednak na laptopie. Przyjęliśmy to ryzyko świadomie (ADR-013).
- **Skoro klucz może ukryć kopie, jak je odzyskać?** Odtwarzamy bazę z wersji plików sprzed ataku: pgBackRest ma do tego opcję `--repo-target-time`, a wystarcza klucz odczytu. W teście trwało to 1,2 s na małej bazie. O ataku powiedział AL-07, po 7 min 10 s, bo baza nie mogła już odkładać dziennika zmian. Nie ćwiczyliśmy naprawy samego magazynu, żeby znów przyjmował kopie.
- **Które zagrożenie było najciekawsze?** T-22: magazyn kopii miał wewnętrzne API bez uwierzytelniania, którym dało się usunąć „niezmienną” kopię. Znaleźliśmy to w dowodzie wykonalności i odcięliśmy; pilnuje tego test SEC-12.
- **Co z hardeningiem kontenerów?** Kontenery nie są uprzywilejowane i mają limity, ale nie odebraliśmy im domyślnych uprawnień. Przegląd konfiguracji pokazuje to jako odstępstwo.
- **Skąd wiadomo, że kontrole coś wykrywają?** Wprowadziliśmy celowo błędy konfiguracji i wykryły je wszystkie 23 kontrole, które miały je zauważyć. Wcześniejsza wersja przeglądu kilka błędów przemilczała (D-14); znalazł to dopiero przegląd kodu.

### AI i monitoring — Mateusz

- **Po co AI, skoro wystarczy próg na wolne miejsce?** Bo w naszych awariach nie wystarczył. Reguła „mniej niż 10%” zadziałała w jednej z trzech, 55 s przed. W dwóch pozostałych dysk miał 17–25% wolnego jeszcze dwie sekundy przed zatrzymaniem bazy. Próg 30% ostrzegłby w 2 awariach z 3: 2 min 55 s i 1 min 45 s przed. Wyższego nie ustawimy, bo w zwykłej pracy bywa tylko 33% wolnego. Model ostrzegł w 3 z 3, w medianie 4 min 45 s przed.
- **Przecież AL-04 (opóźnienie replikacji) też odzywa się wcześnie. Co daje model?** To prawda: w końcowej ocenie AL-04 zadziałał 45–65 s po modelu, a w próbach pokazu 23–30 s po nim. Mówi jednak o czym innym: że replika jest w tyle i przy przełączeniu stracimy dane. Nie mówi, że sama baza zaraz stanie. Przewaga modelu to nie wyłączność na wczesny sygnał, tylko jedna liczba, która łączy 11 sygnałów i odpowiada na pytanie „czy to się skończy awarią”. W środowisku z jednym typem awarii doświadczony operator wyciągnąłby ten wniosek z samego AL-04.
- **Dlaczego model pokazuje ok. 30% ryzyka, gdy wszystko działa?** To jego poziom bazowy: uczył się na małym zbiorze i nie rozróżnia drobnych różnic w spokojnym ruchu. W dwugodzinnym teście bez awarii sięgało najwyżej 46%. Dlatego operator patrzy na przekroczenie progu 61%, a nie na samą liczbę.
- **Dlaczego nie osiągnęliście 5 minut?** Zabrakło 15 s w medianie. Model ostrzega ok. półtorej minuty po odcięciu łącza, a baza stawała po 5–9 min. Większość wyprzedzenia zależy więc od tego, jak szybko zapełnia się dysk. W osobnej serii z wolniejszą degradacją model ostrzegał ponad 10 minut przed awarią.
- **Czy model nie nauczył się po prostu waszego scenariusza?** Częściowo tak: zna jeden typ awarii i mówimy to wprost. Dlatego końcową ocenę zrobiliśmy na nowych przebiegach, także z wolniejszą degradacją niż w treningu.
- **Czy model daje fałszywe alarmy?** Model z M4 dawał: 5 w 3,5 h. Reagował na zamknięcie bezczynnego połączenia z bazą, bo w danych uczących taki spadek wypadł przypadkiem tuż przed awarią (D-12). Usunęliśmy ten sygnał i po ponownym treningu na tych samych przebiegach alarmów nie było. Limitu 2 na dobę to nie potwierdza: trzeba by ok. 44 h ruchu bez alarmu.
- **Dlaczego po awarii ryzyko spada i robi się zielone?** Model ocenia, czy działający Edge zaraz stanie. Gdy już stanął, znikają sygnały, na których model pracuje, i ta liczba nic nie znaczy. Wtedy liczą się AL-01 i AL-02.
- **Czy model może sam przełączyć ośrodki?** Nie. Tylko ostrzega, decyzja należy do człowieka.

### Zespół i proces — wszyscy

- **Kto co zrobił?** Deklaracje wkładu są w [`docs/deklaracje/`](deklaracje/). Każdy powinien umieć pokazać swoją część w repozytorium.
- **Czy korzystaliście z AI przy pisaniu kodu?** Tak, i widać to w repozytorium: prawie każdy commit ma w opisie współautora „Claude”. Za decyzje, przegląd i wyniki odpowiada zespół — warto przygotować po jednym przykładzie, co kto sprawdził albo zmienił.
- **Co zrobilibyście inaczej?** Test na czystej maszynie, przegląd działającego środowiska, próbę całego pokazu i przegląd kodu zrobilibyśmy wcześniej. Znalazły trzynaście usterek, których nie widział żaden test w CI.

## 6. Lista na dzień oddania (29.01.2027, 08:00)

- [ ] `main` zawiera wersję końcową, CI zielone
- [ ] cztery deklaracje wkładu podpisane i w repozytorium
- [ ] slajdy (PPTX i PDF) w `prezentacja/`, nagranie u dwóch osób
- [ ] uwagi z M6 poprawione i odnotowane w dokumencie 09
- [ ] jedna pełna próba z zegarem: 15 min bez pytań
