# 11. Dziennik decyzji architektonicznych (ADR)

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.2 · **Data:** 05.12.2026 · **Właściciel:** Lider/architekt · **Status:** ADR-012 do akceptacji zespołu

Dziennik prowadzimy zgodnie z pkt 6 planu przedmiotu („zespoły aktualizują backlog i dziennik decyzji”). Status **Zaakceptowana** oznacza decyzję podjętą przez zespół; **Proponowana** — decyzję do potwierdzenia na przeglądzie M2 lub po dowodzie wykonalności. Nowe decyzje dopisujemy w tym samym pull requeście, który je wprowadza (szablon na końcu dokumentu).

| ADR | Decyzja | Status | Data |
|---|---|---|---|
| ADR-001 | Chmura symulowana lokalnie w Docker Compose | Zaakceptowana | 23.11.2026 |
| ADR-002 | Usługa demonstracyjna: system zamówień ACME (FastAPI + PostgreSQL) | Zaakceptowana | 23.11.2026 |
| ADR-003 | Docker Compose zamiast Kubernetes | Proponowana | 23.11.2026 |
| ADR-004 | Replikacja asynchroniczna i pgBackRest do S3 (replikacja ≠ kopia) | Proponowana | 23.11.2026 |
| ADR-005 | SeaweedFS jako magazyn S3 zamiast MinIO | Proponowana — PoC-2 zaliczony, do zatwierdzenia na M2 | 23.11.2026 |
| ADR-006 | HAProxy i półautomatyczny failover z odgrodzeniem | Proponowana | 23.11.2026 |
| ADR-007 | Prometheus, Loki, Grafana i agenty Alloy; bez `docker.sock` w kontenerach | Proponowana | 23.11.2026 |
| ADR-008 | AI: klasyfikacja „awaria w ciągu 10 min” (HistGradientBoosting) z metodami bazowymi | Proponowana | 23.11.2026 |
| ADR-009 | Dokumentacja w Markdown w repozytorium | Zaakceptowana | 23.11.2026 |
| ADR-010 | Toxiproxy jako symulator łączy WAN i jedyna ścieżka Edge↔DR | Proponowana — PoC-1 i PoC-2 zaliczone | 23.11.2026 |
| ADR-011 | SeaweedFS: API wewnętrzne tylko na loopback, na zewnątrz wyłącznie S3 przez HTTPS | Proponowana — wynik PoC-2 | 23.11.2026 |
| ADR-012 | Zakres prac po M2: MVP tematu 07 jako Must, dodatki na wyższą ocenę jako Should | Proponowana — do akceptacji zespołu | 05.12.2026 |

---

## ADR-001: Chmura symulowana lokalnie w Docker Compose

- **Status:** Zaakceptowana (23.11.2026)
- **Kontekst:** Standard techniczny przedmiotu dopuszcza „chmurę lub jej laboracyjną symulację” i nie wymaga płatnej chmury. Zespół nie ma budżetu, środowisko musi działać u każdej z czterech osób, a obrona odbywa się na sali z niepewnym dostępem do sieci.
- **Decyzja:** Całość działa lokalnie w Docker Compose. „Chmura” to odseparowana strefa Cloud/DR z repliką bazy i magazynem obiektowym z API S3. Wariant z prawdziwą chmurą jest rozszerzeniem (US-50).
- **Rozważane alternatywy:** darmowe programy chmurowe (Azure for Students, AWS Free Tier, Oracle Always Free) — bardziej realistyczne, ale z ryzykiem kosztów, wymaganiami kont i kart, zależnością od sieci na obronie i dodatkowymi sekretami do ochrony; dwie maszyny fizyczne lub wirtualne — realne rozdzielenie, ale trudniejsze do odtworzenia i demonstracji.
- **Konsekwencje:** + zero kosztów, pełna powtarzalność, demonstracja bez Internetu, API S3 ułatwia późniejsze przeniesienie do chmury. − Jeden host (ograniczenie L-01), symulowane łącza WAN (L-05).

