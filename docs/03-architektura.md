# 03. Architektura systemu

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.3 · **Data:** 08.12.2026 · **Właściciel:** Lider/architekt · **Status:** rozdziały 2–6, 11 i 13 zgodne z wdrożonym `docker-compose.yml` (US-15, US-22)

> **Zakres po M2:** priorytety elementów opisanych w tym dokumencie określa [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2) (zaakceptowana przez zespół 07.12.2026). Elementy Won't nie będą realizowane — tutaj: `inet-link` i sieć `net-inet`, `backup-maint`, drugi agent Alloy (`alloy-dr`), mTLS między bramą a ośrodkami, TLS dla telemetrii, przełączenie planowe RB-01P. Elementy Should powstaną dopiero po Must — tutaj: Loki z `socket-proxy`, Alertmanager, Mailpit, `backup-verifier` jako usługa, powrót do Edge RB-04. Opis zaktualizujemy razem z implementacją obszaru, najpóźniej przed M5. **Sieci, strefy, profile i limity (rozdziały 2–6, 11, 13) opisują już stan wdrożony w US-15** — bez `inet-link`, `net-inet` i `backup-maint`, z jednym agentem `alloy`.

## 1. Kontekst i zasady projektowe

Architektura realizuje wzorzec referencyjny tematu 07: **usługa lokalna ↔ replikacja/backup → środowisko zapasowe → monitoring i predykcja awarii**. Zasady, którymi kierujemy się przy decyzjach:

1. **Replikacja to nie kopia zapasowa.** Replika chroni przed awarią ośrodka, ale powiela też błędy i ataki (np. masowe `DELETE`). Dlatego obok repliki są niezmienne kopie z archiwum WAL, pozwalające cofnąć się do punktu w czasie.
2. **Ośrodki są rozdzielone.** Edge i Cloud/DR nie mają wspólnej sieci. Rozmawiają wyłącznie przez dwa jawnie zdefiniowane łącza WAN i tylko w dozwolonych przepływach.
3. **Monitoring nie może paść razem z tym, co monitoruje.** Telemetria i AI działają w strefie chmurowej; agenty w ośrodkach wysyłają dane na zewnątrz (połączenia wychodzące).
4. **Przełączenie jest jawną decyzją z odgrodzeniem starego ośrodka** (fencing), żeby nie dopuścić do split-brain.
5. **Wszystko jako kod i wszystko mierzalne.** Konfiguracja jest w repozytorium, a każdy test DR kończy się automatycznym raportem RTO/RPO.

Nazwy komponentów (C01–C24), sieci (N01–N13), przepływów (F01–F17) i granic zaufania (TB1–TB7) są wspólne dla całej dokumentacji.

## 2. Widok logiczny

```mermaid
flowchart TB
    subgraph CLIENT["Strefa klienta (Internet)"]
        direction LR
        LG["loadgen<br/>ruch użytkowników"]
        RP["rpo-probe<br/>zapisy kontrolne"]
    end
    GW["gateway<br/>HAProxy: TLS, health-check, przełączanie ruchu"]
    subgraph EDGE["Ośrodek lokalny Edge (biuro ACME)"]
        APP1["app-primary<br/>usługa zamówień"]
        DB1[("db-primary<br/>PostgreSQL + pgBackRest")]
        BS["backup-scheduler"]
    end
    VPN["vpn-link<br/>tunel site-to-site (WAN)"]
    subgraph DR["Ośrodek zapasowy Cloud/DR"]
        APP2["app-standby<br/>warm standby"]
        DB2[("db-replica<br/>hot standby")]
        subgraph VAULT["Strefa kopii (sejf)"]
            S3[("object-storage<br/>SeaweedFS S3<br/>wersjonowanie + Object Lock")]
            VER["backup-verifier"]
        end
    end
    subgraph MON["Monitoring i AI (chmura)"]
        direction LR
        PROM["Prometheus<br/>+ Alertmanager"]
        AIP["ai-predictor"]
        GRAF["Grafana + Loki"]
        MAIL["Mailpit"]
    end
    LG -->|HTTPS| GW
    RP -->|HTTPS| GW
    GW -->|"ruch aktywny"| APP1
    GW -.->|"serwer zapasowy"| APP2
    APP1 --> DB1
    BS --> DB1
    APP2 --> DB2
    DB1 -->|"replikacja TLS"| VPN
    DB1 -->|"WAL i kopie"| VPN
    VPN --> DB2
    VPN --> S3
    DB2 -->|archive-get| S3
    VER --> S3
    DB1 -.->|"telemetria (Alloy)"| PROM
    DB2 -.->|"telemetria (Alloy)"| PROM
    PROM <--> AIP
    PROM --> GRAF
    PROM --> MAIL
```

