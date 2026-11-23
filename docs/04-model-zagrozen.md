# 04. Model zagrożeń i analiza ryzyka

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.2 · **Data:** 23.11.2026 · **Właściciel:** Security Engineer (Krzysztof Sypniewski) · **Status:** do przeglądu M2 — zaktualizowany wynikami PoC (nowe zagrożenie T-22)

## 1. Zakres i metoda

- **Zakres:** komponenty C01–C24, przepływy F01–F17 i granice zaufania TB1–TB7 z [dokumentu 03](03-architektura.md), a także proces wytwarzania (repozytorium, CI) i ryzyka projektowe.
- **Metoda:** STRIDE (Spoofing, Tampering, Repudiation, Information disclosure, Denial of service, Elevation of privilege) zastosowany do elementów i przepływów diagramu przepływu danych + ocena ryzyka **R = P × W**.
- **Skala P (prawdopodobieństwo w roku eksploatacji ACME):** 1 — rzadkie, 2 — mało prawdopodobne, 3 — możliwe, 4 — prawdopodobne, 5 — prawie pewne.
- **Skala W (wpływ):** 1 — pomijalny, 2 — mały (minuty przestoju), 3 — średni (godzina przestoju lub ujawnienie danych mało wrażliwych), 4 — duży (wielogodzinny przestój, utrata części danych), 5 — krytyczny (trwała utrata danych lub całkowita utrata usługi).
- **Poziomy ryzyka:** 1–4 niskie · 5–9 średnie · 10–14 wysokie · 15–25 krytyczne.
- **Kryterium akceptacji:** ryzyko rezydualne ≤ 9 akceptujemy bez dodatkowych działań; ryzyko rezydualne ≥ 10 wymaga decyzji zespołu zapisanej w [dzienniku decyzji](11-dziennik-decyzji.md).

## 2. Aktywa

| ID | Aktywo | Poufność | Integralność | Dostępność | Uwagi |
|---|---|---|---|---|---|
| A-01 | Dane zamówień w bazie głównej (Edge) | średnia | **wysoka** | **wysoka** | dane syntetyczne, ale traktowane jak produkcyjne |
| A-02 | Replika bazy (DR) | średnia | wysoka | wysoka | gotowość do przejęcia ruchu |
| A-03 | Kopie zapasowe i archiwum WAL (S3) | średnia | **wysoka** | **wysoka** | ostatnia linia obrony przed ransomware |
| A-04 | Sekrety: hasła bazy, klucze S3, hasło szyfrowania kopii, klucz prywatny CA, klucze API | **wysoka** | wysoka | średnia | utrata hasła szyfrowania = utrata kopii |
| A-05 | Dostępność usługi zamówień | — | — | **wysoka** | cele RTO/RPO z karty projektu |
| A-06 | Kod i konfiguracja (repozytorium, obrazy) | średnia | wysoka | średnia | łańcuch dostaw |
| A-07 | Telemetria i logi | niska | wysoka | średnia | dowody z testów, ślad audytu |
| A-08 | Model AI i dane uczące | niska | średnia | niska | wpływa na trafność alertów |

## 3. Źródła zagrożeń

- **Zewnętrzny atakujący z Internetu** — skanowanie, kradzież danych, ransomware.
- **Złośliwe oprogramowanie w biurze** — ransomware szyfrujący serwer Edge i próbujący zniszczyć kopie.
- **Pracownik lub administrator popełniający błąd** — przypadkowe usunięcie lub nadpisanie danych.
- **Skompromitowane konto uprzywilejowane** — przejęte hasło administratora lub klucz.
- **Łańcuch dostaw** — podatny lub złośliwy obraz kontenera, przejęta akcja CI.
- **Zdarzenia losowe** — zanik zasilania, awaria sprzętu, przerwa łącza (źródło zagrożeń dostępności).

## 4. STRIDE — przegląd elementów

| Element | S | T | R | I | D | E |
|---|---|---|---|---|---|---|
| Brama (`gateway`) | T-01 | — | T-12 | T-14 | T-21 | — |
| Aplikacje (`app-primary`, `app-standby`) | T-01 | T-10 | T-12 | — | T-08 | T-07 |
| Bazy (`db-primary`, `db-replica`) | T-02 | T-10, T-11 | T-12 | T-02 | T-08, T-18 | T-07 |
| Łącza WAN (`vpn-link`, `inet-link`) | — | T-04 | — | T-04 | T-09 | — |
| Magazyn kopii (`object-storage`) | — | T-03, T-22 | T-12 | T-06 | T-13, T-17, T-22 | T-22 |
| Monitoring i alerty | — | — | T-15 | T-14 | T-15 | — |
| Moduł AI | — | T-19 | — | — | T-19 | — |
| Narzędzia operatora | — | — | T-12 | — | — | T-20 |
| Repozytorium i CI | — | T-16 | — | T-05 | — | T-16 |