## ADR-002: Usługa demonstracyjna — system zamówień ACME

- **Status:** Zaakceptowana (23.11.2026)
- **Kontekst:** Potrzebna jest usługa ze stanem (bazą), której przestój i utratę danych łatwo wyrazić w kategoriach biznesowych.
- **Decyzja:** Fikcyjna hurtownia ACME i jej system zamówień: REST API w FastAPI + PostgreSQL, bez fizycznego usuwania zamówień, z endpointem zapisów kontrolnych do pomiaru RPO.
- **Rozważane alternatywy:** system rezerwacji, helpdesk (równoważne technicznie); telemetria IoT (pokrywa się z tematem 01); statyczna strona (brak stanu, więc DR staje się trywialny).
- **Konsekwencje:** + RPO da się pokazać jako „utracone zamówienia”, a RTO jako „minuty bez sprzedaży”. − Trzeba napisać małą aplikację (US-10…US-14).

## ADR-003: Docker Compose zamiast Kubernetes

- **Status:** Proponowana
- **Kontekst:** Temat 07 wymaga backupu, przełączenia, monitoringu i AI — nie platformy orkiestracji. Kubernetes jest przedmiotem tematu rezerwowego 08.
- **Decyzja:** Docker Compose z profilami, izolowanymi sieciami i limitami zasobów.
- **Rozważane alternatywy:** kind lub minikube z operatorem PostgreSQL (np. CloudNativePG z kopiami do S3 i automatycznym failoverem) — operator automatyzuje dokładnie te mechanizmy, które mamy pokazać i zmierzyć, a do tego dokłada złożoność Kubernetesa; Podman — podobny do Dockera, mniej powszechny w zespole.
- **Konsekwencje:** + prostota, uruchomienie jednym poleceniem, każdy krok przełączenia jest jawny i mierzalny. − Brak samonaprawiania i orkiestracji — failover piszemy sami (co jest celem projektu); jeden host.

## ADR-004: Replikacja asynchroniczna i pgBackRest do S3

- **Status:** Proponowana
- **Kontekst:** Trzeba chronić usługę przed awarią ośrodka (A1) oraz przed uszkodzeniem logicznym (A2). Replika nie chroni przed A2, bo powiela błędy w ciągu sekund.
- **Decyzja:** Strumieniowa replikacja asynchroniczna (hot standby, slot z `max_slot_wal_keep_size`) dla A1 oraz pgBackRest (kopie pełne i różnicowe + ciągła archiwizacja WAL do S3, szyfrowanie, PITR) dla A2 i A3.
- **Rozważane alternatywy:** replikacja synchroniczna (RPO = 0, ale każdy zapis czeka na łącze WAN, a awaria repliki blokuje zapisy); replikacja logiczna (nie służy do DR — m.in. nie przenosi DDL); nocny `pg_dump` (RPO do 24 h); WAL-G (dobra alternatywa — plan B); Barman (wymaga osobnego serwera); Patroni (automatyczne HA wymaga kworum z trzech węzłów — przy dwóch ośrodkach grozi split-brain podczas podziału sieci).
- **Konsekwencje:** + RPO rzędu sekund dla A1, odtworzenie do punktu w czasie dla A2, niezmienne kopie poza ośrodkiem. − Możliwa utrata ostatnich transakcji (L-03); konfiguracja wymaga starannego PoC (ryzyko P-02).

## ADR-005: SeaweedFS jako magazyn S3 zamiast MinIO

