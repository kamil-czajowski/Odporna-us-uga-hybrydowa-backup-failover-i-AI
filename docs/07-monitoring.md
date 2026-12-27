# 07. Monitoring i alerty

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** AI/Monitoring (reguły alertów: Security) · **Status:** wersja końcowa (M7)

> **Zakres:** dokument opisuje monitoring wdrożony w profilu `monitoring`, w zakresie z [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2). Niezrealizowane elementy Should i elementy Won't są oznaczone w tekście.

## 1. Cele

1. Centralnie zbierać metryki z więcej niż jednego źródła: obu ośrodków, bramy, repozytorium kopii, sond i modułu AI (centralne logi — niezrealizowane, US-65).
2. Pokazywać w jednym miejscu **status ciągłości działania**: który ośrodek obsługuje ruch, czy replika nadąża, czy kopie są świeże i odtwarzalne, jakie jest ryzyko awarii.
3. Wykrywać niedostępność w ≤ 60 s (NFR-05) i ostrzegać o awarii, zanim nastąpi (alert predykcyjny).
4. Dostarczać danych do pomiaru RTO/RPO i do trenowania modelu AI.
5. Działać niezależnie od Edge — monitoring nie może paść razem z tym, co monitoruje.

## 2. Architektura telemetrii

```mermaid
flowchart LR
    subgraph EDGE["Ośrodek Edge"]
        A1["app-primary /metrics"]
        PE["pg-exporter-edge"]
        BM[("backup-metrics<br/>wiek kopii, wynik RB-05")]
        NE["node-exporter-edge"]
    end
    subgraph DR["Ośrodek Cloud/DR"]
        A2["app-standby /metrics"]
        PD["pg-exporter-dr"]
        ND["node-exporter-dr"]
    end
    AL["alloy<br/>jeden agent, tylko metryki"]
    GW["gateway /metrics"]
    RP["rpo-probe /metrics"]
    subgraph MON["Monitoring (chmura)"]
        PROM["Prometheus<br/>+ reguły alertów"]
        BB["blackbox"]
        AIP["ai-predictor"]
        GRAF["Grafana<br/>dashboard D1"]
    end
    BM --> NE
    A1 & PE & NE --> AL
    A2 & PD & ND --> AL
    AL -->|remote-write| PROM
    BB & GW & RP --> PROM
    PROM -->|PromQL| AIP
    AIP -->|feniks_failure_risk| PROM
    PROM --> GRAF
```