Strzałki pokazują kierunek przepływu danych. Połączenie replikacyjne inicjuje replika (DR → Edge przez tunel), a dane płyną z Edge do DR.

## 3. Wykaz komponentów

| ID | Usługa (Compose) | Strefa | Funkcja | Technologia | Porty wewnętrzne | Dostęp z hosta | Właściciel |
|---|---|---|---|---|---|---|---|
| C01 | `gateway` | brama globalna | jedyny punkt wejścia, TLS, health-check, przełączanie ruchu, limity żądań | HAProxy (LTS) | 443, 8404 (metryki) | 127.0.0.1:8443 | Lider |
| C02 | — | — | Won't (ADR-012): bez symulacji łącza internetowego — brama łączy się z Edge bezpośrednio przez `net-edge-dmz` | — | — | — | — |
| C03 | `app-primary` | Edge | usługa zamówień — instancja główna | Python 3.12, FastAPI, Uvicorn | 8443 (TLS) | brak | Lider |
| C04 | `db-primary` | Edge | baza główna, źródło replikacji, archiwizacja WAL | PostgreSQL 18 + pgBackRest ≥ 2.60 | 5432 (TLS) | brak | DevOps |
| C05 | `backup-scheduler` | Edge (po przełączeniu wariant DR) | harmonogram kopii pełnych i różnicowych, retencja (`expire`) | pgBackRest, supercronic | — (z bazą przez gniazdo uniksowe) | brak | DevOps |
| C06 | `vpn-link` | WAN | symulacja tunelu site-to-site: replikacja i kopie; jedyna ścieżka danych Edge↔DR | Toxiproxy | 15432, 18333 (proxy), 8474 (API tylko w `net-chaos`) | API: 127.0.0.1:8475 | DevOps |
| C07 | `db-replica` | Cloud/DR | replika hot standby, po promocji baza główna | PostgreSQL 18 + pgBackRest | 5432 (TLS) | brak | DevOps |
| C08 | `app-standby` | Cloud/DR | usługa zamówień — instancja zapasowa (warm) | jak C03 | 8443 (TLS) | brak | Lider |
| C09 | `object-storage` | Cloud/DR, strefa kopii | repozytorium kopii (S3), wersjonowanie, Object Lock | SeaweedFS | 8333 (S3, TLS), metryki | brak | Security |
| C10 | `backup-verifier` | Cloud/DR, strefa kopii | cykliczna weryfikacja kopii i test odtworzenia | pgBackRest + efemeryczny PostgreSQL | — | brak | Security |
| C11 | — | — | Won't (ADR-012): retencję ustawia konfiguracja pgBackRest (US-22) | — | — | — | — |
| C12 | `prometheus` | monitoring | metryki, reguły alertów, odbiór remote-write | Prometheus 3.x | 9090 | brak (przez Grafanę) | AI/Monitoring |
| C13 | `alertmanager` | monitoring | routing, grupowanie i wyciszanie alertów | Alertmanager | 9093 | brak | Security |
| C14 | `grafana` | monitoring | dashboardy, status ciągłości działania | Grafana | 3000 | 127.0.0.1:3000 | AI/Monitoring |
| C15 | `loki` | monitoring | centralne logi | Loki 3.x | 3100 | brak | AI/Monitoring |
| C16 | `alloy` | monitoring (agent obu ośrodków) | zbieranie metryk z Edge i DR, wysyłka do monitoringu — jeden agent zamiast dwóch (ADR-012) | Grafana Alloy | 12345 (lokalnie) | brak | AI/Monitoring |
| C17 | `socket-proxy` | monitoring (pomocniczy) | dostęp do logów kontenerów tylko do odczytu | docker-socket-proxy | 2375 | brak | AI/Monitoring |
| C18 | `pg-exporter-edge`, `pg-exporter-dr`, `node-exporter-edge`, `node-exporter-dr` | Edge, DR | metryki bazy, wolumenów i wyników kopii | postgres_exporter, node_exporter | 9187, 9100 | brak | AI/Monitoring |
| C19 | `blackbox` | monitoring | sondy HTTPS dostępności „z zewnątrz” | blackbox_exporter | 9115 | brak | AI/Monitoring |
| C20 | `ai-predictor` | monitoring | ocena ryzyka awarii, metryka `feniks_failure_risk` | Python, scikit-learn | 8000 | brak | AI/Monitoring |
| C21 | `mailpit` | monitoring | odbiornik powiadomień e-mail do demonstracji | Mailpit | 1025 (SMTP), 8025 (UI) | 127.0.0.1:8025 | Security |
| C22 | `loadgen` | klient | ruch syntetyczny (handlowcy, klienci B2B) | Locust | 8089 (UI) | 127.0.0.1:8089 | Lider |
| C23 | `rpo-probe` | klient | zapisy kontrolne z numerem sekwencji, pomiar RTO/RPO | Python | 9101 (metryki) | brak | AI/Monitoring |
| C24 | narzędzia operatora | host | failover, restore, failback, scenariusze awarii, PKI, sekrety | Makefile, bash, Python, docker CLI | — | — | DevOps, Security |