- **Status:** Proponowana — **PoC-2 zaliczony 23.11.2026** (17/17 testów: Object Lock, zgodność z pgBackRest 2.60.1, szyfrowanie, PITR); do zatwierdzenia przez zespół na M2
- **Kontekst:** Potrzebny jest lokalny magazyn z API S3, wersjonowaniem i Object Lock, aktywnie rozwijany i dostępny jako obraz kontenera. MinIO, dotąd typowy wybór, przestał publikować darmowe obrazy (23.10.2025), przeszedł w tryb utrzymania (03.12.2025), a 13.02.2026 repozytorium projektu zarchiwizowano; w ostatnim wydaniu społecznościowym zgłoszono później podatności, których nikt już nie łata.
- **Decyzja:** SeaweedFS (licencja Apache 2.0, aktywny rozwój, oficjalny obraz) z bramą S3, wersjonowaniem i Object Lock.
- **Rozważane alternatywy:** RustFS (Apache 2.0, zgodny z MinIO, wersjonowanie i Object Lock, ale młody projekt — **plan B**); Garage (lekki, ale bez wersjonowania i Object Lock, więc bez niezmienności); Ceph RGW (pełna funkcjonalność, za ciężki na laptopy); obraz MinIO budowany przez strony trzecie (projekt bazowy zarchiwizowany, brak przyszłych poprawek).
- **Konsekwencje:** + wspierany komponent z wymaganymi funkcjami. − Mniej poradników niż dla MinIO; Object Lock w SeaweedFS jest stosunkowo nowy (2025) — dlatego zachowanie blokady i zgodność z pgBackRest sprawdzamy w PoC-2 i teście SEC-02; jeśli uprawnienia kluczy okażą się gruboziarniste, niezmienność opieramy na Object Lock.
- **Wynik PoC-2:** uprawnienia kluczy są gruboziarniste (`Write` obejmuje usuwanie), ale Object Lock blokuje usunięcie wersji i skrócenie retencji kluczem zapisu, także z nagłówkiem bypass; obejście ma tylko `Admin`. Plan B (RustFS) niepotrzebny. Nowe ryzyko T-22 (API wewnętrzne omijają Object Lock) — decyzja w ADR-011.

## ADR-006: HAProxy i półautomatyczny failover z odgrodzeniem

- **Status:** Proponowana
- **Kontekst:** Potrzebny jest punkt przełączania ruchu z aktywnymi health-checkami. Przy dwóch ośrodkach nie ma kworum, więc automatyczne przełączenie grozi split-brain przy chwilowym podziale sieci.
- **Decyzja:** HAProxy z serwerem `edge` (aktywny) i `dr` (`backup`), gotowość zależna od zapisywalności bazy (`/health/ready`). Przełączenie uruchamia operator skryptem: odgrodzenie Edge (stan MAINT utrwalony w pliku stanu, zatrzymanie usług), promocja repliki, weryfikacja.
- **Rozważane alternatywy:** Nginx (w wersji otwartej tylko pasywne health-checki); Traefik (mniejsza kontrola, brak równie wygodnego runtime API); DNS failover (nierealny w laboratorium); keepalived i adres VIP (wymaga wspólnej sieci L2, a więc nie jest hybrydowy); w pełni automatyczny skrypt (ryzyko fałszywego przełączenia przy chwilowym problemie — rozszerzenie US-28 z potwierdzeniem).
- **Konsekwencje:** + pełna kontrola, mierzalne kroki, ochrona przed split-brain. − RTO całkowite zawiera reakcję człowieka (L-04); brama jest pojedynczym punktem awarii (L-02).

## ADR-007: Prometheus, Loki, Grafana i agenty Alloy; bez `docker.sock` w kontenerach

- **Status:** Proponowana
- **Kontekst:** Standard wymaga centralnej telemetrii z więcej niż jednego źródła. Monitoring musi przetrwać awarię Edge. Promtail nie jest wspierany od 02.03.2026. Montowanie `docker.sock` do kontenera daje mu w praktyce uprawnienia roota na hoście.
- **Decyzja:** Prometheus (z odbiorem remote-write), Alertmanager, Grafana i Loki w strefie chmurowej; Grafana Alloy jako agent w każdym ośrodku, wysyłający metryki i logi na zewnątrz; logi kontenerów przez `docker-socket-proxy` dopuszczający wyłącznie zapytania odczytu.
- **Rozważane alternatywy:** ELK/OpenSearch (cięższe); VictoriaMetrics (dobra, ale mniej standardowa); Promtail (koniec wsparcia); Prometheus odpytujący ośrodki bezpośrednio (wymaga połączeń przychodzących do Edge — nierealne dla biura za NAT-em).
- **Konsekwencje:** + realistyczny wzorzec hybrydowy, monitoring niezależny od Edge, brak uprawnień roota w agentach. − Więcej komponentów i konfiguracji agentów.