## 5. Rejestr zagrożeń

Kolumny „przed” i „po” podają P×W = R przed i po wdrożeniu działań redukujących. Działania odwołują się do wymagań SR z [dokumentu 02](02-wymagania.md), a weryfikacja — do testów z [dokumentu 09](09-plan-testow.md). Dopisek **„PoC ✓”** oznacza, że działanie sprawdzono już w dowodzie wykonalności 23.11.2026 ([dokument 13](13-dowod-wykonalnosci.md), identyfikatory testów w nawiasach); docelowa weryfikacja nadal odbywa się w teście z kolumny.

| ID | STRIDE | Scenariusz zagrożenia | Element / przepływ | Przed | Działania redukujące | Po | Weryfikacja |
|---|---|---|---|---|---|---|---|
| T-01 | S | Nieuprawniony klient wywołuje API zamówień (brak lub kradzież klucza API) | `gateway`, aplikacje, F01 | 3×3 = 9 | klucze API z zakresami, w bazie tylko skróty kluczy (SR-02); TLS (SR-01); limity żądań na bramie; logi odmów | 1×3 = 3 | SEC-01 |
| T-02 | S, I | Fałszywa replika łączy się protokołem replikacji i pobiera pełną kopię bazy | `db-primary`, F07 | 2×5 = 10 | rola `replicator` tylko z REPLICATION, `hostssl` + SCRAM, `pg_hba` dopuszcza wyłącznie adres tunelu (SR-03); segmentacja (SR-09) | 1×5 = 5 | SEC-04 · PoC ✓ (SEG-01, TLS-02) |
| T-03 | T, D | Ransomware lub skompromitowane konto usuwa albo szyfruje kopie w magazynie | `object-storage`, F08 | 3×5 = 15 | oddzielne klucze: zapis bez trwałego usuwania wersji (SR-04); wersjonowanie + Object Lock GOVERNANCE 7 dni (SR-05); konto break-glass poza środowiskiem | 1×5 = 5 | SEC-02 · PoC ✓ (IMM-01…08, IAM-01…05) |
| T-04 | T, I | Podsłuch lub modyfikacja replikacji albo kopii w łączu WAN | `vpn-link`, F07, F08 | 2×4 = 8 | TLS z `verify-full`, S3 przez HTTPS (SR-01); szyfrowanie kopii po stronie klienta (SR-06) | 1×4 = 4 | SEC-04, SEC-11 · PoC ✓ (TLS-01…04, S3-TLS-01) |
| T-05 | I | Wyciek sekretów do repozytorium (klucze S3, hasła, hasło szyfrowania kopii) | repozytorium, F17 | 3×4 = 12 | Docker secrets, katalog `secrets/` w `.gitignore`, gitleaks w pre-commit i CI, procedura rotacji (SR-08) | 1×4 = 4 | SEC-06 |
| T-06 | I | Ujawnienie danych z kopii po kradzieży klucza odczytu lub dostępie do magazynu | `object-storage`, F09, F10 | 2×4 = 8 | szyfrowanie AES-256 po stronie klienta, hasło przechowywane osobno od kluczy S3 (SR-06); dane syntetyczne (NFR-09) | 1×3 = 3 | SEC-10 · PoC ✓ (ENC-01) |
| T-07 | E | Przejęcie kontenera aplikacji i ruch boczny do kopii, tunelu lub hosta | aplikacje | 3×4 = 12 | brak ścieżki sieciowej do S3 i WAN (SR-09); `app_rw` bez DELETE i DDL (SR-03); kontenery bez roota, `read_only`, `cap_drop: ALL`, brak `docker.sock` (SR-12) | 2×2 = 4 | SEC-03 |
| T-08 | D | Awaria ośrodka Edge (zasilanie, sprzęt, kontener) | Edge | 4×5 = 20 | replika hot standby, przełączenie RB-01, monitoring i alert ≤ 60 s (FR-03, FR-06, NFR-05) | 4×2 = 8 | DR-01 · PoC ✓ (promocja 0,17 s, 0 utraconych potwierdzonych zapisów) |
| T-09 | D | Degradacja lub przerwa łącza WAN — rośnie opóźnienie replikacji, kopie nie docierają | `vpn-link` | 4×3 = 12 | alerty opóźnienia replikacji i archiwizacji (AL-04…AL-07); replika nadrabia z archiwum (`restore_command`); alert predykcyjny AI | 3×2 = 6 | DR-04 |
| T-10 | T | Uszkodzenie logiczne danych (błąd operatora, złośliwy `UPDATE`/`DELETE`, ransomware w bazie) replikowane natychmiast do DR | bazy, F05, F07 | 3×5 = 15 | PITR z niezmiennego archiwum WAL (RB-02); `app_rw` bez DELETE; audyt zmian `log_statement = 'mod'` (SR-10) | 2×3 = 6 | DR-02 · PoC ✓ (PITR do chwili sprzed incydentu S6) |
| T-11 | S, T | Split-brain po przełączeniu: stary primary wraca i przyjmuje zapisy | `gateway`, bazy | 3×5 = 15 | odgrodzenie przed promocją, utrwalony stan MAINT, powrót tylko przez odbudowę repliki (SR-11) | 1×5 = 5 | SEC-09 |
| T-12 | R | Brak rozliczalności — nie wiadomo, kto i kiedy przełączył, odtworzył lub zmienił dane | skrypty operatora, bazy, S3 | 3×3 = 9 | skrypty zapisują kto/kiedy/co/wynik do Loki i `evidence/`; logi połączeń i zmian w bazie; logi dostępu S3; historia Git (SR-10) | 1×3 = 3 | ślad audytu w DR-01 i DR-02 |
| T-13 | D, T | Kopie po cichu przestają się wykonywać albo są nieodtwarzalne (brak WAL, uszkodzony plik, zły klucz) | pgBackRest, `object-storage` | 3×5 = 15 | metryki i alerty wieku oraz wyniku kopii (AL-06…AL-09); `pgbackrest verify`; codzienny test odtworzenia z walidacją danych (SR-07) | 1×5 = 5 | DR-06, SEC-05 · PoC ✓ (VER-01, `pg_amcheck`) |
| T-14 | I, E | Wystawione interfejsy zarządcze (Grafana, konsola S3, statystyki HAProxy, Prometheus) | monitoring, `gateway` | 3×4 = 12 | porty tylko na 127.0.0.1, uwierzytelnianie, brak haseł domyślnych, brak dostępu anonimowego (SR-12) | 1×4 = 4 | SEC-08 |
| T-15 | D, R | Ślepa plamka monitoringu — monitoring pada razem z Edge albo alerty nie docierają | monitoring | 3×4 = 12 | monitoring w strefie chmurowej, agenty wysyłają dane na zewnątrz, alert Watchdog, sondy z zewnątrz ośrodków | 1×4 = 4 | MON-02 |
| T-16 | T, E | Łańcuch dostaw: złośliwy lub podatny obraz, przejęta akcja CI, porzucony komponent | obrazy, CI, F17 | 3×4 = 12 | przypięte digesty, skan obrazów (Trivy lub Grype), akcje CI przypięte do SHA, minimalne uprawnienia tokenu, rezygnacja z zarchiwizowanego MinIO (ADR-005) | 2×4 = 8 | SEC-07 |
| T-17 | D | Utrata hasła szyfrowania kopii — kopie stają się bezużyteczne | pgBackRest | 2×5 = 10 | depozyt w dwóch miejscach (menedżer haseł zespołu i zapieczętowana kopia offline), test odtworzenia z kluczem z depozytu (SR-06) | 1×5 = 5 | DR-03 |
| T-18 | D | Zapełnienie dysku Edge przez narastający WAL (przerwa archiwizacji lub zablokowany slot replikacji) | `db-primary` | 3×4 = 12 | `max_slot_wal_keep_size`, alerty archiwizacji i zajętości, predykcja AI (scenariusz S1) | 2×3 = 6 | DR-04, AI-02 |
| T-19 | T, D | Błędne działanie modelu AI: fałszywe alarmy, przeoczenia, zatrute dane uczące | `ai-predictor` | 3×2 = 6 | trening offline na kontrolowanych danych, wersjonowany model z sumą SHA-256, alert tylko doradczy (człowiek decyduje), alerty reaktywne pozostają podstawą | 2×2 = 4 | AI-01, AI-03 |
| T-20 | E | Nadmierne uprawnienia narzędzi operatorskich (dostęp do Dockera = root na hoście) | skrypty operatora, F16 | 2×5 = 10 | w laboratorium: skrypty uruchamia wyłącznie operator na hoście, żaden kontener nie ma `docker.sock` (agenty przez `socket-proxy` tylko do odczytu); w produkcji: wąskie poświadczenia API i MFA | 2×4 = 8 | przegląd konfiguracji (US-33) |
| T-21 | D | Awaria lub przeciążenie bramy — pojedynczy punkt awarii | `gateway` | 2×5 = 10 | limity żądań, automatyczny restart, alert AL-01; w produkcji redundantny load balancer lub DNS failover (ograniczenie L-02) | 2×4 = 8 | MON-01 |
| **T-22** | T, D, E | **Ominięcie Object Lock przez nieuwierzytelnione API wewnętrzne magazynu:** kontener z sieci magazynu usuwa zablokowane wersje kopii przez HTTP filera SeaweedFS (8888) z pominięciem bramy S3 — **wykazane eksperymentem w PoC-2** | `object-storage`, F08–F11 | 3×5 = 15 | API filera, mastera i wolumenów wyłącznie na 127.0.0.1, na zewnątrz tylko brama S3 przez HTTPS; Iceberg i Lance wyłączone (ADR-011); test regresji w CI; Should: podpisy JWT filera i wolumenów (`security.toml`) | 1×5 = 5 | SEC-12 · PoC ✓ (S3-SEG-01) |

