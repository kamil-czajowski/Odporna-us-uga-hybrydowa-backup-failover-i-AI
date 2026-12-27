# 01. Karta projektu

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Lider/architekt · **Status:** wersja końcowa (M7)

| Pole | Wartość |
|---|---|
| Przedmiot | Projekt Zespołowy: Bezpieczna Infrastruktura Hybrydowa z AI (PZBI), WSTI w Katowicach, semestr 5, 2026/2027 |
| Numer i tytuł tematu | **07 — Odporna usługa hybrydowa: backup, failover i AI** |
| Nazwa robocza | FENIKS — odporna usługa zamówień |
| Nazwa zespołu | temat_7 5CiAIN |
| Repozytorium | [kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI) |
| Tablica backlogu | [GitHub Projects: FENIKS — backlog](https://github.com/users/kamil-czajowski/projects/1) (kolumny: Backlog → Sprint → W toku → Przegląd → Gotowe) |

## 1. Skład zespołu i role

| Rola | Osoba | Odpowiedzialność w projekcie | Zastępca |
|---|---|---|---|
| Lider / architekt | Bartek Wadas | backlog i harmonogram, architektura i diagramy, integracja, usługa zamówień, brama HAProxy, dokumentacja, prezentacja | Cloud / DevOps |
| Cloud / DevOps | Kamil Czajowski | Docker Compose i sieci, symulacja WAN, replikacja PostgreSQL, pgBackRest, failover, CI, scenariusze awarii | Lider / architekt |
| Security Engineer | Krzysztof Sypniewski | model zagrożeń, PKI/TLS, role i uprawnienia, sekrety, magazyn kopii, test integralności, odtwarzanie PITR, testy bezpieczeństwa, reguły alertów | AI / Monitoring |
| AI / Monitoring | Mateusz Niejadlik | Prometheus, Grafana, dashboard D1, dane i model AI, alert predykcyjny, pomiary i analiza RTO/RPO | Security Engineer |

Każda osoba odpowiada za swój obszar i zastępuje inną rolę. Wkład każdej osoby dokumentują deklaracja wkładu ([szablon](szablony/deklaracja-wkladu.md)), przypisania zadań w GitHub Issues i historia repozytorium.

## 2. Problem biznesowy

**ACME Hurtownia sp. z o.o.** (firma fikcyjna) sprzedaje artykuły biurowe i przemysłowe klientom B2B. Zatrudnia 25 osób i realizuje ok. 300 zamówień dziennie (w szczycie ok. 40 na godzinę, średnia wartość zamówienia ok. 1200 zł). System zamówień — aplikacja webowa z bazą PostgreSQL — działa na jednym serwerze w biurze. Klienci B2B składają zamówienia przez API, handlowcy przez aplikację wewnętrzną.

Stan obecny:

- jeden serwer to pojedynczy punkt awarii: zasilanie, dysk, płyta główna, łącze internetowe biura;
- kopia zapasowa to nocny zrzut bazy na dysk USB, który leży obok serwera i nigdy nie był testowany;
- brak monitoringu — o awarii firma dowiaduje się od klientów;
- nikt nie wie, ile trwałoby odtworzenie (RTO) ani ile zamówień zostałoby utraconych (RPO);
- rośnie zagrożenie ransomware w sektorze MŚP, a obecna kopia jest dostępna z tego samego serwera.

**Uproszczona analiza wpływu na biznes (BIA).** Godzina niedostępności w szczycie to ok. 40 zamówień, czyli ok. 48 tys. zł obrotu zagrożonego utratą (część klientów zamówi u konkurencji), do tego kary z umów SLA z kluczowymi klientami i koszt ręcznego odtwarzania zamówień z e-maili. Odtworzenie z nocnej kopii oznacza utratę nawet całego dnia pracy (ok. 300 zamówień).

**Oczekiwanie właściciela:** po awarii serwera sprzedaż wraca w ciągu kilku minut, utrata danych liczona jest w sekundach, firma jest odporna na ransomware i błąd człowieka, a wszystko to potwierdzają pomiary — bez kupowania drugiego serwera do biura.

## 3. Cel projektu

Zaprojektować, zbudować i udokumentować hybrydowe rozwiązanie ciągłości działania usługi zamówień: ośrodek lokalny (Edge) plus środowisko zapasowe w chmurze (Cloud/DR, w laboratorium symulowane), z replikacją, niezmiennymi kopiami, procedurami przełączenia i odtworzenia, monitoringiem oraz modułem AI wczesnego ostrzegania — i zmierzyć osiągane RTO/RPO.

Cele mierzalne (stan: [rozdział 10](#10-mierniki-sukcesu-kpi)):

1. **Awaria ośrodka Edge:** przywrócenie usługi w środowisku zapasowym w ≤ 5 min (RTO; część techniczna procedury ≤ 60 s) przy utracie danych ≤ 30 s (RPO).
2. **Uszkodzenie logiczne danych** (ransomware w bazie, błędne `UPDATE`/`DELETE`): odtworzenie do punktu w czasie w ≤ 30 min, utrata danych sprzed incydentu ≤ 5 min.
3. **Dowody:** co najmniej 3 powtórzenia (docelowo 5) każdego z dwóch testów odbiorczych (DR-01 przełączenie, DR-02 odtworzenie) z automatycznie zmierzonymi czasami.
4. **Wczesne ostrzeganie AI:** alert predykcyjny z medianą wyprzedzenia ≥ 5 min dla awarii narastających, o co najmniej 2 min wcześniej niż metoda progowa, przy ≤ 2 fałszywych alarmach na dobę.
5. **Bezpieczeństwo kopii:** kopie szyfrowane, niezmienne (wersjonowanie + Object Lock), z oddzielnymi poświadczeniami i testem odtworzenia na żądanie (codzienny niezrealizowany, US-63).

## 4. Odbiorcy

- **Główny:** właściciel lub administrator IT małej firmy z serwerem lokalnym, który potrzebuje ciągłości działania bez budowy drugiej serwerowni.
- **Pośredni:** firma usługowa IT (MSP) obsługująca wielu takich klientów — rozwiązanie jest powtarzalne i opisane jako kod.
- **W projekcie:** prowadzący w roli Product Ownera — odbiory M2–M7.

## 5. Zakres MVP

Po M2 zakres podzieliliśmy na Must, Should i Won't ([ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2)). Stan zadań: [dokument 10](10-backlog-i-harmonogram.md#4-backlog).

### W zakresie MVP (Must)

Wszystkie punkty są zrealizowane.

1. Usługa zamówień (REST API + PostgreSQL) w ośrodku Edge, na danych syntetycznych, z uwierzytelnianiem kluczem API.
2. Ośrodek zapasowy Cloud/DR: replika bazy (hot standby) i instancja usługi w trybie warm standby; ruch Edge↔DR wyłącznie przez tunel `vpn-link`.
3. Kopie zapasowe: pełne, różnicowe i ciągła archiwizacja WAL do magazynu S3 w Cloud/DR — szyfrowane, niezmienne, z oddzielnymi poświadczeniami.
4. Odtworzenie z kopii do punktu w czasie (RB-02), test integralności kopii na żądanie (RB-05) oraz przełączenie ruchu na środowisko zapasowe z ochroną przed split-brain (RB-01) — skrypty i runbooki.
5. Monitoring obu ośrodków: metryki, dashboard „Ciągłość działania”, alerty reaktywne.
6. Alert predykcyjny AI na podstawie pogarszających się metryk dostępności, porównany z metodą progową B0.
7. Dokumentacja RTO/RPO na podstawie pomiarów: DR-01 i DR-02, co najmniej po 3 przebiegi.

### Dodatki podnoszące ocenę (Should)

Częściowo powstały: SEC-03 (w `make test-sec`), SEC-08 (w `make audit`), `make verify` i `make test-dr`, alert AL-16, akcje CI przypięte do SHA, DR-01 i DR-02 po 6 przebiegów zamiast 3, test fałszywych alarmów AI-03 (US-70). Niezrealizowane:

- testy DR-03…DR-05 (US-46) oraz SEC-05, SEC-07 i SEC-11 (US-64);
- codzienny test odtworzenia (US-63), RB-03 (US-62), powrót do Edge RB-04 (US-27);
- Loki (US-65), Alertmanager i Mailpit (US-67), dashboardy D2–D4 (US-66);
- zakresy uprawnień kluczy API (US-60), hardening kontenerów (US-31), skan obrazów w CI (US-69);
- raport RPO przy różnych opóźnieniach łącza WAN (US-71).

### Poza zakresem

- Prawdziwa chmura publiczna i płatne usługi, IaC (US-50), tunel WireGuard zamiast symulacji łącza.
- Wysoka dostępność samej bramy i magazynu S3 (opisane jako ograniczenia L-02 i L-09).
- Logowanie użytkowników przez SSO/OIDC (to obszar tematu 03); w projekcie stosujemy klucze API.
- Dane osobowe i dane produkcyjne.
- Elementy usunięte po M2 (ADR-012):
  - łącze `inet-link`, scenariusze awarii S2–S4 i tryby awarii w aplikacji (US-14);
  - przełączenie planowe RB-01P i automatyczne przełączenie z alertu (US-28);
  - metody AI B1 (z regułą AL-10) i M2 oraz dashboard jakości detekcji (US-43);
  - Locust i test wydajności PERF-01 (US-53), test end-to-end w CI (US-49);
  - `backup-maint` (US-25) i przywracanie wersji obiektów kontem break-glass (US-55);
  - mTLS między bramą a ośrodkami, drugi agent Alloy, TLS dla telemetrii.

## 6. Technologie i sposób zapewnienia hybrydowości

| Obszar | Technologia | Rola w projekcie |
|---|---|---|
| Konteneryzacja | Docker, Docker Compose | strefy, izolowane sieci, profile uruchomieniowe |
| Usługa | Python 3.12, FastAPI | REST API zamówień, endpointy zdrowia i metryk |
| Baza danych | PostgreSQL 18 | dane zamówień, replikacja strumieniowa, odtwarzanie do punktu w czasie |
| Kopie zapasowe | pgBackRest ≥ 2.60 | kopie pełne/różnicowe, archiwizacja WAL, szyfrowanie AES-256, weryfikacja |
| Magazyn „chmurowy” | SeaweedFS (API S3) | repozytorium kopii z wersjonowaniem i Object Lock |
| Brama i przełączanie | HAProxy (LTS) | TLS, health-check, serwer zapasowy, runtime API |
| Symulacja WAN | Toxiproxy | tunel site-to-site, wstrzykiwanie opóźnień i przerw |
| Monitoring | Prometheus, Grafana, Grafana Alloy, exportery, blackbox | metryki, dashboard D1, alerty |
| AI/ML | Python, NumPy, scikit-learn | przewidywanie awarii (HistGradientBoosting) porównane z metodą progową |
| Ruch i testy | pytest, skrypty chaos, prosty generator ruchu (`loadgen`) | ruch syntetyczny, testy automatyczne, kontrolowane awarie |
| Repozytorium i CI | GitHub (Issues, Projects), GitHub Actions | backlog, pull requesty, lint, testy, skan sekretów |

**Sposób zapewnienia hybrydowości.** System składa się z dwóch logicznie oddzielonych ośrodków: lokalnego **Edge** (biuro ACME) i zapasowego **Cloud/DR**. Każdy działa w osobnych sieciach Dockera bez bezpośredniej łączności z drugim. Ruch między nimi przechodzi wyłącznie przez symulowane łącze WAN: tunel site-to-site (`vpn-link`) dla replikacji i kopii. Ruch użytkowników trafia do ośrodków przez bramę. Strefa Cloud/DR używa magazynu obiektowego z API S3 — tego samego interfejsu co AWS S3 i jego odpowiedniki — więc przeniesienie do prawdziwej chmury wymaga zmiany adresów i poświadczeń, a nie architektury. Monitoring i AI działają w strefie chmurowej, niezależnej od Edge, więc widzą awarię ośrodka lokalnego.

## 7. Plan źródeł danych

| Źródło | Ośrodek | Dane | Sposób zbierania | Wykorzystanie |
|---|---|---|---|---|
| Usługa zamówień (`app-primary`, `app-standby`) | Edge, DR | liczba, czas i statusy żądań, pamięć procesu, logi JSON | `/metrics` → Alloy; stdout → logi Dockera | monitoring, cechy AI |
| PostgreSQL (`db-primary`, `db-replica`) | Edge, DR | połączenia, opóźnienie replikacji, archiwizacja WAL, rozmiar WAL, logi połączeń i zmian | postgres_exporter, logi | alerty RPO, cechy AI, audyt |
| Wolumeny danych | Edge, DR | zajętość i tempo zapełniania | node_exporter | cechy AI (scenariusz S1), dashboard |
| pgBackRest, `backup-verifier` | Edge, DR | czas ostatniej kopii, liczba kopii, wynik i czas testu odtworzenia | pliki metryk (textfile collector) | dashboard |
| Brama HAProxy | globalna | stan serwerów, kody odpowiedzi, aktywny ośrodek | natywny endpoint Prometheus, logi | status, dashboard |
| Sondy blackbox | monitoring | dostępność i czas odpowiedzi przez bramę i bezpośrednio do ośrodków | blackbox_exporter | SLI, etykiety awarii dla AI |
| `rpo-probe` | klient | zapisy kontrolne z numerem sekwencji | log JSONL, `/metrics` | pomiar RTO/RPO |
| Magazyn S3 (SeaweedFS) | DR | operacje, odmowy dostępu, zajętość | niewdrożone | — |
| Skrypty awarii (chaos) | host operatora | czas i parametry wstrzyknięcia awarii | log JSONL | etykietowanie danych AI, raporty testów |
| Generator syntetyczny | offline | szeregi czasowe metryk z narastającymi awariami | skrypt Python z ustalonym ziarnem | tylko PoC-3, nie model końcowy |

Dane biznesowe w bazie są w całości syntetyczne: ok. 2000 fikcyjnych klientów firmowych, 500 produktów i 200 tys. zamówień z 12 miesięcy, generowanych z ziarnem 42 skryptem `scripts/seed.py` (`make seed`, US-13) — wyłącznie biblioteką standardową Pythona, bo wynik Fakera może się zmienić między wersjami, a złota suma kontrolna musi być powtarzalna (FUN-05).

## 8. Schemat przepływu danych (wstępny)

```mermaid
flowchart TB
    U["Klienci B2B i handlowcy"] -->|"zamówienia HTTPS"| GW["Brama"]
    GW -->|"ruch aktywny"| APP1["Usługa zamówień<br/>Edge"]
    GW -.->|"po przełączeniu"| APP2["Usługa zamówień<br/>Cloud/DR"]
    APP1 --> DB1[("Baza główna<br/>Edge")]
    APP2 --> DB2[("Replika<br/>Cloud/DR")]
    DB1 -->|"replikacja strumieniowa"| DB2
    DB1 -->|"kopie i archiwum WAL"| S3[("Magazyn S3<br/>Cloud/DR")]
    GW & APP1 & APP2 & DB1 & DB2 -.->|"metryki"| MON["Monitoring"]
    MON -->|"metryki dostępności"| AI["Model AI"]
    AI -->|"ryzyko awarii"| MON
    MON -->|alerty| OP["Operator"]
```

Szczegółowy diagram z numeracją przepływów (F01–F17) i granicami zaufania (TB1–TB7): [03. Architektura](03-architektura.md).

## 9. Trzy najważniejsze ryzyka i plan ich ograniczania

| # | Ryzyko | Skutek | Plan ograniczenia | Właściciel | Stan końcowy |
|---|---|---|---|---|---|
| 1 | Kopie nieodtwarzalne lub zniszczone: ciche błędy, uszkodzenie, ransomware usuwający kopie (T-03, T-13) | brak możliwości odtworzenia, czyli trwała utrata danych | magazyn z wersjonowaniem i Object Lock, oddzielne klucze (zapis bez prawa usuwania wersji), szyfrowanie po stronie klienta, test odtworzenia z walidacją danych (RB-05), wiek kopii i wynik testu na D1 | Security Engineer | **Nie zmaterializowało się.** Kopie odtwarzają się z poprawną walidacją (DR-02, RB-05), a klucz zapisu ich nie usunie (SEC-02). Obejście blokady znalezione w PoC-2 (T-22, D-01) jest zamknięte, sprawdza to SEC-12. Niezrealizowane: codzienny test (US-63) i alerty o kopiach (US-67) |
| 2 | Split-brain lub utrata danych przy przełączeniu (T-11, replikacja asynchroniczna) | rozjazd danych między ośrodkami, zdublowane lub zgubione zamówienia | odgrodzenie Edge przed promocją repliki, utrwalony stan MAINT w bramie, powrót wyłącznie przez odbudowę repliki, pomiar RPO w każdym teście | Cloud / DevOps | **Split-brain nie wystąpił:** stary Edge po powrocie nie dostaje ruchu (SEC-09). **Utrata danych** w DR-01 mieści się w celu RPO, ale w próbie z wcześniejszym odcięciem łącza (S1) go przekroczyła — tak działa replikacja asynchroniczna (L-03). Powrót do Edge RB-04 niezrealizowany (US-27) |
| 3 | Kompresja harmonogramu (M3/M4 i M5/M6 dzień po dniu) i złożoność replikacji oraz kopii (P-01, P-02) | niedziałające MVP na odbiorze | dowód wykonalności przed M2, tor AI/monitoring równolegle od Sprintu 0, zamrożenie funkcji 10.01.2027, plan B z prostszymi narzędziami, priorytety MoSCoW i ograniczenie zakresu po M2 (ADR-012) | Lider / architekt | **Zmaterializowało się (P-01):** M3 i M4 wypadły dzień po dniu, a 05.12.2026 wszystkie zadania M3 były otwarte. Zakres ograniczyła ADR-012; zadania Must z M3 i M4 są zrealizowane. Dla M5 i M6 (15 i 16.01.2027) ryzyko trwa. Złożoność (P-02) zamknięta: replikację i kopie potwierdzają DR-01 i DR-02 |

Pełny rejestr zagrożeń i ryzyk projektowych: [04. Model zagrożeń](04-model-zagrozen.md).

## 10. Mierniki sukcesu (KPI)

Wyniki: [dokument 09, rozdział 10](09-plan-testow.md#10-wyniki-końcowe), wymagania: [dokument 02](02-wymagania.md). Mierniki AI pochodzą z oceny końcowej na nowych przebiegach: [dokument 08, rozdział 10.1](08-ai-ml.md#101-ocena-końcowa-na-nowych-przebiegach-us-52).

| Miernik | Cel | Źródło pomiaru | Stan |
|---|---|---|---|
| RTO awarii ośrodka (całkowite / techniczne) | ≤ 5 min / ≤ 60 s | DR-01 (min. 3 przebiegi) | spełnione |
| RPO awarii ośrodka | ≤ 30 s | DR-01 (min. 3 przebiegi) | spełnione przy nagłej awarii; niespełnione, gdy wcześniej zerwało się łącze WAN ([dokument 06](06-backup-i-dr.md#10-wyniki-pomiarów)) |
| RTO odtworzenia PITR | ≤ 30 min | DR-02 (min. 3 przebiegi) | spełnione |
| RPO odtworzenia PITR (dane sprzed incydentu) | ≤ 5 min | DR-02 (min. 3 przebiegi) | spełnione |
| Czas wykrycia niedostępności | ≤ 60 s | MON-01 | spełnione |
| Czułość zdarzeniowa AI (awarie narastające) | ≥ 0,8 | AI-01 | spełnione na małej próbie: 3 z 3 awarii |
| Mediana wyprzedzenia alertu AI | ≥ 5 min | AI-01, AI-02 | niespełnione: 4 min 45 s; przewaga ≥ 2 min nad B0 — spełniona |
| Fałszywe alarmy AI | ≤ 2 na 24 h | AI-03 (Should) | niespełnione: 5 w 3,5 h (D-12); po poprawce 0 na tych samych danych, ale próba jest za krótka, by potwierdzić cel |
| Testy bezpieczeństwa zaliczone | 100% testów SEC z zakresu Must z dowodami | SEC-01, SEC-02, SEC-04, SEC-06, SEC-09, SEC-10, SEC-12 | spełnione |
| Odtworzenie środowiska na czystej maszynie | ≤ 15 min | INT-02 | spełnione w kontenerze z pustym Dockerem (arm64); obrazy amd64 sprawdzone tylko w emulacji |

**Ograniczenia końcowe:** jeden host dla obu ośrodków (L-01), brama jako pojedynczy punkt awarii (L-02), replikacja asynchroniczna (L-03), decyzja operatora o przełączeniu (L-04), alerty bez powiadomień, model AI uczony na jednym typie awarii. Pełna lista: [dokument 12](12-srodowisko-i-powtarzalnosc.md#8-ograniczenia-rozwiązania); przyjęte ryzyka: [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium).

## 11. Plan sprintu i kamienie milowe

**Stan na 27.12.2026:** zadania Must z M2–M6 są zrealizowane, a dokumentacja i prezentacja (US-08, US-09) czekają na odbiór M7. Dowód wykonalności: [dokument 13](13-dowod-wykonalnosci.md).

| Odbiór | Data | Zakres | Artefakty udostępnione do |
|---|---|---|---|
| M2 | 29.11.2026 (w planie przedmiotu: 27.11.2026) | architektura, przepływy, model zagrożeń, backlog, PoC | 25.11.2026, 18:30 |
| M3 | 11.12.2026 | działające środowisko i pierwszy przepływ end-to-end | 09.12.2026, 17:45 |
| M4 | 12.12.2026 | działająca analityka, alert, metryki jakości | 10.12.2026, 11:15 |
| M5 | 15.01.2027 | plan i dowody testów, lista poprawek | 13.01.2027, 17:45 |
| M6 | 16.01.2027 | odbiór prototypu, przegląd konfiguracji (PN 4p) | 14.01.2027, 08:00 |
| M7 | 31.01.2027 | finalne repozytorium, dokumentacja, prezentacja | 29.01.2027, 08:00 |

Szczegóły sprintów, backlog i RACI: [10. Backlog i harmonogram](10-backlog-i-harmonogram.md).

## 12. Zgodność z kryteriami tematu 07

| Wymaganie z katalogu | Realizacja |
|---|---|
| Backup i odtworzenie | pgBackRest → S3, runbook RB-02, test DR-02 (niezrealizowane: RB-03 i DR-03) |
| Test przełączenia lub alternatywnej instancji | runbook RB-01, test DR-01 |
| Monitoring | Prometheus, Grafana, dashboard D1, alerty AL-01, AL-02, AL-04, AL-07, AL-11…AL-13, AL-16 (niezrealizowane: Loki, Alertmanager, pozostałe reguły) |
| Dokumentacja RTO/RPO na podstawie pomiarów | `rpo-probe`, metodyka i tabela wyników w dokumencie 06 |
| Zasada najmniejszych uprawnień | SR-03, SR-09 |
| Oddzielone poświadczenia backupu | SR-04 |
| Test integralności kopii | SR-07, runbook RB-05: `pgbackrest verify` i test odtworzenia z walidacją danych (niezrealizowane: codzienny DR-06 i SEC-05) |
| Scenariusz awarii kontrolowanej | scenariusze S1, S5, S6, S7, testy DR-01 i DR-02 |
| Wczesne ostrzeganie AI | moduł `ai-predictor`, alert AL-11, testy AI-01 i AI-02 (AI-03: Should) |
| Kryteria odbioru: dwa testy, zmierzone czasy, ograniczenia, alert predykcyjny | DR-01 i DR-02 (co najmniej po 3 powtórzenia), tabela RTO/RPO, ograniczenia L-01…L-11, AL-11 |

Pełna macierz zgodności i śledzenia wymagań: [02. Wymagania i zgodność](02-wymagania.md).