## 4. Strefy i segmentacja sieci

Każda strefa ma własne sieci Dockera. Kontener podłączony do kilku sieci **nie przekazuje** ruchu między nimi (brak routingu), więc dostępność usług wynika wyłącznie z członkostwa w sieciach. Domyślnie wszystko jest zabronione — dozwolone są tylko przepływy z rozdziału 5.

Tabela opisuje stan wdrożony w [`docker-compose.yml`](../docker-compose.yml) (US-15, US-18). Podsieci są stałe, bo `pg_hba` ogranicza dostęp do baz według sieci. Usługi oznaczone „z US-…” dołączą do sieci razem ze swoimi zadaniami. Zgodność pliku Compose z tą tabelą sprawdza [`tests/infra/test_compose.py`](../tests/infra/test_compose.py).

| ID | Sieć | Podsieć | Typ | Członkowie | Przeznaczenie |
|---|---|---|---|---|---|
| N01 | `net-client` | 10.207.1.0/24 | bridge (port bramy na 127.0.0.1) | `gateway`, `blackbox`; `loadgen`, `rpo-probe` — z ich zadaniami | ruch użytkowników do bramy |
| N02 | — | — | — | — | Won't (ADR-012): `net-inet` usunięta razem z `inet-link`, numer zarezerwowany |
| N03 | `net-edge-dmz` | 10.207.3.0/24 | internal | `gateway`, `blackbox`, `app-primary` | strefa wejściowa Edge — brama i sonda łączą się z aplikacją bezpośrednio |
| N04 | `net-edge-data` | 10.207.4.0/24 | internal | `app-primary`, `db-primary`, `pg-exporter-edge`, `node-exporter-edge`, `alloy` | warstwa danych Edge; `backup-scheduler` nie należy do N04 — z bazą łączy się przez jej gniazdo uniksowe we wspólnym wolumenie (US-22) |
| N05 | `net-vpn-edge` | 10.207.5.0/24 | internal | `db-primary`, `backup-scheduler`, `vpn-link` (10.207.5.10, alias `dr-s3.vpn`) | wejście tunelu po stronie Edge |
| N06 | `net-vpn-cloud` | 10.207.6.0/24 | internal | `vpn-link` (10.207.6.10, alias `edge-db.vpn`), `db-replica`, `object-storage` | wyjście tunelu po stronie chmury |
| N07 | `net-dr-front` | 10.207.7.0/24 | internal | `gateway`, `blackbox`, `app-standby` | strefa wejściowa DR |
| N08 | `net-dr-data` | 10.207.8.0/24 | internal | `app-standby`, `db-replica`, `pg-exporter-dr`, `node-exporter-dr`, `alloy` | warstwa danych DR |
| N09 | `net-dr-vault` | 10.207.9.0/24 | internal | `object-storage`; `backup-verifier` — z US-24 | strefa kopii (sejf) |
| N10 | `net-mgmt` | 10.207.10.0/24 | internal | `prometheus`, `grafana`, `blackbox`, `gateway`, `alloy`; `ai-predictor`, `rpo-probe` — z ich zadaniami; `alertmanager`, `loki`, `mailpit` — Should | monitoring i zarządzanie |
| N11 | `net-logs` | — | internal | `socket-proxy`, `alloy` — Should, powstaje razem z Loki (US-65) | odczyt logów kontenerów |
| N12 | `net-ops` | 10.207.12.0/24 | bridge (porty na 127.0.0.1) | `grafana`; `loadgen` — z jego zadaniem; `mailpit` — Should | interfejsy operatora |
| N13 | `net-chaos` | 10.207.13.0/24 | bridge (porty na 127.0.0.1) | `vpn-link` (10.207.13.10 — API sterujące) | API wstrzykiwania awarii dla skryptów na hoście |