## 6. Macierz ryzyka przed działaniami redukującymi

| Wpływ ↓ / Prawdopodobieństwo → | 1 — rzadkie | 2 — mało prawdopodobne | 3 — możliwe | 4 — prawdopodobne | 5 — prawie pewne |
|---|---|---|---|---|---|
| **5 — krytyczny** | | T-02, T-17, T-20, T-21 | T-03, T-10, T-11, T-13, T-22 | T-08 | |
| **4 — duży** | | T-04, T-06 | T-05, T-07, T-14, T-15, T-16, T-18 | | |
| **3 — średni** | | | T-01, T-12 | T-09 | |
| **2 — mały** | | | T-19 | | |
| **1 — pomijalny** | | | | | |

Przed działaniami: 6 zagrożeń krytycznych (T-03, T-08, T-10, T-11, T-13, T-22), 11 wysokich i 5 średnich. Po działaniach wszystkie ryzyka mają poziom ≤ 8 (średni lub niski).

## 7. Weryfikacja w dowodzie wykonalności (23.11.2026)

Dowód wykonalności ([dokument 13](13-dowod-wykonalnosci.md)) sprawdził działania redukujące najpoważniejszych zagrożeń na działającym środowisku, zanim powstał kod usługi. Diagram pokazuje, gdzie w architekturze działają zagrożenia krytyczne i wysokie oraz które z nich mają już dowód.