## ADR-008: AI — klasyfikacja „awaria w ciągu 10 min” z metodami bazowymi

- **Status:** Proponowana
- **Kontekst:** Katalog wymaga wczesnego ostrzegania o pogarszających się metrykach dostępności; standard wymaga uzasadnionej metody, danych uczących i testowych, metryki jakości oraz porównania z metodą bazową.
- **Decyzja:** Klasyfikacja binarna z horyzontem H = 10 min, model HistGradientBoostingClassifier na cechach okien 1/5/15 min; metody bazowe: progi (B0) i ekstrapolacja trendu `predict_linear` (B1); wariant nienadzorowany IsolationForest (M2); podział danych według przebiegów; metryki zdarzeniowe (czułość, wyprzedzenie, fałszywe alarmy na dobę). Szczegóły: [dokument 08](08-ai-ml.md).
- **Rozważane alternatywy:** LSTM i inne sieci sekwencyjne (za mało danych, trudniejsze do wyjaśnienia); prognoza szeregów czasowych (np. Prophet) z progiem (prognozuje pojedyncze metryki, nie łączy sygnałów); sama detekcja anomalii (nie odróżnia zdarzeń niegroźnych od zapowiedzi awarii — sprawdzamy to jako M2).
- **Konsekwencje:** + metoda wyjaśnialna, szybka na CPU, uczciwie porównana z bazami. − Model zna tylko zasymulowane typy degradacji; awarie nagłe pozostają nieprzewidywalne.

## ADR-009: Dokumentacja w Markdown w repozytorium

- **Status:** Zaakceptowana (23.11.2026)
- **Kontekst:** Odbiór M7 obejmuje finalne repozytorium i dokumentację; wkład każdej osoby musi być udokumentowany; zespół pracuje w Git.
- **Decyzja:** Dokumentacja w Markdown w katalogu `docs/`, diagramy w Mermaid (renderowane przez GitHub), zmiany przez pull requesty. Jeśli prowadzący zażąda wersji papierowej lub PDF, eksportujemy ją z Markdown.
- **Rozważane alternatywy:** Word (brak sensownego porównywania zmian i scalania); Google Docs lub Confluence (poza repozytorium, historia niezwiązana z kodem).
- **Konsekwencje:** + dokumentacja wersjonowana razem z kodem, przeglądy w pull requestach, wkład widoczny w historii. − Ograniczone formatowanie; ewentualny PDF wymaga eksportu.

## ADR-010: Toxiproxy jako symulator łączy WAN

- **Status:** Proponowana
- **Kontekst:** Ośrodki muszą być rozdzielone, a łącza między nimi — sterowalne (opóźnienia, przerwy, ograniczenie pasma) na potrzeby testów DR i danych dla AI.
- **Decyzja:** Dwie instancje Toxiproxy: `inet-link` (ruch użytkowników do Edge) i `vpn-link` (replikacja i kopie) jako jedyne ścieżki między strefami; API sterujące dostępne tylko z hosta (127.0.0.1).
- **Rozważane alternatywy:** `tc netem` w kontenerach (wymaga uprawnienia NET_ADMIN w kontenerach aplikacji i bazy — słabsza izolacja); Pumba (korzysta z `docker.sock`); tunel WireGuard między sieciami (realistyczne szyfrowanie, ale bez sterowania degradacją — możliwe rozszerzenie).
- **Konsekwencje:** + precyzyjne sterowanie każdym przepływem przez API, bez dodatkowych uprawnień w kontenerach. − Toxiproxy działa na poziomie TCP: symuluje opóźnienia, ograniczenie pasma, przerwy i zrywanie połączeń, ale nie utratę pojedynczych pakietów IP (L-05); dodatkowy przeskok sieciowy.
- **Wynik PoC:** TLS od końca do końca przez Toxiproxy działa z `verify-full` dzięki aliasom sieciowym w SAN (`edge-db.vpn`, `dr-s3.vpn`); replikacja (PoC-1) i kopie pgBackRest (PoC-2) przechodzą przez `vpn-link`; opóźnienie 20 ms ± 5 ms wstrzyknięte przez API widać w `replay_lag` (ok. 20 ms).