Najważniejsze konsekwencje segmentacji (weryfikowane testami SEC-03 i SEC-08; część statyczną sprawdza `tests/infra/test_compose.py`):

- aplikacje (`app-primary`, `app-standby`) **nie mają żadnej ścieżki** do magazynu kopii ani do tunelu WAN;
- Edge i DR nie mają wspólnej sieci — jedyną ścieżką danych między nimi są proxy `vpn-link` (15432: replikacja, 18333: kopie); brama łączy się z każdym ośrodkiem bezpośrednio (N03, N07);
- proxy `vpn-link` nasłuchują tylko po swojej stronie tunelu, a jego API sterujące — tylko w `net-chaos`, więc z ośrodków nie da się wyłączyć ani spowolnić tunelu;
- jeden agent `alloy` jest podłączony do warstw danych obu ośrodków (ADR-012); kontener w kilku sieciach nie przekazuje ruchu, więc nie tworzy drugiej ścieżki baza ↔ baza ani baza ↔ S3. Ryzyko szczątkowe: przejęty agent mógłby łączyć się z usługami obu warstw danych — dlatego nie dostaje żadnych haseł, a `pg_hba` wymaga od każdej roli hasła SCRAM;
- z sieci klienta dostępny jest wyłącznie port 443 bramy;
- interfejsy zarządcze są publikowane tylko na 127.0.0.1 hosta.

**TLS przez proxy.** Toxiproxy działa na poziomie TCP, więc TLS jest zestawiany od końca do końca. Klienci łączą się z aliasami sieciowymi proxy (`edge-db.vpn`, `dr-s3.vpn`), dlatego certyfikaty `db-primary` i `object-storage` zawierają te aliasy w polu SAN — weryfikacja nazwy hosta (`verify-full`) działa bez wyjątków.

## 5. Przepływy danych

**Przepływy danych biznesowych i kopii (F01–F11)**

```mermaid
flowchart TB
    subgraph Z0["Strefa klienta (niezaufana)"]
        direction LR
        LG["loadgen"]
        RP["rpo-probe"]
    end
    subgraph Z1["Brama globalna"]
        GW["gateway"]
    end
    subgraph Z3["Łącze WAN"]
        VPN["vpn-link"]
    end
    subgraph Z2["Ośrodek Edge"]
        APP1["app-primary"]
        DB1[("db-primary")]
        BS["backup-scheduler"]
    end
    subgraph Z4["Ośrodek Cloud/DR"]
        APP2["app-standby"]
        DB2[("db-replica")]
    end
    subgraph Z5["Strefa kopii (sejf)"]
        S3[("object-storage")]
        VER["backup-verifier"]
    end
    LG -->|F01| GW
    RP -->|F02| GW
    GW -->|F03| APP1
    GW -->|F04| APP2
    APP1 -->|F05| DB1
    APP2 -->|F06| DB2
    DB1 <-->|F07| VPN
    VPN <-->|F07| DB2
    DB1 -->|F08| VPN
    BS -->|F08| VPN
    VPN -->|F08| S3
    DB2 -->|F09| S3
    VER -->|F10| S3
    style Z0 stroke-dasharray: 6 4
    style Z1 stroke-dasharray: 6 4
    style Z2 stroke-dasharray: 6 4
    style Z3 stroke-dasharray: 6 4
    style Z4 stroke-dasharray: 6 4
    style Z5 stroke-dasharray: 6 4
```

**Przepływy telemetrii i administracji (F12–F17)**

```mermaid
flowchart TB
    subgraph Z7["Strefa administracyjna"]
        direction LR
        OP["operator i skrypty"]
        CI["GitHub Actions"]
        REPO["repozytorium Git"]
    end
    subgraph Z2["Ośrodek Edge"]
        XE["eksportery Edge"]
    end
    subgraph Z4["Ośrodek Cloud/DR"]
        XD["eksportery DR"]
        DB2[("db-replica")]
    end
    AL["alloy<br/>(jeden agent w sieciach danych obu ośrodków)"]
    subgraph Z1["Brama globalna"]
        GW["gateway"]
    end
    subgraph Z6["Monitoring"]
        PROM["prometheus"]
        LOKI["loki"]
        AM["alertmanager"]
        AIP["ai-predictor"]
        MAIL["mailpit"]
    end
    CI <-->|F17| REPO
    OP -->|F16| GW
    OP -->|F16| DB2
    AL -->|odczyt metryk| XE
    AL -->|odczyt metryk| XD
    AL -->|F12| PROM
    AL -.->|"F12 (Should)"| LOKI
    PROM -->|F13| GW
    AIP <-->|F14| PROM
    PROM --> AM
    AM -->|F15| MAIL
    style Z1 stroke-dasharray: 6 4
    style Z2 stroke-dasharray: 6 4
    style Z4 stroke-dasharray: 6 4
    style Z6 stroke-dasharray: 6 4
    style Z7 stroke-dasharray: 6 4
```

