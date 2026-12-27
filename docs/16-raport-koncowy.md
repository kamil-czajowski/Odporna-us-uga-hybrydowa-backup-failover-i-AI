# 16. Raport końcowy

> **Projekt:** FENIKS — temat 07, „Odporna usługa hybrydowa: backup, failover i AI” · **Zespół:** temat_7 5CiAIN · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Na:** M6 (16.01.2027) i M7 (31.01.2027)

## 1. Wynik w skrócie

FENIKS to usługa zamówień dla małej firmy, która działa dalej po awarii swojego serwera i potrafi cofnąć uszkodzenie danych. Całość uruchamia się z repozytorium trzema poleceniami i działa na jednym laptopie. „Chmura” jest laboratoryjną symulacją, a wszystkie dane są syntetyczne.

| Cel | Wynik pomiaru | Ocena |
|---|---|---|
| Powrót usługi po awarii ośrodka w ≤ 5 min | 38–44 s w 6 przebiegach | spełniony |
| Utrata danych przy nagłej awarii ≤ 30 s | 0 utraconych zapisów w 6 przebiegach | spełniony |
| Odtworzenie uszkodzonych danych w ≤ 30 min | 19–26 s w 6 przebiegach, suma kontrolna zgodna za każdym razem | spełniony |
| Kopii nie da się usunąć kluczem z przejętego serwera | magazyn odmawia usunięcia; po ukryciu wszystkich kopii baza odtworzyła się ze starszych wersji plików | spełniony |
| Środowisko od zera w ≤ 15 min | 2 min 16 s na pustym Dockerze (arm64) | spełniony; na x86_64 sprawdzony tylko w emulacji |
| Ostrzeżenie AI co najmniej 5 min przed awarią (mediana) | 4 min 45 s w 3 awariach (prosty próg: 55 s w jednej z trzech) | niespełniony, brakuje 15 s |
| Najwyżej 2 fałszywe alarmy AI na dobę | 5 w 3,5 h; po poprawce modelu 0 na tych samych danych | niespełniony; po poprawce za mało danych na potwierdzenie |