## ADR-011: SeaweedFS — API wewnętrzne tylko na loopback, na zewnątrz wyłącznie S3 przez HTTPS

- **Status:** Proponowana — wynik PoC-2 (23.11.2026), do zatwierdzenia na M2
- **Kontekst:** `weed server -s3` uruchamia w jednym kontenerze mastera (9333), wolumeny (8080), filer (8888), ich porty gRPC oraz bramę S3; domyślnie wszystko nasłuchuje na adresie kontenera. Filer, master i wolumeny nie mają uwierzytelniania. Eksperyment z PoC-2 (`poc/poc2-kopie-s3/eksperyment-filer.sh`) pokazał, że przez HTTP filera można bez żadnych kluczy usunąć wersję kopii chronioną Object Lock, choć brama S3 tej samej operacji odmawia (T-22).
- **Decyzja:** wewnętrzne komponenty wiążemy z 127.0.0.1 (`-ip=127.0.0.1 -ip.bind=127.0.0.1`), bramę S3 wystawiamy na zewnątrz wyłącznie przez HTTPS (`-s3.ip.bind=0.0.0.0` z certyfikatem), dodatkowe serwery Iceberg i Lance wyłączamy (`-s3.port.iceberg=0 -s3.port.lance=0`). Test SEC-12 sprawdza to w CI.
- **Rozważane alternatywy:** osobne kontenery mastera, wolumenów, filera i bramy S3 z API wewnętrznym w odrębnej sieci (więcej kontenerów i konfiguracji, ten sam efekt); podpisy JWT dla filera i wolumenów w `security.toml` (dobra obrona warstwowa — **Should** w Sprincie 1, ale sama nie zamyka dostępu do API); RustFS (jeden proces z API S3, bez osobnego filera — plan B z ADR-005, młodszy projekt).
- **Konsekwencje:** + z sieci osiągalna jest tylko brama S3 z uwierzytelnianiem, TLS i Object Lock; prosta konfiguracja w jednym kontenerze. − Narzędzia administracyjne SeaweedFS (`weed shell`, UI filera) dostępne tylko z wnętrza kontenera; Object Lock nadal nie chroni przed kimś z dostępem do hosta lub wolumenu danych — w produkcji magazyn kopii musi być osobną domeną zaufania.

## ADR-012: Zakres prac po M2