Przerywane ramki to strefy zaufania; każde przejście strzałki przez ramkę to przekroczenie granicy zaufania (rozdział 6). Strzałki wskazują stronę, która nawiązuje połączenie; F07 ma strzałkę dwukierunkową, bo połączenie nawiązuje replika, a dane płyną z Edge do DR.

| ID | Źródło → cel | Protokół / port | Ochrona transmisji | Uwierzytelnienie i autoryzacja | Granica |
|---|---|---|---|---|---|
| F01 | `loadgen` (użytkownicy) → `gateway` | HTTPS 443 | TLS 1.3 (min. 1.2), certyfikat z lokalnego CA | klucz API w nagłówku `X-API-Key`, zakres `orders:*` | TB1 |
| F02 | `rpo-probe` → `gateway` | HTTPS 443 | jak F01 | klucz API, zakres `probe:write` | TB1 |
| F03 | `gateway` → `app-primary` (przez `net-edge-dmz`) | HTTPS 8443 | TLS z weryfikacją certyfikatu (mTLS — Won't, ADR-012) | health-check `/health/ready` | TB2 |
| F04 | `gateway` → `app-standby` (przez `net-dr-front`) | HTTPS 8443 | TLS z weryfikacją (mTLS — Won't) | jak F03 | TB3 |
| F05 | `app-primary` → `db-primary` | PostgreSQL 5432 | TLS, `sslmode=verify-full` | SCRAM-SHA-256, rola `app_rw` | wewnątrz Edge |
| F06 | `app-standby` → `db-replica` | PostgreSQL 5432 | TLS, `sslmode=verify-full` | SCRAM-SHA-256, `app_rw` (do promocji tylko odczyt) | wewnątrz DR |
| F07 | `db-replica` → `vpn-link` → `db-primary` | replikacja strumieniowa 5432 (proxy 15432) | TLS `verify-full` (SAN z aliasem tunelu) | SCRAM-SHA-256, rola `replicator` (tylko REPLICATION); `pg_hba` dopuszcza wyłącznie adres tunelu | TB4 |
| F08 | `db-primary`, `backup-scheduler` (pgBackRest) → `vpn-link` → `object-storage` | S3 HTTPS 8333 (proxy 18333) | TLS + szyfrowanie po stronie klienta AES-256 | klucz `pgbr-writer-edge` (zapis, odczyt, lista; bez trwałego usuwania wersji) | TB4, TB5 |
| F09 | `db-replica` → `object-storage` | S3 HTTPS 8333 | TLS + AES-256 | `pgbr-reader` (archive-get); po promocji `pgbr-writer-dr` | TB5 |
| F10 | `backup-verifier` → `object-storage` | S3 HTTPS 8333 | TLS + AES-256 | `pgbr-reader` (tylko odczyt) | wewnątrz strefy kopii |
| F11 | — | — | — | Won't (ADR-012): bez `backup-maint`; retencję wykonuje pgBackRest w ramach F08 | — |
| F12 | `alloy` → `prometheus`; `loki` — Should | HTTP remote-write; Loki push — Should | sieć izolowana; TLS — Could | basic auth / nagłówek tenanta | TB6 |
| F13 | `prometheus` → `gateway`, `blackbox`, `ai-predictor`, `rpo-probe`, `alertmanager` | HTTP (scrape) | sieć izolowana `net-mgmt` | — | wewnątrz monitoringu |
| F14 | `ai-predictor` ↔ `prometheus` | HTTP API (PromQL), scrape | sieć izolowana `net-mgmt` | token / basic auth — Should | wewnątrz monitoringu |
| F15 | `alertmanager` → `mailpit` | SMTP 1025 | sieć izolowana (laboratorium) | — | wewnątrz monitoringu |
| F16 | operator → `grafana`, `mailpit`, skrypty (runtime API HAProxy, PostgreSQL `dr_operator`, API Toxiproxy) | HTTP(S) na 127.0.0.1, gniazdo uniksowe, docker CLI | wyłącznie localhost hosta | konta Grafany, rola `dr_operator`, dostęp do hosta | TB7 |
| F17 | GitHub Actions ↔ repozytorium | HTTPS | TLS | token CI z minimalnymi uprawnieniami (`contents: read`) | TB7 |

Logi kontenerów (Should, US-65) agent `alloy` odczyta przez `socket-proxy` (sieć N11), który przepuszcza wyłącznie zapytania odczytu — bez montowania `docker.sock` do agenta (ADR-007).

## 6. Granice zaufania

| ID | Granica | Co przez nią przechodzi | Główne zabezpieczenia |
|---|---|---|---|
| TB1 | Internet ↔ brama | F01, F02 | TLS, klucze API z zakresami, limity żądań, blokada ścieżek `/metrics` i `/lab/*` na bramie |
| TB2 | Brama ↔ Edge | F03 | TLS z weryfikacją, ruch tylko do backendu zdrowego według health-checku |
| TB3 | Brama ↔ Cloud/DR | F04 | TLS z weryfikacją |
| TB4 | Edge ↔ Cloud/DR (tunel `vpn-link`) | F07, F08 | tylko dwa przepływy, TLS z weryfikacją nazwy, osobne poświadczenia, szyfrowanie kopii |
| TB5 | Strefa aplikacyjna DR ↔ strefa kopii | F08, F09 | aplikacje bez łączności; tylko pgBackRest, weryfikator i retencja z osobnymi kluczami; Object Lock |
| TB6 | Ośrodki ↔ monitoring | F12 | jedynym mostem jest agent `alloy`: odczytuje metryki w sieciach danych ośrodków i sam wysyła je na zewnątrz — Prometheus nie łączy się z ośrodkami; agent nie dostaje haseł do baz |
| TB7 | Strefa administracyjna (operator, CI, repozytorium) ↔ środowisko | F16, F17 | dostęp tylko z hosta, ślad audytu działań, akcje CI przypięte do SHA, skan sekretów |

## 7. Działanie w trybie normalnym

1. Użytkownicy (`loadgen`) i sonda `rpo-probe` wysyłają żądania HTTPS do bramy (F01, F02).
2. Brama kieruje ruch do `app-primary` w Edge (serwer aktywny), a `app-standby` utrzymuje jako serwer zapasowy (`backup`). Health-check `GET /health/ready` co 2 s; serwer uznawany za niedostępny po 3 nieudanych próbach.
3. `app-primary` zapisuje zamówienia w `db-primary` (F05). Każdy zatwierdzony zapis trafia do WAL.
4. `db-replica` pobiera WAL przez tunel (F07) i odtwarza go na bieżąco (hot standby, tylko odczyt). `app-standby` jest uruchomiona, ale zgłasza „niegotowa” (`/health/ready` = 503), dopóki baza jest w trybie odtwarzania — brama nie wyśle do niej ruchu przed promocją.
5. `db-primary` archiwizuje każdy segment WAL do S3 (najpóźniej co 60 s), a `backup-scheduler` wykonuje kopie pełne i różnicowe (F08) — dane są szyfrowane przed opuszczeniem Edge.
6. `backup-verifier` codziennie odtwarza najnowszą kopię w efemerycznej instancji i sprawdza integralność danych (F10).
7. Agent `alloy` wysyła metryki do monitoringu (F12; logi — Should); `ai-predictor` co 15 s oblicza ryzyko awarii (F14); alerty trafiają do Mailpit (F15).

## 8. Przełączenie awaryjne (failover)

```mermaid
sequenceDiagram
    autonumber
    participant CH as Chaos
    participant E as Edge
    participant P as rpo-probe
    participant M as Monitoring
    actor OP as Operator
    participant GW as Brama
    participant R as db-replica
    participant S as app-standby
    CH->>E: awaria (T_fail)
    P->>GW: zapis kontrolny
    GW-->>P: 503
    M->>OP: alert po 30 s (T_detect)
    OP->>GW: edge = MAINT (T_decision)
    OP->>E: fencing
    OP->>R: odczyt LSN
    OP->>R: pg_promote()
    R-->>S: baza zapisywalna
    GW->>S: health-check 200
    P->>GW: zapis kontrolny
    GW-->>P: 201 (T_restored)
    OP->>GW: test dymny
    Note over OP,P: RTO = T_restored − T_fail
```

Odgrodzenie Edge (krok 6–7) poprzedza promocję. Stan MAINT serwera `edge` jest utrwalany w pliku stanu bramy, więc gdy Edge wróci, nie odbierze ruchu automatycznie. Powrót odbywa się wyłącznie planowo, po odbudowie Edge jako repliki (runbook RB-04). Szczegółowe kroki, czasy docelowe i wariant planowy (RB-01P, RPO = 0): [06. Kopie i odtwarzanie](06-backup-i-dr.md).

## 9. Odtworzenie do punktu w czasie (PITR)

```mermaid
sequenceDiagram
    autonumber
    actor OP as Operator
    participant GW as Brama
    participant DB as db-primary
    participant REPO as Repozytorium S3
    participant NEW as db-restore
    participant APP as app-primary
    Note over DB: T_corrupt, uszkodzenie danych (S6) trafia też do repliki
    OP->>GW: wstrzymanie zapisów, MAINT (T_decision)
    OP->>DB: pg_switch_wal()
    OP->>OP: T_target z logu audytu
    OP->>REPO: restore do T_target (klucz tylko do odczytu)
    REPO-->>NEW: kopia i WAL do T_target
    NEW->>NEW: odtworzenie WAL, promocja
    OP->>NEW: pg_amcheck, złota suma, liczności
    OP->>APP: przełączenie na odtworzoną bazę
    OP->>GW: wznowienie ruchu (T_restored)
    Note over OP,NEW: potem odbudowa repliki DR i nowa kopia pełna
```

Ten scenariusz pokazuje, dlaczego sama replika nie wystarcza: uszkodzenie danych trafia do DR w ciągu sekund, a jedynym ratunkiem jest archiwum WAL w niezmiennym magazynie.

## 10. Stany ośrodków

```mermaid
stateDiagram-v2
    state "Praca normalna, Edge aktywny" as NORMAL
    state "Degradacja, alert predykcyjny" as DEGRADED
    state "Awaria Edge" as OUTAGE
    state "Przełączanie RB-01" as FAILOVER
    state "DR aktywny, Edge odgrodzony" as DR_ACTIVE
    state "Odbudowa Edge jako repliki" as REBUILD
    state "Planowy powrót RB-04" as SWITCHBACK
    [*] --> NORMAL
    NORMAL --> DEGRADED : ryzyko AI powyżej progu
    DEGRADED --> NORMAL : przyczyna usunięta
    DEGRADED --> FAILOVER : planowe przełączenie RB-01P
    NORMAL --> OUTAGE : awaria nagła
    DEGRADED --> OUTAGE : awaria narastająca
    OUTAGE --> FAILOVER : alert i decyzja operatora
    FAILOVER --> DR_ACTIVE : promocja repliki
    DR_ACTIVE --> REBUILD : Edge naprawiony
    REBUILD --> SWITCHBACK : replika zsynchronizowana
    SWITCHBACK --> NORMAL : przełączenie planowe, RPO = 0
```

## 11. Wdrożenie: profile Compose i zasoby

| Profil | Usługi | Limity w Compose (CPU, pamięć) |
|---|---|---|
| `core` | `gateway`, `app-primary`, `app-standby`, `db-primary`, `db-replica`, `vpn-link`, `object-storage`, `backup-scheduler` | 5,0 CPU, 2,25 GiB |
| `monitoring` | `prometheus`, `grafana`, `alloy`, `pg-exporter-edge`, `pg-exporter-dr`, `node-exporter-edge`, `node-exporter-dr`, `blackbox`; `loki`, `socket-proxy`, `alertmanager`, `mailpit` — Should | 3,75 CPU, 1,7 GiB |
| `ai` | `ai-predictor` — z US-42 | ok. 0,3 GB (szacunek) |
| `backup-ops` | `backup-verifier` na żądanie (RB-05) — z US-24 | ok. 0,5 GB okresowo (szacunek) |
| `test` | `loadgen`, `rpo-probe` — z ich zadaniami | ok. 0,3 GB (szacunek) |
| **Razem** | 16 usług (US-15, US-22), docelowo 20 w Must | **3,9 GiB limitów** dla `core` i `monitoring`; z pozostałymi ok. 5,0 GB (zalecane ≥ 6 GB dla Dockera) |

Wszystkie usługi mają profil (samo `docker compose up` niczego nie uruchamia), limity pamięci i CPU, etykietę `feniks.lab=true` oraz etykietę `feniks.site` (`edge`, `dr`, `global`, `mgmt`, `client`), według której agenty przypisują telemetrię do ośrodka. Żadna usługa nie ma polityki `restart` — awaria wstrzyknięta w teście trwa do decyzji operatora, więc odgrodzony Edge nie wraca sam. Zużycie zmierzone przy pierwszym uruchomieniu (07.12.2026, bez ruchu): Grafana ok. 200 MiB, SeaweedFS ok. 150 MiB, Alloy ok. 60 MiB, PostgreSQL ok. 30 MiB — limity mają zapas na ruch i kopie. Pomiar z 08.12.2026 (`memory.stat` cgroup, bez pamięci podręcznej plików, którą jądro zwalnia przy limicie): Grafana bez dashboardów ma już 200–240 MiB pamięci własnej, więc przy limicie 384 MiB brakowało zapasu na dashboardy i reguły (US-36) — ma limit 512 MiB; Alloy ok. 60 MiB, PostgreSQL i Prometheus poniżej 40 MiB. Kopie pgBackRest (US-22, 08.12.2026): `backup-scheduler` ok. 15 MiB, w trakcie kopii do 45 MiB (limit 128 MiB); SeaweedFS bez limitu pamięci Go dochodził po serii kopii do swojego limitu 384 MiB — ma `GOMEMLIMIT=300MiB`, a pgBackRest pakuje małe pliki w paczki (`repo1-bundle=y`); po 12 kolejnych kopiach SeaweedFS ma ok. 130 MiB pamięci własnej.

## 12. MVP a rozszerzenia

Poziomy po M2 według [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2):

| Element architektury | Poziom |
|---|---|
| Strefy Edge, DR i monitoring w osobnych sieciach; ruch Edge↔DR tylko przez `vpn-link` | Must |
| Replikacja strumieniowa, pgBackRest do S3 z Object Lock, test integralności kopii na żądanie (RB-05) | Must |
| Brama z serwerem zapasowym, odgrodzenie i utrwalony stan MAINT | Must |
| Monitoring (Prometheus, Grafana, jeden agent Alloy, exportery, blackbox) i `ai-predictor` | Must |
| Loki i `socket-proxy` (centralne logi) | Should |
| Alertmanager i Mailpit (powiadomienia) | Should |
| `backup-verifier` jako usługa z codziennym testem odtworzenia | Should |
| `inet-link` (degradacja ścieżki użytkowników do Edge) | Won't |
| mTLS między bramą a ośrodkami | Won't |
| Osobny agent Alloy dla DR | Won't |
| `backup-maint` (retencję ustawia pgBackRest) | Won't |
| TLS dla telemetrii (remote-write, Loki) | Won't |
| Automatyczne przełączenie z alertu | Won't |

## 13. Laboratorium a wdrożenie produkcyjne

| Element laboratoryjny | Odpowiednik produkcyjny |
|---|---|
| sieci Dockera na jednym hoście | dwie fizyczne lokalizacje: biuro i region chmury |
| `vpn-link` (Toxiproxy) | tunel IPsec lub WireGuard site-to-site |
| bezpośrednie połączenie brama → Edge (bez symulacji łącza — `inet-link` jest Won't) | łącze internetowe biura z publicznym adresem |
| `gateway` (jeden HAProxy) | globalny load balancer lub DNS failover z niskim TTL |
| `object-storage` (SeaweedFS, jeden węzeł) | usługa obiektowa chmury z Object Lock i replikacją między strefami |
| `db-replica` w kontenerze | maszyna wirtualna lub zarządzana usługa w regionie chmury |
| skrypt failover uruchamiany przez operatora | orkiestrator HA z kworum, fencing przez API chmury lub IPMI |
| Mailpit | e-mail, SMS, komunikator dyżurny |
| lokalne CA | firmowe PKI lub certyfikaty zarządzane |

Konsekwencje tych uproszczeń opisują ograniczenia L-01…L-11 w [dokumencie 12](12-srodowisko-i-powtarzalnosc.md).

## 14. Powiązane decyzje

ADR-001 (symulacja chmury), ADR-003 (Docker Compose), ADR-004 (replikacja + pgBackRest), ADR-005 (SeaweedFS zamiast MinIO), ADR-006 (HAProxy i półautomatyczny failover), ADR-007 (stos monitoringu, brak `docker.sock` w agentach), ADR-010 (Toxiproxy jako jedyna ścieżka WAN) — [11. Dziennik decyzji](11-dziennik-decyzji.md).
