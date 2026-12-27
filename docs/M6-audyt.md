# M6 — audyt techniczny: przebieg i przygotowanie

> **Odbiór:** sobota 16.01.2027, 08:00–11:00, sala PN 4p, stacjonarnie · **Artefakty:** do czwartku 14.01.2027, 08:00 (48 h przed spotkaniem) ·
> **Zakres według planu przedmiotu:** odbiór prototypu i przegląd konfiguracji ·
> **Próba tego scenariusza:** 27.12.2026, wszystkie kroki przeszły ([oś czasu i zrzuty D1](../evidence/M6/2026-12-27T15-49-19Z/README.md))

## 1. Co pokazujemy

Pełny pokaz na jednym stosie (`make demo`), ok. 20 min. Czas na zespół ustala prowadzący — wariant skrócony jest w rozdziale 5.

| Część | Czas | Co udowadnia | Kto mówi (propozycja, jak w planie M5) |
|---|---|---|---|
| A. Środowisko od zera i stan systemu | 2 min | powtarzalność: INT-02 w 2 min 16 s, limit 15 min | Bartek |
| B. Przegląd konfiguracji na żywo | 3 min | 47 kontroli działającego środowiska, 0 niezgodności | Krzysztof |
| C. Zamówienie od klienta do kopii | 2 min | TLS, klucz API, replikacja | Kamil |
| D. Uszkodzenie danych i cofnięcie | 3 min | DR-02: dane sprzed incydentu, zgodna suma kontrolna | Krzysztof |
| E. Narastająca awaria i ostrzeżenie AI | 8 min | AL-11 przed awarią (AI-02) | Mateusz |
| F. Przełączenie na ośrodek zapasowy | 2 min | DR-01, brak split-brain (SEC-09) | Kamil |

Ekran prowadzi jedna osoba na swoim laptopie: {{kto prowadzi ekran}}. Każdy mówi o swojej części.

## 2. Przygotowanie

### Do 14.01.2027, 08:00

- [ ] zmiany z gałęzi końcowej są w `main`, CI jest zielone
- [ ] **INT-02 na najsłabszym laptopie zespołu** — jedno polecenie, nie rusza istniejących kontenerów ani wolumenów:

  ```bash
  git switch main && git pull && make test-int02
  ```

  Wynik zapisze się w `evidence/INT-02/<czas>/`. Do tej pory test przeszedł na laptopie arm64: na zwykłych obrazach i, w emulacji, na obrazach amd64. **Na prawdziwym procesorze x86_64 nikt go jeszcze nie uruchomił** — jeśli ktoś ma taki laptop, to właśnie na nim warto go zrobić.
- [ ] próba generalna całego pokazu na laptopie, z którego będzie prowadzony
- [ ] osoba odpowiedzialna za bezpieczeństwo przeczytała [przegląd konfiguracji](15-przeglad-konfiguracji.md) i uzupełniła rozdział 7

### W dniu audytu, co najmniej 25 min przed wejściem

```bash
git switch main && git pull
```

```bash
make init
```

```bash
make demo
```

`make demo` **usuwa wolumeny laboratorium FENIKS**, stawia 18 kontenerów i ładuje 5000 zamówień (ok. 1 min, gdy obrazy są już pobrane). Predyktor potrzebuje 15 min historii metryk, dlatego część E zaczynamy najwcześniej 15 min po tym poleceniu.

```bash
make verify
```

`make verify` robi próbne odtworzenie kopii — bez tego kontrola K-41 zgłosi brak wyniku na dashboardzie.

- [ ] Grafana: <http://127.0.0.1:3000/d/feniks-d1?from=now-15m&to=now&refresh=5s>, login `admin`, hasło w `secrets/grafana_admin_password`
- [ ] na D1: ośrodek **EDGE**, ryzyko AI poniżej linii progu (30–45% to normalny poziom), tabela alertów pusta
- [ ] zasilacz podłączony, usypianie wyłączone, powiadomienia wyciszone
- [ ] pod ręką: nagranie zapasowe i otwarty [dokument 15](15-przeglad-konfiguracji.md)

## 3. Przebieg krok po kroku

Potrzebne są **dwa terminale** w katalogu repozytorium: pierwszy na części A–E, drugi na część F, bo scenariusz S1 zajmuje pierwszy jeszcze 3 minuty po awarii. W pierwszym raz na początku:

```bash
B=https://localhost:8443/api/v1; api() { curl -s -w '\nHTTP %{http_code}\n' --cacert secrets/pki/ca.crt -H "X-API-Key: $(cat secrets/api_key_loadgen)" -H 'Content-Type: application/json' "$@"; }
```

### A. Środowisko (2 min)

Pokazujemy [wynik INT-02](../evidence/INT-02/) — klon repozytorium, sekrety, obrazy, start, dane i test end-to-end na pustym Dockerze — a potem działający system:

```bash
make status
```