Szczegóły i dowody: [dokument 09, rozdział 10](09-plan-testow.md#10-wyniki-końcowe).

## 2. Problem i rozwiązanie

Fikcyjna ACME Hurtownia ma system zamówień na jednym serwerze w biurze. Awaria serwera, łącza albo błąd człowieka zatrzymuje sprzedaż, a jedyna kopia nigdy nie była odtwarzana.

Odpowiadamy na trzy różne zdarzenia trzema różnymi mechanizmami:

| Zdarzenie | Mechanizm | Dlaczego osobny |
|---|---|---|
| serwer w biurze przestaje działać | ciągła replikacja do ośrodka zapasowego i przełączenie jednym poleceniem | trwa sekundy, ale kopiuje też błędy |
| ktoś niszczy dane (błąd albo ransomware) | zaszyfrowane kopie w magazynie, który nie pozwala ich usunąć, i odtworzenie do chwili sprzed szkody | działa wolniej, ale cofa czas |
| coś psuje się powoli | model AI ostrzega, zanim usługa padnie | daje czas na reakcję, zanim potrzebne są dwa pierwsze |

## 3. Architektura

```mermaid
flowchart TB
    K["Klienci"] -->|HTTPS| GW["Brama HAProxy"]
    subgraph EDGE["Edge — biuro"]
        A1["Usługa zamówień"] --> D1[("PostgreSQL")]
    end
    subgraph DR["Cloud/DR — zapas"]
        A2["Usługa zamówień"] --> D2[("PostgreSQL<br/>replika")]
        S3[("Magazyn kopii<br/>Object Lock 7 dni")]
    end
    GW --> A1
    GW -.->|po przełączeniu| A2
    D1 ==>|"replikacja, TLS"| D2
    D1 ==>|"WAL i kopie, szyfrowane"| S3
    EDGE -.->|metryki| M["Prometheus, Grafana, predyktor AI"]
    DR -.->|metryki| M
```

- **Jedna droga między ośrodkami** — symulowane łącze WAN. Dzięki temu odcięcie łącza naprawdę odcina replikację i kopie.
- **Przełączenie półautomatyczne.** Alert mówi, że Edge nie działa; decyzję podejmuje człowiek; skrypt odcina Edge, promuje replikę i sprawdza usługę. Bez potwierdzonego odcięcia skrypt odmawia, bo dwie bazy przyjmujące zapisy byłyby gorsze niż przerwa.
- **Pełny pokaz to 18 kontenerów i ok. 1,4 GB pamięci.**

Diagram logiczny, przepływy danych i granice zaufania: [dokument 03](03-architektura.md). Decyzje z uzasadnieniem: [dokument 11](11-dziennik-decyzji.md).

## 4. Bezpieczeństwo

Model zagrożeń obejmuje 22 zagrożenia ([dokument 04](04-model-zagrozen.md)). Najważniejsze zabezpieczenia:

- **kopie odporne na przejęcie serwera** — oddzielne klucze zapisu i odczytu, Object Lock na 7 dni, szyfrowanie po stronie bazy;
- **najmniejsze uprawnienia** — rola aplikacji nie może usuwać danych ani zmieniać schematu; każdy kontener dostaje tylko swoje sekrety;
- **TLS** między klientem a bramą, między bazami i do magazynu kopii, z lokalnym urzędem certyfikacji;
- **segmentacja** — na hoście otwarte są trzy porty, tylko na `127.0.0.1`;
- **ślad działań** — skrypty przełączenia i odtworzenia zapisują kto, kiedy, co i z jakim wynikiem.

Dowód wykonalności ujawnił zagrożenie, którego nie było w pierwszym modelu (T-22): magazyn kopii udostępniał wewnętrzne API bez uwierzytelniania i można było nim usunąć „niezmienną” kopię. Zablokowaliśmy je, a test SEC-12 pilnuje, żeby nie wróciło.

Sprawdziliśmy też przejęcie klucza do kopii (T-03). Klucz nie usunie starych wersji plików, ale może je ukryć, i wtedy zwykłe odtworzenie nie działa. W teście ukryliśmy tak wszystkie kopie. Baza odtworzyła się ze starszych wersji w 1,2 s, bez utraty zamówień, a alert AL-07 zgłosił problem po 7 min 10 s ([dowód](../evidence/SEC/2026-12-27T17-02-43Z-kopia-po-ataku/README.md)).

Stan końcowy sprawdza [przegląd konfiguracji](15-przeglad-konfiguracji.md): 47 kontroli działającego środowiska, 42 zgodne, 5 znanych odstępstw, 0 niezgodności.

## 5. Monitoring i AI

Jeden dashboard (D1) odpowiada na pytania operatora: który ośrodek działa, czy replika nadąża, jak stara jest ostatnia kopia i czy da się ją odtworzyć, jakie jest ryzyko awarii. Osiem reguł alertów, wszystkie wywołane na żywo w testach.

Model AI (gradient boosting na 11 sygnałach z Prometheusa) co 15 s szacuje ryzyko, że ośrodek Edge przestanie działać w ciągu 10 minut. Porównujemy go z prostą metodą progową.

Końcową ocenę zrobiliśmy na nowych przebiegach, których model wcześniej nie widział:

- **Model wykrył 3 awarie z 3, w medianie 4 min 45 s przed zatrzymaniem bazy.** Do celu zabrakło 15 s. Prosty próg wykrył jedną awarię, 55 s przed.
- **Zysk nad zwykłym alertem jest mniejszy, niż sugeruje to porównanie.** Alert o opóźnieniu replikacji (AL-04) odzywał się 45–65 s po modelu, a w próbach pokazu 23–30 s po nim. Model daje więc zwykle najwyżej ok. minuty i jasny wniosek „ta baza zaraz stanie”.
- **Były fałszywe alarmy.** Model z M4 zgłosił 5 w 3,5 h spokojnej pracy, przez co precyzja okien wyszła 0,43 zamiast 0,7. Reagował na zamknięcie bezczynnego połączenia z bazą (D-12). Po usunięciu tego sygnału i ponownym treningu na tych samych danych nie było ani jednego, a wyprzedzenie zostało bez zmian.
- **Limitu 2 alarmów na dobę nie potwierdziliśmy.** Wymagałoby to ok. 44 h ruchu bez alarmu.

Dane, metoda, wyniki i ograniczenia: [dokument 08](08-ai-ml.md).

## 6. Testy i usterki

- **Kampania DR:** 6 przebiegów DR-01 i 6 przebiegów DR-02, każdy na świeżym środowisku, wszystkie zaliczone. Do tego test bezpieczeństwa SEC-09 (brak split-brain) w każdym przebiegu DR-01.
- **Bezpieczeństwo:** 40 kontroli na żywo zaliczonych, jedna pominięta — zakresy uprawnień kluczy API (Should, niezrobione).
- **Pokazy:** skrypt przeszedł na działającym środowisku cały scenariusz [audytu M6](../evidence/M6/2026-12-27T15-49-19Z/README.md) i [obrony M7](../evidence/M7/2026-12-27T16-16-59Z/README.md), z tymi samymi poleceniami, ale bez przerw na mówienie. Próba z ludźmi i zegarem jest jeszcze przed zespołem.
- **Usterki:** dziewiętnaście, wszystkie zamknięte ([lista](09-plan-testow.md#9-lista-usterek-i-działań-korygujących)).

Osiem usterek znalazło dopiero uruchomienie na czystym albo działającym środowisku, choć CI było zielone. Dwa przykłady: `make up` nie uruchamiał monitoringu na świeżej maszynie, a na laptopie autora działał tylko dzięki plikowi ustawień z wcześniejszego pokazu. Odtworzenie bazy w środowisku pokazowym przerywało się z braku miejsca na mały wolumen WAL, choć w zwykłym środowisku przeszło 6 testów na 6.

Pięć kolejnych znalazł przegląd kodu tuż przed audytem. W trzech z nich narzędzie kontrolne milczało albo pokazywało stary, dobry wynik zamiast zgłosić problem. Zatrzymana sonda nie zapalała żadnego alertu, a przegląd konfiguracji nie zauważał zatrzymanej usługi ([próba przed poprawką i po niej](../evidence/przeglad-kodu/2026-12-27T15-26-02Z/README.md)).

## 7. Ograniczenia i rzeczy niezrealizowane

**Ograniczenia wyników**

- „Chmura” to kontenery na tym samym laptopie. Czasy nie obejmują prawdziwej sieci rozległej ani awarii całego komputera.
- RPO = 0 dotyczy nagłej awarii przy sprawnym łączu. Gdy najpierw pada łącze, a potem Edge, giną zapisy z czasu odcięcia: w próbie z 12.12.2026 było to 5 min 37 s.
- Model AI zna jeden typ awarii, uczył się bez ruchu użytkowników, a próba jest mała.
- Na prawdziwym procesorze x86_64 nikt jeszcze środowiska nie uruchomił. Obrazy dla niego działają w emulacji na arm64.
- W testach DR operatora zastępuje skrypt, który reaguje od razu po alercie. Człowiek potrzebuje więcej czasu na decyzję.

**Ryzyka, które zostają**

- **Hasło do kopii leży w jednym miejscu.** Bez niego kopii nie da się odczytać, a depozytu poza laptopem nie ma (T-17, SR-06). Ocena 10 przy progu 9.
- **O zbyt starej kopii nie mówi żaden alert.** Wiek kopii i wynik testu odtworzenia widać tylko na dashboardzie (T-13). Ocena 10 przy progu 9.
- **Magazyn kopii nie zapisuje, kto z niego korzystał.** Próba usunięcia kopii nie zostawia śladu po jego stronie (SR-10).
- **Po przełączeniu nie powstają nowe kopie.** Baza w ośrodku zapasowym odkłada do magazynu tylko dziennik zmian (WAL), bez kopii pełnych i różnicowych. Restart jej kontenera zatrzymuje także to, a żaden alert tego nie zgłosi.

**Zaplanowane jako dodatkowe (Should) i niezrobione**

| Element | Skutek |
|---|---|
| powrót do Edge jednym poleceniem (US-27, DR-05) | po przełączeniu powrót wymaga ręcznej procedury albo nowego środowiska |
| zakresy uprawnień kluczy API (US-60) | każdy ważny klucz może czytać i tworzyć zamówienia |
| odebranie kontenerom domyślnych uprawnień (US-31) | odstępstwo K-10 w przeglądzie |
| centralne logi (US-65), powiadomienia e-mail (US-67), dashboardy D2–D4 (US-66) | alerty widać tylko w Grafanie i Prometheusie, logi giną z kontenerem |
| odtworzenie po utracie obu ośrodków (US-62, DR-03), codzienny test kopii (US-63, DR-06), przerwa łącza (US-46, DR-04) | procedury opisane, bez wyniku testu |
| skan podatności obrazów (US-69) | nie wiemy, jakie znane podatności mają użyte obrazy |

**Świadomie poza zakresem (Won't):** automatyczne przełączanie, prawdziwa chmura, dodatkowe scenariusze i metody AI, testy wydajności pod obciążeniem — uzasadnienie w [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2). Oba ryzyka powyżej progu wymagają zgody zespołu — opisuje je [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium).

## 8. Wnioski

1. **Zmierzone RTO to głównie czekanie na pewność.** Z ok. 40 s przerwy samo przełączenie trwa ok. 5 s. Resztę zajmuje potwierdzenie, że to naprawdę awaria.
2. **Replika nie jest kopią.** Uszkodzenie danych trafia do repliki w ułamku sekundy. Bez osobnych, niezmiennych kopii i odtwarzania do punktu w czasie projekt nie chroniłby przed błędem człowieka.
3. **Kopia, której nikt nie odtworzył, jest tylko nadzieją.** Każdy test DR-02 kończy się porównaniem sumy kontrolnej danych i dopiero to uznajemy za sukces.
4. **Dobry wynik modelu trzeba podejrzewać.** Pierwsza wersja miała świetne metryki, bo nauczyła się efektu ubocznego laboratorium. Wykryła to analiza ważności cech, nie test. Drugi taki sygnał, liczba połączeń z bazą, wyszedł dopiero w długim przebiegu bez awarii (D-12).
5. **Dokumentacja starzeje się szybciej niż kod.** Przegląd przed audytem znalazł opisy elementów, których nigdy nie zbudowaliśmy. Dlatego checklistę sprawdza skrypt na działającym środowisku.

## 9. Zespół

| Osoba | Rola | Deklaracja wkładu |
|---|---|---|
| Bartek Wadas | Lider / architekt | [deklaracja](deklaracje/wadas.md) |
| Kamil Czajowski | Cloud / DevOps | [deklaracja](deklaracje/czajowski.md) |
| Krzysztof Sypniewski | Security Engineer | [deklaracja](deklaracje/sypniewski.md) |
| Mateusz Niejadlik | AI / Monitoring | [deklaracja](deklaracje/niejadlik.md) |

Przy kodzie i dokumentacji korzystaliśmy z asystenta AI (Claude), co widać w opisach commitów. Zakres opisuje każdy w swojej deklaracji.

## 10. Jak to uruchomić

```bash
make init && make up && make seed
```

Wymagania i szczegóły: [dokument 12](12-srodowisko-i-powtarzalnosc.md). Pełny pokaz krok po kroku: [M6-audyt.md](M6-audyt.md) i [M7-obrona.md](M7-obrona.md).