```mermaid
flowchart TB
    subgraph EDGE["Ośrodek Edge"]
        APP1["app-primary"]
        DB1[("db-primary")]
        T07["T-07 ruch boczny z aplikacji<br/>weryfikacja: SEC-03 w M3"]
        T08["T-08 awaria ośrodka<br/>PoC-1: promocja repliki 0,17 s"]
        T10["T-10 uszkodzenie logiczne danych<br/>PoC-2: PITR do chwili sprzed ataku"]
    end
    subgraph WAN["Tunel WAN"]
        VPN["vpn-link"]
        T02["T-02, T-04 fałszywa replika, podsłuch<br/>PoC-1: TLS-01…04, SEG-01"]
    end
    subgraph DR["Ośrodek Cloud/DR"]
        DB2[("db-replica")]
        subgraph VAULT["Strefa kopii"]
            S3[("object-storage<br/>S3 + Object Lock")]
            INT["filer, master, volume<br/>API wewnętrzne"]
            VER["backup-verifier"]
            T03["T-03 zniszczenie kopii kluczem zapisu<br/>PoC-2: IMM-01…08"]
            T22["T-22 ominięcie Object Lock przez filer<br/>PoC-2: wykazane i usunięte, S3-SEG-01"]
            T13["T-13 nieodtwarzalne kopie<br/>PoC-2: verify, pg_amcheck"]
        end
    end
    APP1 -->|F05| DB1
    DB1 <-->|"F07 replikacja TLS"| VPN
    VPN <-->|F07| DB2
    DB1 -->|"F08 WAL i kopie"| VPN
    VPN -->|F08| S3
    VER -->|F10| S3
    S3 --- INT
    T07 -.- APP1
    T08 -.- DB1
    T10 -.- DB1
    T02 -.- VPN
    T03 -.- S3
    T22 -.- INT
    T13 -.- VER
    classDef ok fill:#e6f4ea,stroke:#1e8e3e,color:#0d3b1e
    classDef todo fill:#fef7e0,stroke:#b06000,color:#4a2c00
    class T08,T10,T02,T03,T22,T13 ok
    class T07 todo
```