- **Status:** Proponowana (05.12.2026) — do akceptacji przez zespół w pull requeście, który ją wprowadza
- **Kontekst:** Plan z M2 obejmuje 55 zadań (177 SP w Must i Should), ok. 23 kontenery, 7 scenariuszy awarii, 4 metody AI, 32 testy i 16 reguł alertów. To znacznie więcej, niż wymagają temat 07 i wspólny standard techniczny ([karta](01-karta-projektu.md), rozdział 12; [dokument 02](02-wymagania.md), rozdziały 6–7). Ocena końcowa (pkt 8 planu przedmiotu) nagradza działający prototyp, testy z dowodami, ewaluację AI, dokumentację i obronę, a nie liczbę komponentów. Najwyższym ryzykiem projektu pozostaje harmonogram (P-01): M3 i M4 dzień po dniu, a 05.12.2026 wszystkie 15 zadań M3 było otwartych przy terminie artefaktów 09.12.2026. Każdy element opisany w dokumentacji, ale niezbudowany, oznacza rozbieżność na przeglądzie konfiguracji (M6).
- **Decyzja:** Pozostały zakres dzielimy na trzy poziomy według tabeli poniżej. Cele RTO/RPO i jakości AI (NFR-01…NFR-06) się nie zmieniają.
  - **Must** — minimum spełniające MVP i kryteria odbioru tematu 07 oraz wspólny standard. Ma zapewnić zaliczenie z zapasem także bez pozycji Should. W większości to przeniesienie kodu z PoC-1…3 do docelowego środowiska.
  - **Should** — dodatki podnoszące ocenę: głębsze testy, bezpieczeństwo i monitoring oraz jedno rozszerzenie z katalogu. Realizujemy je po Must, a przy opóźnieniu zdejmujemy jako pierwsze.
  - **Won't** — elementy usunięte z planu. Przenosimy je do rozdziału „Poza zakresem” [karty projektu](01-karta-projektu.md).
- **Rozważane alternatywy:** pełny plan z M2 (najwyższy pułap oceny, ale duże ryzyko niedziałającego MVP na M3–M6); samo minimum bez pozycji Should (najmniej pracy, ale bez zapasu punktów, gdy któryś element zawiedzie na demonstracji).
- **Konsekwencje:** + krótsza droga do działającego MVP; jasna kolejność cięć przy opóźnieniach; mniej komponentów do utrzymania i opisania. − Mniej scenariuszy awarii i metod AI do porównania; opisy elementów Won't w dokumentach 03–08 i 12 usuwamy przy implementacji danego obszaru (najpóźniej przed M5); zmiana etykiet priorytetów i podział części zadań w GitHub Issues.

