# 04. Model zagrożeń i analiza ryzyka

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Security Engineer (Krzysztof Sypniewski) · **Status:** wersja końcowa (M7) — ocena po wdrożeniu, zgodna z przeglądem konfiguracji US-33 ([dokument 15](15-przeglad-konfiguracji.md))

## 1. Zakres i metoda

- **Zakres:** komponenty C01–C24, przepływy F01–F17 i granice zaufania TB1–TB7 z [dokumentu 03](03-architektura.md), a także proces wytwarzania (repozytorium, CI) i ryzyka projektowe. Elementy Should, które nie powstały, są w tabelach oznaczone jako niewdrożone (zakres: [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2)).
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
| Łącze WAN (`vpn-link`) | — | T-04 | — | T-04 | T-09 | — |
| Magazyn kopii (`object-storage`) | — | T-03, T-22 | T-12 | T-06 | T-13, T-17, T-22 | T-22 |
| Monitoring i alerty | — | — | T-15 | T-14 | T-15 | — |
| Moduł AI | — | T-19 | — | — | T-19 | — |
| Narzędzia operatora | — | — | T-12 | — | — | T-20 |
| Repozytorium i CI | — | T-16 | — | T-05 | — | T-16 |

## 5. Rejestr zagrożeń

Kolumna „przed” podaje P×W = R bez działań redukujących, a „po” — z działaniami, które działają w środowisku 27.12.2026. Zabezpieczenia niewdrożone są oznaczone i nie obniżają oceny „po”. Działania odwołują się do wymagań SR z [dokumentu 02](02-wymagania.md), a weryfikacja — do testów z [dokumentu 09](09-plan-testow.md); przy teście „niewykonany” ocena opiera się na pozostałych pozycjach z tej kolumny. Wyniki testów zbiera [dokument 09, rozdział 10](09-plan-testow.md#10-wyniki-końcowe), a stan konfiguracji — [dokument 15](15-przeglad-konfiguracji.md). Dopisek **„PoC ✓”** oznacza, że działanie sprawdzono już w dowodzie wykonalności 23.11.2026 ([dokument 13](13-dowod-wykonalnosci.md), identyfikatory testów w nawiasach).

| ID | STRIDE | Scenariusz zagrożenia | Element / przepływ | Przed | Działania redukujące | Po | Weryfikacja |
|---|---|---|---|---|---|---|---|
| T-01 | S | Nieuprawniony klient wywołuje API zamówień (brak lub kradzież klucza API) | `gateway`, aplikacje, F01 | 3×3 = 9 | klucze API, w bazie tylko ich skróty (SR-02); TLS (SR-01); limit żądań na klucz na bramie; odmowy `401` w logu aplikacji. Zakresy kluczy są zapisane, ale usługa ich nie wymusza — niewdrożone (Should, US-60) | 2×3 = 6 | SEC-01 (bez zakresów) |
| T-02 | S, I | Fałszywa replika łączy się protokołem replikacji i pobiera pełną kopię bazy | `db-primary`, F07 | 2×5 = 10 | rola `replicator` tylko z REPLICATION, `hostssl` + SCRAM, `pg_hba` dopuszcza wyłącznie adres tunelu (SR-03); segmentacja (SR-09) | 1×5 = 5 | SEC-04 · PoC ✓ (SEG-01, TLS-02) |
| T-03 | T, D | Ransomware lub skompromitowane konto usuwa albo szyfruje kopie w magazynie | `object-storage`, F08 | 3×5 = 15 | oddzielne klucze: zapis bez trwałego usuwania wersji (SR-04); wersjonowanie + Object Lock GOVERNANCE 7 dni (SR-05); poświadczenia break-glass nie dostaje żaden kontener poza magazynem, ale w laboratorium leży ono w katalogu sekretów na hoście ([ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium), R-2) | 1×5 = 5 | SEC-02, [atak na prawdziwą kopię](../evidence/SEC/2026-12-27T17-02-43Z-kopia-po-ataku/README.md) · PoC ✓ (IMM-01…08, IAM-01…05) |
| T-04 | T, I | Podsłuch lub modyfikacja replikacji albo kopii w łączu WAN | `vpn-link`, F07, F08 | 2×4 = 8 | TLS z `verify-full`, S3 przez HTTPS (SR-01); szyfrowanie kopii po stronie klienta (SR-06) | 1×4 = 4 | SEC-04, [`check-env.sh`](../tests/infra/check-env.sh) (TLS z weryfikacją nazwy na obu przepływach); SEC-11 niewykonany (US-64) · PoC ✓ (TLS-01…04, S3-TLS-01) |
| T-05 | I | Wyciek sekretów do repozytorium (klucze S3, hasła, hasło szyfrowania kopii) | repozytorium, F17 | 3×4 = 12 | Docker secrets, katalog `secrets/` w `.gitignore`, gitleaks w pre-commit i CI (SR-08); ręczna procedura rotacji ([dokument 05](05-bezpieczenstwo.md), rozdział 6), bo `make rotate-secrets` nie powstał (Should, US-61) | 1×4 = 4 | SEC-06 |
| T-06 | I | Ujawnienie danych z kopii po kradzieży klucza odczytu lub dostępie do magazynu | `object-storage`, F09, F10 | 2×4 = 8 | szyfrowanie AES-256 po stronie klienta; hasło jest osobnym sekretem, którego magazyn nie dostaje (SR-06); dane syntetyczne (NFR-09) | 1×3 = 3 | SEC-10 · PoC ✓ (ENC-01) |
| T-07 | E | Przejęcie kontenera aplikacji i ruch boczny do kopii, tunelu lub hosta | aplikacje | 3×4 = 12 | brak ścieżki sieciowej do S3 i WAN (SR-09); `app_rw` bez DELETE i DDL (SR-03); aplikacja działa bez roota, bez portu na hoście i bez `docker.sock`, z limitem pamięci i CPU (SR-12). `read_only`, `cap_drop: ALL` i `no-new-privileges` — niewdrożone (Should, US-31) | 2×3 = 6 | segmentacja: [`test_compose.py`](../tests/infra/test_compose.py) (CI — członkostwo w sieciach) oraz SEC-03: próby połączenia z obu kontenerów aplikacji, po adresie i po nazwie |
| T-08 | D | Awaria ośrodka Edge (zasilanie, sprzęt, kontener) | Edge | 4×5 = 20 | replika hot standby, przełączenie RB-01, monitoring i alert ≤ 60 s (FR-03, FR-06, NFR-05). Powrót do Edge (RB-04) i harmonogram kopii w DR po przełączeniu — niewdrożone (Should, US-27) | 4×2 = 8 | DR-01 · PoC ✓ (promocja 0,17 s, 0 utraconych potwierdzonych zapisów) |
| T-09 | D | Degradacja lub przerwa łącza WAN — rośnie opóźnienie replikacji, kopie nie docierają | `vpn-link` | 4×3 = 12 | alerty zaległości replikacji (AL-04) i archiwizacji WAL (AL-07); replika nadrabia z archiwum (`restore_command`); alert predykcyjny AI (AL-11). AL-05 i AL-06 — niewdrożone (Should, US-67) | 3×2 = 6 | nadrabianie po krótkiej przerwie łącza: [US-38](../evidence/US-38/2026-12-08T21-54-38Z/podsumowanie.md), [`check-backup.sh`](../tests/infra/check-backup.sh); DR-04 niewykonany (US-46) |
| T-10 | T | Uszkodzenie logiczne danych (błąd operatora, złośliwy `UPDATE`/`DELETE`, ransomware w bazie) replikowane natychmiast do DR | bazy, F05, F07 | 3×5 = 15 | PITR z niezmiennego archiwum WAL (RB-02); `app_rw` bez DELETE; audyt zmian `log_statement = 'mod'` (SR-10; działa od naprawy usterki D-05) | 2×3 = 6 | DR-02 · PoC ✓ (PITR do chwili sprzed incydentu S6) |
| T-11 | S, T | Split-brain po przełączeniu: stary primary wraca i przyjmuje zapisy | `gateway`, bazy | 3×5 = 15 | odgrodzenie przed promocją — bez jego potwierdzenia skrypt nie promuje repliki; utrwalony stan MAINT (SR-11). Procedura powrotu RB-04 — niewdrożona (Should, US-27), więc stary primary zostaje odgrodzony | 1×5 = 5 | SEC-09 (w każdym przebiegu DR-01) |
| T-12 | R | Brak rozliczalności — nie wiadomo, kto i kiedy przełączył, odtworzył lub zmienił dane | skrypty operatora, bazy, S3 | 3×3 = 9 | skrypty zapisują kto/kiedy/co/wynik w `timeline.jsonl` (`evidence/`); log PostgreSQL z połączeniami i zmianami danych (D-05); logi kontenerów w sterowniku Dockera; historia Git (SR-10). Centralne logi w Loki — niewdrożone (Should, US-65). Magazyn nie zapisuje dostępu do S3 (SeaweedFS wysyła go tylko do Fluentd) — częściowe odstępstwo od SR-10 | 2×3 = 6 | ślad audytu w DR-01 i DR-02; przegląd konfiguracji (US-33) |
| T-13 | D, T | Kopie po cichu przestają się wykonywać albo są nieodtwarzalne (brak WAL, uszkodzony plik, zły klucz) | pgBackRest, `object-storage` | 3×5 = 15 | alert archiwizacji WAL (AL-07); wiek ostatniej kopii oraz wynik i wiek testu odtworzenia na dashboardzie D1; `pgbackrest verify` i test odtworzenia z walidacją danych na żądanie (RB-05, SR-07). Alerty AL-06, AL-08 i AL-09 oraz codzienny test — niewdrożone (Should, US-67 i US-63) | **2×5 = 10** | RB-05, DR-02; DR-06 i SEC-05 niewykonane (US-63, US-64) · PoC ✓ (VER-01, `pg_amcheck`) |
| T-14 | I, E | Wystawione interfejsy zarządcze (Grafana, konsola S3, statystyki HAProxy, Prometheus) | monitoring, `gateway` | 3×4 = 12 | porty tylko na 127.0.0.1, brak haseł domyślnych i dostępu anonimowego (SR-12); Prometheus i API wewnętrzne magazynu bez portu na hoście; metryki bramy tylko z sieci monitoringu. API Toxiproxy nie ma uwierzytelniania — chroni je dostęp wyłącznie z hosta; sondy i agent Alloy odpowiadają tylko w sieci monitoringu (od naprawy usterki D-11) | 1×4 = 4 | przegląd konfiguracji (US-33), w nim część SEC-08 |
| T-15 | D, R | Ślepa plamka monitoringu — monitoring pada razem z Edge albo alerty nie docierają | monitoring | 3×4 = 12 | monitoring w osobnej strefie, poza Edge; jeden agent Alloy zbiera metryki obu ośrodków; sondy z zewnątrz ośrodków. Watchdog i powiadomienia — niewdrożone (Should, US-67), więc alert widać tylko w Grafanie i Prometheusie | 2×4 = 8 | DR-01 (AL-02 po awarii Edge); MON-02 niewykonany |
| T-16 | T, E | Łańcuch dostaw: złośliwy lub podatny obraz, przejęta akcja CI, porzucony komponent | obrazy, CI, F17 | 3×4 = 12 | obrazy przypięte do digestów, akcje CI do SHA, token CI tylko do odczytu, rezygnacja z zarchiwizowanego MinIO (ADR-005). Skan obrazów — niewdrożony (Should, US-69) | 3×3 = 9 | przegląd konfiguracji (US-33), [`test_compose.py`](../tests/infra/test_compose.py); SEC-07 niewykonany (US-64) |
| T-17 | D | Utrata hasła szyfrowania kopii — kopie stają się bezużyteczne | pgBackRest | 2×5 = 10 | hasło jest osobnym sekretem w katalogu o prawach 0700. Depozyt poza hostem (SR-06) to zalecenie bez dowodu wykonania, a odtworzenie z kluczem z depozytu — niezrealizowane (Should, US-62) | **2×5 = 10** | DR-03 niewykonany (US-62) |
| T-18 | D | Zapełnienie dysku Edge przez narastający WAL (przerwa archiwizacji lub zablokowany slot replikacji) | `db-primary` | 3×4 = 12 | `max_slot_wal_keep_size` ogranicza WAL trzymany przez slot; alerty AL-04 i AL-07; wolne miejsce na WAL na D1; predykcja AI (AL-11, scenariusz S1). Alertu zajętości dysku nie ma (AL-10 — Won't, ADR-012) | 2×3 = 6 | AI-02; DR-04 niewykonany (US-46) |
| T-19 | T, D | Błędne działanie modelu AI: fałszywe alarmy, przeoczenia, zatrute dane uczące | `ai-predictor` | 3×2 = 6 | trening offline na kontrolowanych danych, wersjonowany model z sumą SHA-256 sprawdzaną przy starcie, alert tylko doradczy (człowiek decyduje), alerty reaktywne pozostają podstawą | 3×2 = 6 | AI-01, AI-02, AI-03: [dokument 08, rozdział 10.1](08-ai-ml.md#101-ocena-końcowa-na-nowych-przebiegach-us-52) |
| T-20 | E | Nadmierne uprawnienia narzędzi operatorskich (dostęp do Dockera = root na hoście) | skrypty operatora, F16 | 2×5 = 10 | w laboratorium: skrypty uruchamia wyłącznie operator na hoście, żaden kontener nie ma `docker.sock`, więc `docker-socket-proxy` nie jest potrzebny; w produkcji: wąskie poświadczenia API i MFA | 2×4 = 8 | przegląd konfiguracji (US-33) |
| T-21 | D | Awaria lub przeciążenie bramy — pojedynczy punkt awarii | `gateway` | 2×5 = 10 | limity żądań, alert AL-01, ponowne uruchomienie przez operatora (stan MAINT zostaje w pliku stanu). Automatycznego restartu celowo nie ma — zatrzymane usługi czekają na decyzję operatora; w produkcji redundantny load balancer lub DNS failover (ograniczenie L-02) | 2×4 = 8 | MON-01 |
| **T-22** | T, D, E | **Ominięcie Object Lock przez nieuwierzytelnione API wewnętrzne magazynu:** kontener z sieci magazynu usuwa zablokowane wersje kopii przez HTTP filera SeaweedFS (8888) z pominięciem bramy S3 — **wykazane eksperymentem w PoC-2** | `object-storage`, F08–F11 | 3×5 = 15 | API filera, mastera i wolumenów wyłącznie na 127.0.0.1, na zewnątrz tylko brama S3 przez HTTPS; Iceberg i Lance wyłączone (ADR-011); test regresji konfiguracji w CI ([`test_sec12_magazyn.py`](../tests/infra/test_sec12_magazyn.py)). Portu gRPC bramy S3 (18333) nie da się wyłączyć: 27.12.2026 na działającym środowisku siedem wywołań administracyjnych z sieci magazynu zostało odrzuconych (kod 16, UNAUTHENTICATED), a z loopbacku kontenera wywołanie działa — ryzyko przyjęte ([ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium), R-1). Podpisy JWT filera i wolumenów (`security.toml`) — niewdrożone (Should, ADR-011). Prób dostępu do S3 nie widać w logu magazynu (T-12) | 1×5 = 5 | SEC-12, `make audit` · PoC ✓ (S3-SEG-01) |

## 6. Macierz ryzyka przed działaniami redukującymi

| Wpływ ↓ / Prawdopodobieństwo → | 1 — rzadkie | 2 — mało prawdopodobne | 3 — możliwe | 4 — prawdopodobne | 5 — prawie pewne |
|---|---|---|---|---|---|
| **5 — krytyczny** | | T-02, T-17, T-20, T-21 | T-03, T-10, T-11, T-13, T-22 | T-08 | |
| **4 — duży** | | T-04, T-06 | T-05, T-07, T-14, T-15, T-16, T-18 | | |
| **3 — średni** | | | T-01, T-12 | T-09 | |
| **2 — mały** | | | T-19 | | |
| **1 — pomijalny** | | | | | |

Przed działaniami: 6 zagrożeń krytycznych (T-03, T-08, T-10, T-11, T-13, T-22), 11 wysokich i 5 średnich. Po działaniach, według stanu z 27.12.2026: 0 krytycznych, 2 wysokie (T-13, T-17), 16 średnich i 4 niskie (T-04, T-05, T-06, T-14).

Oceny „po” z M2 zakładały komplet zabezpieczeń. Osiem z nich podniesiono, bo część zabezpieczeń nie powstała albo ich skuteczność nie jest potwierdzona:

| ID | Ocena z M2 | Ocena 27.12.2026 | Powód |
|---|---|---|---|
| T-01 | 1×3 = 3 | 2×3 = 6 | usługa nie wymusza zakresów (US-60), więc każdy z dwóch kluczy daje dostęp do całego API zamówień |
| T-07 | 2×2 = 4 | 2×3 = 6 | bez hardeningu (US-31) skutki przejęcia kontenera ograniczają tylko segmentacja, praca bez roota i rola `app_rw`, która może czytać i zmieniać zamówienia |
| T-12 | 1×3 = 3 | 2×3 = 6 | logi kontenerów znikają po `docker compose down` (US-65), a dostęp do S3 nie zostawia śladu |
| T-13 | 1×5 = 5 | **2×5 = 10** | o zbyt starej kopii i nieudanym teście odtworzenia nie informuje żaden alert (US-67), a test uruchamia człowiek (US-63) |
| T-15 | 1×4 = 4 | 2×4 = 8 | monitoring wykrywa awarię Edge, ale bez Watchdoga i powiadomień (US-67) alert zobaczy tylko osoba, która patrzy na Grafanę |
| T-16 | 2×4 = 8 | 3×3 = 9 | bez skanu (US-69) znane podatności w przypiętych wersjach mogą pozostać niezauważone (P rośnie); skutki ograniczają segmentacja, porty tylko na 127.0.0.1 i niezmienne kopie (W maleje) |
| T-17 | 1×5 = 5 | **2×5 = 10** | nie ma dowodu depozytu ani testu DR-03, więc ocena wraca do „przed” |
| T-19 | 2×2 = 4 | 3×2 = 6 | fałszywy alarm zdarzył się naprawdę (D-12). Po poprawce się nie powtórzył, ale próba jest za mała, by obniżyć ocenę ([dokument 08, rozdział 12](08-ai-ml.md#12-ograniczenia-i-ryzyka)) |

## 7. Weryfikacja w dowodzie wykonalności (23.11.2026)

Dowód wykonalności ([dokument 13](13-dowod-wykonalnosci.md)) sprawdził działania redukujące najpoważniejszych zagrożeń na działającym środowisku, zanim powstał kod usługi. Diagram pokazuje, gdzie w architekturze działają najważniejsze zagrożenia i które z nich sprawdzono w PoC. Stan po wdrożeniu podają kolumny „Po” i „Weryfikacja” w rozdziale 5.

```mermaid
flowchart TB
    subgraph EDGE["Ośrodek Edge"]
        APP1["app-primary"]
        DB1[("db-primary")]
        T07["T-07 ruch boczny z aplikacji<br/>segmentacja: tests/infra<br/>hardening niewdrożony, US-31"]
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

Zielone — działanie redukujące sprawdzone w PoC; żółte — poza PoC: segmentację sprawdzają testy w `tests/infra/` i SEC-03, a hardening kontenerów (US-31) nie powstał.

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

**Wniosek dla modelu:** Object Lock w SeaweedFS chroni wyłącznie ścieżkę S3. Niezmienność kopii zależy więc także od izolacji wewnętrznych API magazynu i od tego, kto ma dostęp do hosta i wolumenu danych (w produkcji magazyn kopii jako osobna domena zaufania). Przejęty klucz zapisu może ponadto ukryć kopie: nadpisać pliki (np. `backup.info`) albo oznaczyć je jako usunięte. Zwykłe odtworzenie wtedy nie działa, ale poprzednie wersje zostają i pgBackRest odczytuje je kluczem odczytu, bez konta break-glass ([dokument 06, rozdział 5](06-backup-i-dr.md#5-kopie-zapasowe); [test z 27.12.2026](../evidence/SEC/2026-12-27T17-02-43Z-kopia-po-ataku/README.md)). Naprawa repozytorium, żeby znów przyjmowało kopie, jest poza zakresem (US-55, Won't), a RB-03 i ćwiczenie SEC-05 nie powstały (Should, US-62 i US-64).

## 8. Ryzyka rezydualne i ich akceptacja

| Zagrożenie | Ryzyko po działaniach | Uzasadnienie akceptacji |
|---|---|---|
| **T-13 Ciche przerwanie kopii** | **10** | **powyżej progu — do decyzji zespołu (R-6 w ADR-013).** Wiek kopii i wynik testu odtworzenia widać na D1, a odtwarzalność potwierdzają RB-05 i DR-02, ale bez alertu ktoś musi na D1 spojrzeć. Ocenę obniżyłyby alerty AL-08 i AL-09 (US-67) i codzienny test (US-63) |
| **T-17 Utrata hasła szyfrowania kopii** | **10** | **powyżej progu — do decyzji zespołu (R-5 w ADR-013).** Ocenę obniżyłyby udokumentowany depozyt hasła poza hostem i odtworzenie z jego użyciem (DR-03, US-62) |
| T-16 Łańcuch dostaw | 9 | ryzyko zawsze istnieje; wersje są przypięte, ale o nowych podatnościach trzeba dowiadywać się ręcznie, bo skanu obrazów nie ma (US-69) |
| T-08 Awaria ośrodka Edge | 8 | awarii nie da się wyeliminować; projekt ogranicza jej skutki do celów RTO/RPO. Po przełączeniu DR działa bez repliki i bez harmonogramu kopii, a powrót do Edge nie jest zautomatyzowany (US-27) |
| T-15 Ślepa plamka monitoringu | 8 | w laboratorium operator obserwuje D1; w produkcji potrzebne są powiadomienia i Watchdog (US-67) |
| T-20 Uprawnienia narzędzi operatora | 8 | uproszczenie laboratoryjne (ograniczenie L-07); w produkcji wąskie poświadczenia i MFA |
| T-21 Brama jako pojedynczy punkt awarii | 8 | uproszczenie laboratoryjne (ograniczenie L-02); bramę uruchamia ponownie operator, konfiguracja i stan MAINT zostają; opisany wariant produkcyjny |
| T-09 Degradacja WAN | 6 | replikacja asynchroniczna jest świadomym kompromisem (ADR-004); ryzyko monitorujemy alertami AL-04 i AL-07 oraz AI |

T-13 i T-17 nie spełniają kryterium akceptacji z rozdziału 1 (≤ 9). Zespół musi zdecydować, czy wdroży brakujące działanie, czy przyjmie ryzyko w laboratorium; propozycja przyjęcia to R-5 i R-6 w ADR-013 (niżej). Pozostałe ryzyka mieszczą się w kryterium.

**Ryzyka przyjęte w laboratorium** opisuje [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium) (proponowana 27.12.2026, do potwierdzenia przez zespół). Przyjęcie ryzyka nie zmienia ocen z rozdziału 5:

| Nr | Ryzyko przyjęte | Zagrożenie |
|---|---|---|
| R-1 | port gRPC bramy S3 (18333) osiągalny z sieci magazynu | T-22 |
| R-2 | poświadczenie break-glass w katalogu sekretów na hoście | T-03 |
| R-3 | klucz prywatny lokalnego CA w katalogu sekretów na hoście | T-04 |
| R-4 | certyfikat CA ważny 365 dni | T-04 |
| R-5 | hasło szyfrowania kopii bez depozytu poza hostem | T-17 |
| R-6 | brak alertów o wieku kopii i wyniku testu odtworzenia | T-13 |

Odstępstwa wykryte przeglądem konfiguracji (m.in. cztery obrazy działające jako root, brak logu dostępu do S3, telemetria bez TLS) opisuje [dokument 15, rozdział 4](15-przeglad-konfiguracji.md#4-odstępstwa).

## 9. Ryzyka projektowe

| ID | Ryzyko | P×W = R | Działania | Właściciel | Wskaźnik ostrzegawczy |
|---|---|---|---|---|---|
| P-01 | Odbiory dzień po dniu (M3/M4: 11–12.12; M5/M6: 15–16.01) — brak czasu na poprawki | 4×4 = 16 | tor AI/monitoring równolegle od Sprintu 0; artefakty 48 h przed odbiorem (09.12, 10.12, 13.01, 14.01); środowisko demonstracyjne gotowe 08.12; zamrożenie funkcji 10.01.2027 | Lider | < 70% zadań na M3 w kolumnie „Gotowe” w dniu 04.12 |
| P-02 | Złożoność replikacji, pgBackRest i S3 (TLS, uprawnienia, aliasy) | 3×4 = 12 → **2×4 = 8** po PoC | dowód wykonalności przed M2 — **PoC-1 i PoC-2 zaliczone 23.11.2026**; oficjalna dokumentacja; maksymalnie 2 dni na jeden problem; plan B: WAL-G albo `pg_basebackup` z archiwum WAL na S3 | DevOps | regresja testów `tests/infra/` w CI lub błąd w `check-backup.sh` |
| P-03 | Za mało zasobów na laptopach (16 kontenerów w profilach core i monitoring, 19 usług we wszystkich profilach) | 3×3 = 9 | profile Compose, limity zasobów, lekkie obrazy, wyznaczona maszyna demonstracyjna; INT-02 na najsłabszym laptopie zespołu — do wykonania przed M6 | DevOps | `docker stats` > 80% RAM |
| P-04 | Komponenty o niepewnym wsparciu: MinIO CE zarchiwizowane w lutym 2026 i bez oficjalnych obrazów od października 2025; pgBackRest miał w 2026 r. okres niepewności finansowania (obecnie rozwijany, wydanie 2.60.0 z 18.10.2026); Promtail bez wsparcia od 02.03.2026 | 3×3 = 9 | wybór SeaweedFS i Grafana Alloy; przypięte wersje (PoC: SeaweedFS 4.54, pgBackRest 2.60.1); **PoC-2 potwierdził Object Lock i zgodność z pgBackRest**, ujawnił T-22; alternatywy opisane w ADR (RustFS, WAL-G) | Security | brak wydań lub nowe CVE w przypiętych wersjach (wymaga ręcznego sprawdzania — skanu obrazów nie ma, US-69) |
| P-05 | Za mało lub nieadekwatne dane dla AI | 3×3 = 9 | generator syntetyczny (użyty tylko w PoC-3), automatyczne kampanie przebiegów (`make ai-collect`), podział według przebiegów, uczciwe raportowanie także wyniku negatywnego | AI/Monitoring | < 12 przebiegów laboratoryjnych do 08.12 |
| P-06 | Niedostępność członka zespołu lub nierówny wkład | 3×4 = 12 | zastępcy ról, przypisania w GitHub, cotygodniowe spotkanie, wiedza zapisana w repozytorium, deklaracje wkładu | Lider | zadanie bez postępu > 5 dni |
| P-07 | Nieudana demonstracja na audycie lub obronie | 3×4 = 12 | scenariusz demonstracji, próba generalna, nagranie zapasowe, obrazy pobrane wcześniej (praca bez Internetu), środowisko pokazu od zera przez `make demo` lub `make demo-m5` | Lider | próba generalna nieudana |
| P-08 | Przerwa świąteczna (24.12–01.01) zmniejsza przepustowość | 4×2 = 8 | testy DR zaplanowane na 14–23.12 i 02–10.01, bufor czasowy | Lider | testy DR-01/DR-02 niezaczęte do 20.12 |
| P-09 | Rozrost zakresu (rozszerzenia przed MVP) | 3×3 = 9 | MoSCoW; rozszerzenia dopiero po zaliczeniu MVP na M3/M4 — zgodnie z zasadą „rozszerzenia nie zastępują MVP” | Lider | zadania Could w sprincie przed zamknięciem Must |

**Stan 27.12.2026** (na podstawie repozytorium i `evidence/`):

- **P-01** — wskaźnik ostrzegawczy zadziałał: 05.12.2026 wszystkie zadania M3 były otwarte, a odpowiedzią było ograniczenie zakresu ([ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2)). Ryzyko pozostaje aktualne dla M5 i M6.
- **P-02** — zamknięte: replikacja, kopie i odtworzenie działają w docelowym środowisku, DR-01 i DR-02 są zaliczone.
- **P-03** — zużycie pamięci mieści się w 6 GB (PERF-02); do sprawdzenia zostaje najsłabszy laptop zespołu (INT-02).
- **P-05** — wskaźnik zadziałał: na M4 model uczono i oceniano na 9 przebiegach laboratoryjnych, poniżej progu 12. Nowe przebiegi z US-52 posłużyły tylko do oceny. Skutkiem są szerokie przedziały ufności ([dokument 08, rozdział 12](08-ai-ml.md#12-ograniczenia-i-ryzyka)).
- **P-08** — zamknięte: testy DR-01 i DR-02 wykonano 12.12.2026, przed przerwą świąteczną.

## 10. Plan przeglądów modelu

- Przegląd na każdym odbiorze (M3–M6) i po każdej istotnej zmianie architektury (nowy komponent, nowy przepływ, zmiana granicy zaufania).
- Każde nowe zagrożenie dostaje identyfikator T-xx, ocenę, działania i test weryfikujący.
- Wyniki testów aktualizują kolumnę „po” — jeśli test nie przejdzie, ryzyko wraca do oceny „przed” do czasu poprawki (wpis na liście usterek).

**Wykonane przeglądy:**

- **23.11.2026 — po dowodzie wykonalności**, dowód: [docs/13-dowod-wykonalnosci.md](13-dowod-wykonalnosci.md). Dodano zagrożenie T-22 i wyniki PoC.
- **27.12.2026 — przegląd przed audytem M6 (US-33)**, dowód: [docs/15-przeglad-konfiguracji.md](15-przeglad-konfiguracji.md). Zabezpieczenia porównano z działającym środowiskiem, niewdrożone oznaczono, a osiem ocen „po” podniesiono (rozdział 6).

Przeglądów na odbiorach M3 i M4 nie udokumentowano.