Zielone — działanie redukujące sprawdzone w PoC; żółte — weryfikacja w późniejszym odbiorze.

| Zagrożenie | Co pokazał PoC | Dowód |
|---|---|---|
| T-02, T-04 | replikacja tylko przez tunel z TLS 1.3 i `verify-full`; odrzucone: połączenie bez TLS, zła nazwa hosta, obce CA, replikacja spoza tunelu | PoC-1: TLS-01…04, SEG-01, SEG-02 |
| T-03 | klucz zapisu nie usuwa zablokowanych wersji ani nie skraca retencji (także z nagłówkiem bypass); nie zakłada bucketów, nie zmienia Object Lock; klucz odczytu nie zapisuje i nie usuwa | PoC-2: IMM-01…08, IAM-01…05 |
| T-06 | wszystkie obiekty repozytorium (manifest, dane, WAL, pliki info) zaszyfrowane po stronie klienta | PoC-2: ENC-01 |
| T-08 | promocja repliki 0,17 s, pierwszy zapis 0,32 s po awarii, 0 utraconych potwierdzonych zapisów (3 przebiegi) | PoC-1 |
| T-10 | odtworzenie do chwili sprzed incydentu S6 — suma kontrolna identyczna ze stanem sprzed ataku | PoC-2 |
| T-13 | `pgbackrest verify` i `pg_amcheck` bez błędów po odtworzeniu i po próbach usunięcia | PoC-2: VER-01 |
| T-20 (częściowo) | `dr_operator` może tylko promować replikę: bez dostępu do bazy `orders` i katalogu haseł | PoC-1: PRIV-01…03 |
| **T-22 (nowe)** | przy domyślnej konfiguracji SeaweedFS filer usuwa zablokowaną wersję bez uwierzytelnienia (S3: `AccessDenied`, filer: `HTTP 204`); po związaniu API wewnętrznych z loopback porty są niedostępne | `poc/poc2-kopie-s3/eksperyment-filer.sh`, PoC-2: S3-SEG-01 |

**Wniosek dla modelu:** Object Lock w SeaweedFS chroni wyłącznie ścieżkę S3. Niezmienność kopii zależy więc także od izolacji wewnętrznych API magazynu i od tego, kto ma dostęp do hosta i wolumenu danych (w produkcji magazyn kopii jako osobna domena zaufania). Przejęty klucz zapisu może ponadto nadpisać bieżące wersje obiektów (np. `backup.info`) — kopie przetrwają, ale odzyskanie wymaga przywrócenia poprzednich wersji kontem break-glass (krok do RB-03, ćwiczenie w SEC-05).

## 8. Ryzyka rezydualne i ich akceptacja

| Zagrożenie | Ryzyko po działaniach | Uzasadnienie akceptacji |
|---|---|---|
| T-08 Awaria ośrodka Edge | 8 | awarii nie da się wyeliminować; projekt ogranicza jej skutki do celów RTO/RPO |
| T-16 Łańcuch dostaw | 8 | ryzyko zawsze istnieje; utrzymujemy przypięte wersje i skanowanie |
| T-20 Uprawnienia narzędzi operatora | 8 | uproszczenie laboratoryjne (ograniczenie L-07); w produkcji wąskie poświadczenia i MFA |
| T-21 Brama jako pojedynczy punkt awarii | 8 | uproszczenie laboratoryjne (ograniczenie L-02); opisany wariant produkcyjny |
| T-09 Degradacja WAN | 6 | replikacja asynchroniczna jest świadomym kompromisem (ADR-004); ryzyko monitorujemy alertami i AI |