| Obszar | Must | Should | Won't |
|---|---|---|---|
| Usługa zamówień | API zamówień (US-10); `/health/*` i `/metrics` (US-11); generator danych i złota suma kontrolna (US-13); uwierzytelnianie kluczem API (część US-12); `loadgen` jako prosty skrypt ruchu syntetycznego | zakresy uprawnień kluczy API i odmowy w logach (reszta US-12) | laboratoryjne tryby awarii w aplikacji i scenariusz S2 (US-14); Locust i test PERF-01 (US-53) |
| Infrastruktura | strefy Edge, Cloud/DR i monitoring w osobnych sieciach, etykiety, limity zasobów (US-15); `vpn-link` jako jedyna ścieżka Edge↔DR (US-18); lokalne CA i certyfikaty (US-16); Makefile: `init`, `up`, `down`, `seed`, `status`, `backup`, `failover`, `restore`, `chaos`, `test` (US-19) | pozostałe cele Makefile: `verify`, `failback`, `test-dr`, `reset`, `rotate-secrets` | łącze `inet-link` i scenariusz S3 (brama łączy się z Edge bezpośrednio); mTLS między bramą a ośrodkami |
| Replikacja i kopie | replikacja przez tunel z TLS (US-20); SeaweedFS z wersjonowaniem, Object Lock i oddzielnymi kluczami (US-21); pgBackRest: WAL, kopie pełne i różnicowe, szyfrowanie, retencja ustawiona w pgBackRest (US-22); izolacja API magazynu (US-54); PITR — skrypt i runbook RB-02 (część US-23); test integralności na żądanie RB-05: `pgbackrest verify` i odtworzenie z walidacją złotej sumy (część US-24) | `backup-verifier` jako usługa z codziennym testem i metrykami, DR-06 (reszta US-24); odtworzenie katastroficzne RB-03 i DR-03 w jednym przebiegu (reszta US-23) | `backup-maint` i reguły cyklu życia (US-25); przywracanie wersji obiektów kontem break-glass (US-55) |
| Przełączanie | brama HAProxy: TLS, health-check, serwer zapasowy, runtime API i plik stanu (US-17) — utrwalony stan MAINT chroni przed split-brain, gdy stary Edge wróci; skrypt failover z odgrodzeniem Edge, promocją, weryfikacją i logiem czasów — RB-01 (US-26) | powrót do Edge RB-04 i DR-05 (US-27) | przełączenie planowe RB-01P; automatyczne przełączenie z alertu (US-28) |
| Bezpieczeństwo | role PostgreSQL i `pg_hba` tylko `hostssl` (US-29); sekrety i gitleaks (US-30); testy SEC-01, SEC-02, SEC-04, SEC-06, SEC-09, SEC-10, SEC-12 z dowodami (część US-32; SEC-02, SEC-04, SEC-10 i SEC-12 mają wersje z PoC); checklista przed audytem (US-33) | testy SEC-03, SEC-05, SEC-07, SEC-08, SEC-11 (reszta US-32); hardening kontenerów (US-31) | — |
| Monitoring | Prometheus, exportery, sondy blackbox i jeden agent Alloy dla metryk (US-34, część US-35); dashboard D1 „Ciągłość działania” (część US-36); reguły AL-01, AL-02, AL-04, AL-07, reguły bazowe B0 (AL-12, AL-13) i alert predykcyjny AL-11 widoczne w Grafanie (część US-37) | Loki i logi kontenerów przez `socket-proxy` (reszta US-35); Alertmanager z Mailpit, Watchdog i pozostałe reguły (reszta US-37); dashboardy D2–D4 (reszta US-36) | drugi agent Alloy (osobny dla DR); TLS dla telemetrii; reguła AL-10 (metoda B1) |
| AI | scenariusze awarii S1, S5, S6, S7 z logiem wstrzyknięć (US-38); zbiór danych (US-39); metoda bazowa B0 (US-40); model M1, ewaluacja i karta modelu (US-41); `ai-predictor` i AL-11 (US-42); raport AI-01 i AI-02 z ograniczeniami (US-52) | test fałszywych alarmów AI-03 (część US-52) | metoda B1 (ekstrapolacja trendu); wariant nienadzorowany M2 (IsolationForest); scenariusze S2, S3, S4; dashboard jakości detekcji (US-43) |
| Testy i pomiary | testy FUN-01…FUN-05, INT-01, INT-02, PERF-02, MON-01 (dla reguł Must); `rpo-probe` (US-44); DR-01 i DR-02 po co najmniej 3 przebiegi z dowodami (US-45); analiza RTO/RPO (US-51); lista usterek (US-47) | DR-01 i DR-02 po 5 przebiegów; DR-04 (przerwa łącza WAN) i DR-05 (US-46); MON-02 | PERF-01 |
| CI | ruff, pytest, walidacja Compose, gitleaks (część US-48) | skan obrazów i akcje przypięte do SHA (reszta US-48) | test end-to-end w CI (US-49); wariant z prawdziwą chmurą (US-50) |
| Rozszerzenie z katalogu | — | raport porównawczy: RPO replikacji asynchronicznej przy różnych opóźnieniach łącza WAN (PoC-1 ma już opcję `--latency`) — nowe zadanie | IaC, automatyzacja reakcji, dashboard jakości detekcji |
| Organizacja i dokumentacja | raport postępu, ADR, dokumentacja końcowa z deklaracjami wkładu, prezentacja z nagraniem zapasowym (US-06…US-09) | — | — |

Zmiany w GitHub Issues po akceptacji tej decyzji opisuje [dokument 10](10-backlog-i-harmonogram.md), rozdział 4.

---

## Szablon nowej decyzji

```markdown
## ADR-0XX: Tytuł decyzji

- **Status:** Proponowana / Zaakceptowana / Zastąpiona przez ADR-0YY
- **Kontekst:** jaki problem rozwiązujemy i jakie mamy ograniczenia
- **Decyzja:** co wybieramy
- **Rozważane alternatywy:** co jeszcze braliśmy pod uwagę i dlaczego odpada
- **Konsekwencje:** zyski (+) i koszty (−), wpływ na ryzyka i testy
```