*Mówimy:* „Całe środowisko powstaje z repozytorium trzema poleceniami. Tu widać oba ośrodki, stan bramy, replikację i ostatnią kopię.”

### B. Przegląd konfiguracji (3 min)

```bash
make audit
```

Trwa ok. 15 s. Na końcu widać podsumowanie: zgodne, odstępstwa, niezgodne. Omawiamy trzy odstępstwa, o które najłatwiej zapytać: K-10 (brak `cap_drop`), K-34 (brak logu dostępu do S3), K-43 (brak centralnych logów) — [uzasadnienia](15-przeglad-konfiguracji.md#4-odstępstwa).

*Mówimy:* „Skrypt pyta działające kontenery, bazę i magazyn, a nie pliki. Sprawdziliśmy też, że umie zawieść: celowo wprowadzone błędy wykryły wszystkie 23 kontrole, które miały je zauważyć.”

### C. Zamówienie od klienta do ośrodka zapasowego (2 min)

Bez klucza — odmowa `401`:

```bash
curl -s -o /dev/null -w 'HTTP %{http_code}\n' --cacert secrets/pki/ca.crt $B/orders
```

Z kluczem — `201` i numer zamówienia:

```bash
api -d '{"customer_id": 1, "items": [{"sku": "BHP-0001", "quantity": 2}]}' $B/orders
```

To samo zamówienie w bazie ośrodka zapasowego:

```bash
docker compose exec -T -u postgres db-replica psql -X -d orders -c "select id, status, total, created_at from orders order by id desc limit 1"
```

### D. Uszkodzenie danych i cofnięcie (3 min)

```bash
make chaos S=S6
```

Suma kontrolna przestaje się zgadzać:

```bash
python3 scripts/seed.py --verify
```

Numer szkodliwej transakcji z logu wstrzyknięć i odtworzenie tuż sprzed niej:

```bash
L=$(ls -t chaos/runs/*-S6/wstrzykniecia.jsonl | head -1); XID=$(grep -o '"xid":"[0-9]*"' "$L" | tail -1 | tr -dc 0-9); T=$(grep -o '"t_target":"[^"]*"' "$L" | tail -1 | cut -d'"' -f4); echo "xid=$XID czas=$T"
```

```bash
make restore XID=$XID INCIDENT="$T"
```

```bash
python3 scripts/seed.py --verify
```

*Mówimy:* „Odtwarzamy do osobnej instancji kluczem tylko do odczytu, sprawdzamy dane i dopiero wtedy podmieniamy bazę. Usługa zatrzymuje się na kilkanaście sekund. Po przywróceniu suma kontrolna znowu się zgadza.”

### E. Narastająca awaria i ostrzeżenie AI (8 min)

Najwcześniej 15 min po `make demo`. Zaraz po części D ryzyko AI może na kilkanaście sekund skoczyć ponad próg, bo baza i replika startowały od nowa. AL-11 czeka minutę na potwierdzenie, więc się wtedy nie zapala.

```bash
make chaos S=S1 ARGS="--seed 2000 --przed-s 60 --degradacja-s 300 420"
```

| Czas od startu | Co widać na D1 | Co mówimy |
|---|---|---|
| 0–60 s | wszystko zielone | stan normalny |
| 1 min | odcięcie łącza; rośnie zaległość replikacji | ośrodek zapasowy i magazyn kopii przestały odbierać dane |
| ok. 1,5 min | ryzyko AI przekracza próg | model widzi zmianę w metrykach, nie w logu scenariusza |
| ok. 2,5–3 min | **AL-11** — ostrzeżenie predykcyjne, niedługo potem AL-04 (opóźnienie replikacji) | AL-04 mówi, że replika jest w tyle; model — że ta baza za kilka minut stanie. Operator mógłby teraz przywrócić łącze |
| od ok. 3 min | zaczyna spadać wolne miejsce na WAL | model ostrzegł, zanim było to widać na dysku |
| ok. 6–8 min | awaria bazy Edge, potem AL-01 i AL-02 | dopiero teraz odzywają się alerty o niedostępnej usłudze |

Czekając na awarię, omawiamy wyniki AI ([dokument 08, rozdział 10](08-ai-ml.md#10-wyniki)) i to, czego model nie potrafi: zna jeden typ awarii, a próba jest mała.

### F. Przełączenie (2 min)

Gdy w tabeli alertów jest **AL-02 EdgeSiteDown**, w drugim terminalu:

```bash
make failover REASON="AL-02 EdgeSiteDown po S1"
```

Stary Edge wraca, ale nie dostaje ruchu:

```bash
docker compose start app-primary && scripts/gateway.sh state
```

*Mówimy:* „Skrypt najpierw odcina Edge, potem promuje replikę — bez potwierdzonego odcięcia odmawia. Po scenariuszu S1 replika nie ma zapisów z czasu odcięcia łącza, więc tu utrata danych to kilka minut. Przy nagłej awarii, w testach DR-01, nie zginął żaden potwierdzony zapis.”

Na koniec pokazujemy tabelę wyników ([dokument 09, rozdział 10](09-plan-testow.md#10-wyniki-końcowe)) i listę usterek ([rozdział 9](09-plan-testow.md#9-lista-usterek-i-działań-korygujących)).

## 4. O co może zapytać prowadzący

| Pytanie | Krótka odpowiedź | Gdzie |
|---|---|---|
| Czy „chmura” jest prawdziwa? | Nie. To drugi zestaw kontenerów w osobnych sieciach; łącze między ośrodkami przechodzi przez symulator WAN. Standard przedmiotu dopuszcza symulację. | [03](03-architektura.md), ADR-001 |
| Dlaczego przełączenie nie jest automatyczne? | Przy dwóch ośrodkach system nie odróżni awarii Edge od awarii łącza. Automat mógłby uruchomić dwie bazy przyjmujące zapisy. Decyzję podejmuje człowiek, resztę robi skrypt. | [ADR-006](11-dziennik-decyzji.md) |
| Co, jeśli ktoś przejmie serwer Edge? | Ma klucz zapisu do kopii. Nie usunie ich, bo Object Lock blokuje to przez 7 dni (SEC-02), ale może je ukryć. Sprawdziliśmy to: po ukryciu wszystkich kopii odtworzyliśmy bazę ze starszych wersji plików, a AL-07 zapalił się po 7 min 10 s. | [06, rozdział 5](06-backup-i-dr.md#5-kopie-zapasowe), [dowód](../evidence/SEC/2026-12-27T17-02-43Z-kopia-po-ataku/README.md) |
| Kto może obejść Object Lock? | Klucz break-glass. Zna go magazyn i leży na laptopie, skąd używają go skrypty operatora; aplikacje i bazy go nie dostają. To ryzyko przyjęte w ADR-013; w produkcji leżałby poza siecią. | [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium) |
| Dlaczego kontenery nie mają `cap_drop`? | To zadanie Should, którego nie zrobiliśmy. Wiemy o tym, przegląd pokazuje to jako odstępstwo. | [15](15-przeglad-konfiguracji.md#4-odstępstwa) |
| Skąd wiadomo, że kopie działają? | Każdy test DR-02 i każde `make verify` odtwarza kopię i porównuje sumę kontrolną danych. | [06](06-backup-i-dr.md) |
| Dlaczego po awarii ryzyko AI spada i robi się zielone? | Model ocenia, czy działający Edge zaraz stanie. Gdy już stanął, znikają sygnały, na których model pracuje, i ta liczba nic nie znaczy. Wtedy liczą się AL-01 i AL-02. | [08](08-ai-ml.md) |
| Jakie są znane braki? | Powrót do Edge (failback), centralne logi, powiadomienia e-mail, skan podatności obrazów. Wszystkie są w Should lub Won't. | [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2) |

## 5. Gdy coś nie zadziała albo jest mniej czasu

| Sytuacja | Co robimy |
|---|---|
| Mniej niż 20 min na zespół | części A, B, D i F na żywo (przed F zamiast S1 uruchamiamy `make chaos S=S5 ARGS="--po-awarii-s 5"`, awaria jest po kilku sekundach). Łącze wtedy działa, więc podajemy powód `REASON="AL-02 EdgeSiteDown"` i nie mówimy o utracie kilku minut danych. Część E z nagrania |
| `make demo` nie wstaje | `docker compose ps`, potem `make demo` jeszcze raz; jeśli dalej nie działa — nagranie i dowody z `evidence/` |
| AL-11 zapalił się przed odcięciem łącza | mówimy wprost: fałszywy alarm. Taki przypadek znaleźliśmy w testach i poprawiliśmy (usterka D-12); scenariusz prowadzimy dalej |
| Ryzyko AI nie rośnie po odcięciu łącza | sprawdzić, czy minęło 15 min od startu; AL-04 i AL-02 działają niezależnie od AI, więc pokaz przełączenia idzie dalej |
| `make failover` odmawia (kod 2) | tak ma być, gdy replika nie działa albo Edge nie dał się odciąć — czytamy powód z ekranu; to zabezpieczenie, nie błąd |
| `make audit` pokazuje NIEZGODNE | czytamy szczegół kontroli; najczęstsza przyczyna to zatrzymana usługa (K-47) |
| `make audit` pokazuje 6 odstępstw zamiast 5 | pominęliśmy `make verify`, więc na dashboardzie brakuje wyniku testu odtworzenia (K-41); uruchamiamy je i powtarzamy przegląd |

## 6. Po audycie

- [ ] uwagi prowadzącego trafiają na listę usterek (dokument 09, rozdział 9) z właścicielem i terminem przed 29.01.2027
- [ ] kolejny pokaz zawsze od `make demo` — po przełączeniu Edge jest odcięty