- **Agent Alloy** (jeden dla obu ośrodków) odczytuje metryki w sieciach danych Edge i DR i **wysyła je na zewnątrz** do Prometheusa: remote-write zwykłym HTTP bez uwierzytelnienia, w wewnętrznej sieci `net-mgmt` (TLS — Won't; [odstępstwo K-42](15-przeglad-konfiguracji.md#4-odstępstwa)). Prometheus nie łączy się z ośrodkami — tak jak w typowym biurze za NAT-em.
- **Sondy blackbox** sprawdzają usługę z perspektywy klienta: przez bramę oraz bezpośrednio do każdego ośrodka. Z monitoringu do ośrodków łączą się tylko one i agent.
- **Niezrealizowane (Should):** Loki i `socket-proxy` dla logów kontenerów (US-65), Alertmanager i Mailpit dla powiadomień (US-67). Żaden kontener nie dostaje `docker.sock` (ADR-007).

## 3. Katalog metryk

| Obszar | Metryki | Źródło | Zastosowanie |
|---|---|---|---|
| Dostępność | `probe_success`, `probe_duration_seconds`, `probe_ssl_earliest_cert_expiry` dla celów `gateway`, `edge`, `dr-live`, `dr-ready` | blackbox | SLI, AL-01, AL-02, etykiety awarii i cechy AI |
| Brama | `haproxy_server_status`, `haproxy_backend_active_servers`, `haproxy_backend_http_responses_total` | `gateway` | aktywny ośrodek (D1) |
| Aplikacja | `http_requests_total`, `http_request_duration_seconds` (histogram), `process_resident_memory_bytes`, `process_cpu_seconds_total`, `feniks_orders_created_total` | `app-primary`, `app-standby` | AL-12, AL-13, cechy AI |
| Baza | `pg_up`, liczba połączeń, opóźnienie replikacji (sekundy i bajty), błędy i wiek archiwizacji WAL, rozmiar WAL, WAL zatrzymany przez slot | postgres_exporter | AL-04, AL-07, D1, cechy AI |
| Wolumeny | `node_filesystem_avail_bytes`, `node_filesystem_size_bytes` dla wolumenu WAL (`/wal`, tylko z nakładką S1) | node_exporter | D1, cechy AI |
| Kopie | `feniks_backup_last_success_timestamp_seconds{type}`, `feniks_backup_count`, `feniks_restore_test_success`, `feniks_restore_test_timestamp_seconds`; **niewystawiane:** `feniks_backup_duration_seconds`, `feniks_restore_test_duration_seconds` | pliki w wolumenie `backup-metrics` (textfile collector) | D1 |
| Magazyn S3 | **niewystawiane:** liczba żądań, błędy, odmowy dostępu, zajętość (port metryk SeaweedFS wyłączony) | — | — |
| AI | `feniks_failure_risk{site}`, `feniks_failure_risk_threshold{site}`, `feniks_predictor_last_run_timestamp_seconds`, `feniks_model_info{version}` | `ai-predictor` | AL-11, AL-16, D1 |
| Pomiary DR | `feniks_probe_up`, `feniks_probe_site{active}`, `feniks_probe_last_success_timestamp_seconds`, `feniks_probe_attempts_total{result}`; **niewystawiane:** `feniks_dr_last_rto_seconds`, `feniks_dr_last_rpo_seconds`, `feniks_heartbeat_acked_total` | `rpo-probe` | D1; RTO i RPO — w raportach testów DR |
| Potok alertów | `up`; Watchdog — niezrealizowany (US-67) | Prometheus | AL-16 |

Nazwy metryk exporterów sprawdzono na działającym środowisku 11.12.2026. Metryki własne mają przedrostek `feniks_`.

**Sondy blackbox:** cel `gateway` odpytuje `/health/ready` przez bramę, więc sprawdza całą ścieżkę: brama → aplikacja → zapisywalna baza. Zapytania API nie wysyła, bo nie ma klucza tylko do odczytu, który mógłby trafić do konfiguracji Prometheusa. Cele `edge`, `dr-live` i `dr-ready` sprawdzają `/health/ready` i `/health/live` bezpośrednio w ośrodkach (`edge` — przez `net-edge-dmz`, tą samą drogą co brama).

## 4. Logi

- Wszystkie usługi logują na stdout, w formacie JSON tam, gdzie to możliwe (aplikacje, skrypty).
- Logi zostają w Dockerze (`json-file`, 3 × 10 MB na usługę), a testy DR eksportują je do `evidence/`.
- Kluczowe zdarzenia: zmiany stanu serwerów w bramie, odmowy 401, błędy archiwizacji WAL, wyniki pgBackRest; kroki skryptów failover/restore/chaos (ślad audytu) — w plikach JSONL w `evidence/`.
- Szczegóły zakresu, retencji i ochrony logów: [dokument 05](05-bezpieczenstwo.md), rozdział 10.

## 5. SLI, SLO i definicja awarii

- **SLI dostępności:** odsetek udanych sond przez bramę (odpowiedź 200 w ≤ 3 s) w oknie 1 h.
- **SLO (laboratorium):** 99,5% w oknach testowych poza zaplanowanymi scenariuszami awarii.
- **Definicja awarii** (dla etykiet AI i pomiarów): co najmniej 3 kolejne nieudane sondy ośrodka Edge (sonda co 5 s, czyli ok. 15 s niedostępności). Początek awarii to pierwsza nieudana sonda w tej serii.

## 6. Dashboardy

Dashboardy są provisionowane jako kod (JSON w `monitoring/grafana/dashboards/`), więc każde uruchomienie środowiska ma ten sam widok.

| ID | Dashboard | Zawartość | Stan |
|---|---|---|---|
| D1 | **Ciągłość działania** (główny, do demonstracji) | aktywny ośrodek, stan Edge i DR, SLI, p95 czasu odpowiedzi, błędy 5xx, zapisy kontrolne, ryzyko AI, replikacja, miejsce na WAL i wiek archiwum WAL, wiek ostatniej kopii, wynik i wiek testu odtworzenia, alerty | działa |
| D2 | Edge — szczegóły | zasoby, połączenia, WAL, slot replikacji, archiwizacja | niezrealizowany |
| D3 | Cloud/DR — szczegóły | stan repliki, odtwarzanie WAL, gotowość `app-standby` | niezrealizowany |
| D4 | Kopie zapasowe | harmonogram, czasy i rozmiary kopii, `verify`, testy odtworzenia, żądania i odmowy w S3 | niezrealizowany |
| D5 | AI — ryzyko i jakość detekcji | ryzyko w czasie na tle zdarzeń awarii, metryki jakości z ewaluacji | poza zakresem (Won't, US-43) |

Dashboardy D2–D4 to Should (US-66). Adnotacji o awariach i przełączeniach na wykresach nie ma — miały pochodzić z Loki (US-65).

**Stan implementacji (27.12.2026).** D1 jest w [`monitoring/grafana/dashboards/d1-ciaglosc-dzialania.json`](../monitoring/grafana/dashboards/d1-ciaglosc-dzialania.json) (uid `feniks-d1`, folder FENIKS).

- Aktywny ośrodek wyznacza HAProxy (`haproxy_server_status` backendu `be_orders`). Kafelek „DR przyjmuje zapisy” przed przełączeniem pokazuje NIE — to stan prawidłowy, bo baza w DR jest wtedy repliką.
- Panele kopii i testu odtworzenia RB-05 dodano 27.12.2026 (usterka D-07).
- Część paneli ma dane tylko z dodatkowym profilem lub nakładką: zapisy kontrolne `rpo-probe` — profil `test`, ryzyko AI z progiem θ — profil `ai`, wolne miejsce na WAL — nakładka S1.
- RTO i RPO nie ma na D1 — wyniki: [dokument 09, rozdział 10](09-plan-testow.md#10-wyniki-końcowe).

## 7. Reguły alertów

| ID | Alert | Warunek (skrót) | Czas trwania | Waga | Reakcja | Stan i dowód |
|---|---|---|---|---|---|---|
| AL-01 | ServiceDownViaGateway | `probe_success{target="gateway"} == 0` albo brak wyniku sondy | 15 s | critical | sprawdzić aktywny ośrodek; RB-01 | działa: DR-01, M4, M3–M5 |
| AL-02 | EdgeSiteDown | `probe_success{target="edge"} == 0` albo brak wyniku sondy | 30 s | critical | RB-01 | działa: DR-01, M4, M3–M5 |
| AL-03 | DrSiteDown | `pg_up` w DR = 0 lub `probe_success{target="dr-live"} == 0` | 1 min | critical | utracona gotowość DR — naprawa repliki | niezrealizowany |
| AL-04 | ReplicationLagHigh | opóźnienie replikacji > 30 s lub zaległość slotu `dr_slot` > 16 MiB | 1 min | warning | RPO zagrożone; sprawdzić tunel | działa: M4, M3–M5 |
| AL-05 | ReplicaNotStreaming | brak aktywnego połączenia replikacji w Edge | 1 min | critical | sprawdzić replikę i tunel | niezrealizowany |
| AL-06 | WalArchiveFailing | `increase(pg_stat_archiver_failed_count[5m]) > 0` | natychmiast | warning | sprawdzić połączenie z S3 i klucze | niezrealizowany |
| AL-07 | WalArchiveStale | wiek ostatniego zarchiwizowanego WAL > 300 s i błędy archiwizacji w ostatnich 10 min | 2 min | critical | RPO odtworzenia zagrożone | działa: M4 |
| AL-08 | BackupTooOld | wiek ostatniej udanej kopii pełnej > 2 × interwał harmonogramu | 5 min | critical | uruchomić kopię, sprawdzić harmonogram | niezrealizowany |
| AL-09 | RestoreTestFailed | `feniks_restore_test_success == 0` | natychmiast | critical | RB-05, analiza kopii | niezrealizowany |
| AL-10 | VolumeWillFillSoon (metoda bazowa B1) | `predict_linear` wolnego miejsca na wolumenie WAL (okno 15 min, horyzont 30 min) < 0 | 2 min | warning | sprawdzić archiwizację i slot | poza zakresem (Won't) |
| AL-11 | PredictedFailureRisk (AI) | `feniks_failure_risk{site="edge"}` > θ z karty modelu | 1 min | warning (predykcyjny) | przygotować przełączenie (RB-01) | działa: M4, M3–M5 |
| AL-12 | HighLatency (metoda bazowa B0) | p95 czasu odpowiedzi Edge > 0,8 s | 2 min | warning | diagnoza obciążenia | działa: M4 |
| AL-13 | HighErrorRate (metoda bazowa B0) | odsetek odpowiedzi 5xx > 5% | 2 min | warning | diagnoza aplikacji | działa: M4 |
| AL-14 | CertificateExpiringSoon | do wygaśnięcia certyfikatu < 14 dni | 1 h | warning | odnowić certyfikat | niezrealizowany |
| AL-15 | Watchdog | zawsze aktywny (`vector(1)`) | — | none | brak powiadomień = awaria potoku alertów | niezrealizowany |
| AL-16 | PredictorDown | `up{job="ai-predictor"} == 0` lub ostatnia ocena starsza niż 60 s | 2 min | warning | restart predyktora; alerty reaktywne działają dalej | działa: DR-01 |

Niezrealizowane reguły to Should (US-67). Dowód to plik, w którym alert ma stan `firing`: DR-01 — `alerts.json` w trzech przebiegach z 12.12.2026 ([`evidence/DR-01/`](../evidence/DR-01/)), M4 — [`alerty-firing.json`](../evidence/M4/2026-12-11-proba-demo-S1/alerty-firing.json), M3–M5 — [`alerts.json`](../evidence/M3-M4-M5/2026-12-12T13-25-28Z/alerts.json).

Reguły AL-12 i AL-13 (progi) są jednocześnie częścią **metody bazowej B0**, z którą porównujemy model AI ([dokument 08](08-ai-ml.md)).

**Stan implementacji (27.12.2026).** Osiem reguł jest w [`monitoring/prometheus/rules/`](../monitoring/prometheus/rules/), a testy jednostkowe promtool wszystkich ośmiu — w [`rules_test.yml`](../monitoring/prometheus/tests/rules_test.yml) (`tests/monitoring/check-monitoring.sh`). Alerty widać w tabeli na D1 (obok wykresu ryzyka AI) i w Prometheusie. Uwagi do reguł:

- **AL-04** sprawdza także zaległość slotu. Podczas przerwy łącza (S1) `pg_replication_lag_seconds` w DR wynosi 0 — replika nie dostaje WAL, więc nie ma czego odtwarzać i nie widzi opóźnienia. Rośnie dopiero zaległość slotu w Edge.
- **AL-07** wymaga jednocześnie wieku archiwum i błędów `archive_command`. Przy małym ruchu WAL bywa archiwizowany rzadziej niż co 5 min, a sam wiek dawałby fałszywe alarmy.
- **AL-11** porównuje ryzyko z metryką `feniks_failure_risk_threshold`, którą predyktor wystawia z karty modelu. Próg nie jest wpisany w regułę, więc ponowny trening nie wymaga jej zmiany (zgodność θ modelu i karty sprawdza `ai/tests/test_model_card.py`). Treść alertu wskazuje panele D1, a nie cechy, które podniosły ryzyko.
- **AL-16** jest stale aktywny, gdy profil `ai` nie działa (domyślne `make up`).

## 8. Routing powiadomień

**Projekt docelowy — niezrealizowany (Should, US-67).** Bez Alertmanagera nie ma powiadomień ani wyciszania zależnego.

| Waga | Odbiornik | Grupowanie | Powtórzenie |
|---|---|---|---|
| critical | e-mail do Mailpit + webhook zapisujący zdarzenie w logu | `alertname`, `site`; oczekiwanie 10 s | co 15 min |
| warning | e-mail do Mailpit | `alertname`, `site`; oczekiwanie 30 s | co 1 h |
| Watchdog | osobna skrzynka w Mailpit | — | co 5 min |

**Wyciszanie zależne (inhibition):** aktywny AL-02 EdgeSiteDown miałby wyciszać alerty zależne (AL-04, AL-05, AL-06, AL-11, AL-12, AL-13) — w czasie awarii liczy się jeden jasny komunikat, a predykcja traci sens.

## 9. Parametry konfiguracji

| Parametr | Wartość (laboratorium) | Uzasadnienie |
|---|---|---|
| Interwał zbierania: sondy i metryki dostępności | 5 s | rozdzielczość pomiaru RTO i danych dla AI |
| Interwał zbierania: pozostałe metryki | 15 s | mniejsze obciążenie |
| Interwał ewaluacji reguł | 5 s | szybkie wykrycie awarii |
| Retencja Prometheusa | 15 dni | wystarcza na kampanię testów i eksport danych dla AI |
| Odbiór remote-write | włączony w Prometheusie | agent Alloy wysyła dane na zewnątrz |

## 10. Ograniczenia

- Jedna instancja Prometheusa — w produkcji para HA lub usługa zarządzana.
- Awarii samego potoku alertów nic nie zgłosi — Watchdog i test MON-02 są niezrealizowane (US-67). W produkcji Watchdog powinien trafiać do zewnętrznej usługi „dead man's switch”.
- Na Docker Desktop node_exporter widzi system plików maszyny wirtualnej Dockera — wolne miejsce na WAL mierzymy tylko z nakładką S1, w której wolumen WAL ma twardy limit rozmiaru.
- Krótki interwał zbierania (5 s) zwiększa zużycie zasobów — akceptowalne w skali laboratorium.