Wszystkie ryzyka rezydualne mieszczą się w kryterium akceptacji (≤ 9). Zespół potwierdza akceptację na przeglądzie M2.

## 9. Ryzyka projektowe

| ID | Ryzyko | P×W = R | Działania | Właściciel | Wskaźnik ostrzegawczy |
|---|---|---|---|---|---|
| P-01 | Odbiory dzień po dniu (M3/M4: 11–12.12; M5/M6: 15–16.01) — brak czasu na poprawki | 4×4 = 16 | tor AI/monitoring równolegle od Sprintu 0; artefakty 48 h przed odbiorem (09.12, 10.12, 13.01, 14.01); środowisko demonstracyjne gotowe 08.12; zamrożenie funkcji 10.01.2027 | Lider | < 70% zadań na M3 w kolumnie „Gotowe” w dniu 04.12 |
| P-02 | Złożoność replikacji, pgBackRest i S3 (TLS, uprawnienia, aliasy) | 3×4 = 12 → **2×4 = 8** po PoC | dowód wykonalności przed M2 — **PoC-1 i PoC-2 zaliczone 23.11.2026**; oficjalna dokumentacja; maksymalnie 2 dni na jeden problem; plan B: WAL-G albo `pg_basebackup` z archiwum WAL na S3 | DevOps | regresja testów PoC w CI |
| P-03 | Za mało zasobów na laptopach (ok. 23 kontenery) | 3×3 = 9 | profile Compose, limity zasobów, lekkie obrazy, test na najsłabszym laptopie w M3, wyznaczona maszyna demonstracyjna | DevOps | `docker stats` > 80% RAM |
| P-04 | Komponenty o niepewnym wsparciu: MinIO CE zarchiwizowane w lutym 2026 i bez oficjalnych obrazów od października 2025; pgBackRest miał w 2026 r. okres niepewności finansowania (obecnie rozwijany, wydanie 2.60.0 z 18.10.2026); Promtail bez wsparcia od 02.03.2026 | 3×3 = 9 | wybór SeaweedFS i Grafana Alloy; przypięte wersje (PoC: SeaweedFS 4.54, pgBackRest 2.60.1); **PoC-2 potwierdził Object Lock i zgodność z pgBackRest**, ujawnił T-22; alternatywy opisane w ADR (RustFS, WAL-G) | Security | brak wydań lub nowe CVE w przypiętych wersjach |
| P-05 | Za mało lub nieadekwatne dane dla AI | 3×3 = 9 | generator syntetyczny, automatyczne przebiegi nocne, podział według przebiegów, uczciwe raportowanie także wyniku negatywnego | AI/Monitoring | < 12 przebiegów laboratoryjnych do 08.12 |
| P-06 | Niedostępność członka zespołu lub nierówny wkład | 3×4 = 12 | zastępcy ról, przypisania w GitHub, cotygodniowe spotkanie, wiedza zapisana w repozytorium, deklaracje wkładu | Lider | zadanie bez postępu > 5 dni |
| P-07 | Nieudana demonstracja na audycie lub obronie | 3×4 = 12 | scenariusz demonstracji, próba generalna, nagranie zapasowe, obrazy pobrane wcześniej (praca bez Internetu), `make reset` do stanu startowego | Lider | próba generalna nieudana |
| P-08 | Przerwa świąteczna (24.12–01.01) zmniejsza przepustowość | 4×2 = 8 | testy DR zaplanowane na 14–23.12 i 02–10.01, bufor czasowy | Lider | testy DR-01/DR-02 niezaczęte do 20.12 |
| P-09 | Rozrost zakresu (rozszerzenia przed MVP) | 3×3 = 9 | MoSCoW; rozszerzenia dopiero po zaliczeniu MVP na M3/M4 — zgodnie z zasadą „rozszerzenia nie zastępują MVP” | Lider | zadania Could w sprincie przed zamknięciem Must |

## 10. Plan przeglądów modelu

- Przegląd na każdym odbiorze (M3–M6) i po każdej istotnej zmianie architektury (nowy komponent, nowy przepływ, zmiana granicy zaufania).
- Każde nowe zagrożenie dostaje identyfikator T-xx, ocenę, działania i test weryfikujący.
- Wyniki testów bezpieczeństwa (M5) aktualizują kolumnę „po” — jeśli test nie przejdzie, ryzyko wraca do oceny „przed” do czasu poprawki (wpis na liście usterek).
