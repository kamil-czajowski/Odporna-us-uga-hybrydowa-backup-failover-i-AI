# 07. Monitoring i alerty

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.1 · **Data:** 23.11.2026 · **Właściciel:** AI/Monitoring (reguły alertów: Security) · **Status:** do przeglądu M2

> **Zakres po M2:** priorytety elementów opisanych w tym dokumencie określa [ADR-012](11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2) (zaakceptowana przez zespół 07.12.2026). Elementy Won't nie będą realizowane — tutaj: reguła AL-10 (metoda B1), drugi agent Alloy, TLS dla telemetrii. Elementy Should powstaną dopiero po Must — tutaj: Loki, Alertmanager, Mailpit, Watchdog, dashboardy D2–D4 i reguły spoza zakresu Must (Must: AL-01, AL-02, AL-04, AL-07, AL-11…AL-13). Opis zaktualizujemy razem z implementacją obszaru, najpóźniej przed M5.

## 1. Cele

1. Centralnie zbierać metryki i logi z więcej niż jednego źródła: obu ośrodków, bramy, magazynu kopii, sond i modułu AI.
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
        NE["node-exporter-edge<br/>+ metryki kopii"]
        AE["alloy-edge"]
    end
    subgraph DR["Ośrodek Cloud/DR"]
        A2["app-standby /metrics"]
        PD["pg-exporter-dr"]
        ND["node-exporter-dr<br/>+ wyniki testów odtworzenia"]
        S3M["object-storage /metrics"]
        AD["alloy-dr"]
    end
    SP["socket-proxy<br/>logi kontenerów, tylko odczyt"]
    GW["gateway /metrics"]
    subgraph MON["Monitoring (chmura)"]
        PROM["Prometheus"]
        LOKI["Loki"]
        BB["blackbox"]
        RP["rpo-probe /metrics"]
        AIP["ai-predictor"]
        AM["Alertmanager"]
        GRAF["Grafana"]
        MAIL["Mailpit"]
    end
    A1 & PE & NE --> AE
    A2 & PD & ND & S3M --> AD
    SP --> AE & AD
    AE -->|remote-write| PROM
    AD -->|remote-write| PROM
    AE -->|logi| LOKI
    AD -->|logi| LOKI
    BB & GW & RP --> PROM
    PROM -->|PromQL| AIP
    AIP -->|feniks_failure_risk| PROM
    PROM --> AM --> MAIL
    PROM & LOKI --> GRAF
```

- **Agenty w ośrodkach** (Grafana Alloy) zbierają metryki i logi lokalnie i **wysyłają je na zewnątrz** do strefy monitoringu (remote-write do Prometheusa, push do Loki). Do ośrodków nie prowadzą żadne połączenia przychodzące z monitoringu — tak jak w typowym biurze za NAT-em.
- **Sondy blackbox** sprawdzają usługę z perspektywy klienta: przez bramę oraz bezpośrednio do każdego ośrodka.
- **Logi kontenerów** agenty czytają przez `socket-proxy` (tylko odczyt) — żaden kontener nie dostaje `docker.sock` (ADR-007). Promtail nie jest już wspierany (koniec wsparcia 02.03.2026), dlatego używamy Alloy.

## 3. Katalog metryk

| Obszar | Metryki | Źródło | Zastosowanie |
|---|---|---|---|
| Dostępność | `probe_success`, `probe_duration_seconds`, `probe_ssl_earliest_cert_expiry` dla celów `gateway`, `edge`, `dr-live`, `dr-ready` | blackbox | SLI, AL-01…AL-03, AL-14, etykiety awarii dla AI |
| Brama | `haproxy_server_status`, `haproxy_backend_active_servers`, `haproxy_backend_http_responses_total` | `gateway` | aktywny ośrodek, błędy 5xx |
| Aplikacja | `http_requests_total`, `http_request_duration_seconds` (histogram), `process_resident_memory_bytes`, `process_cpu_seconds_total`, `feniks_orders_created_total` | `app-primary`, `app-standby` | AL-12, AL-13, cechy AI |
| Baza | `pg_up`, liczba połączeń, opóźnienie replikacji (sekundy i bajty), błędy i wiek archiwizacji WAL, rozmiar WAL, WAL zatrzymany przez slot | postgres_exporter | AL-03…AL-07, cechy AI |
| Wolumeny | `node_filesystem_avail_bytes`, `node_filesystem_size_bytes` dla wolumenów danych i WAL | node_exporter | AL-10, cechy AI |
| Kopie | `feniks_backup_last_success_timestamp_seconds{type}`, `feniks_backup_duration_seconds`, `feniks_restore_test_success`, `feniks_restore_test_duration_seconds` | pliki metryk (textfile collector) | AL-08, AL-09 |
| Magazyn S3 | liczba żądań, błędy, odmowy dostępu, zajętość | `object-storage` | dashboard kopii, audyt |
| AI | `feniks_failure_risk{site}`, `feniks_predictor_last_run_timestamp_seconds`, `feniks_model_info{version}` | `ai-predictor` | AL-11, AL-16 |
| Pomiary DR | `feniks_dr_last_rto_seconds{test}`, `feniks_dr_last_rpo_seconds{test}`, `feniks_heartbeat_acked_total` | `rpo-probe` | dashboard RTO/RPO |
| Potok alertów | `up`, Watchdog | Prometheus | AL-15, AL-16 |

Nazwy metryk exporterów potwierdzamy przy przypinaniu ich wersji (M4). Metryki własne mają przedrostek `feniks_`.

**Sondy blackbox:** cel `gateway` wykonuje rzeczywiste zapytanie odczytu API przez bramę (klucz z zakresem `orders:read`), więc sprawdza całą ścieżkę: brama → aplikacja → baza. Cele `edge`, `dr-live` i `dr-ready` sprawdzają `/health/ready` i `/health/live` bezpośrednio w ośrodkach (`edge` — przez `net-edge-dmz`, tą samą drogą co brama).

## 4. Logi

- Wszystkie usługi logują na stdout, w formacie JSON tam, gdzie to możliwe (aplikacje, skrypty).
- Etykiety w Loki: `site` (`edge`, `dr`, `global`, `mgmt`, `client`), `service`, `level`.
- Kluczowe strumienie: zmiany stanu serwerów w bramie, odmowy 401/403, błędy archiwizacji WAL, wyniki pgBackRest, odmowy w S3, kroki skryptów failover/restore/chaos (ślad audytu).
- Szczegóły zakresu, retencji i ochrony logów: [dokument 05](05-bezpieczenstwo.md), rozdział 10.

## 5. SLI, SLO i definicja awarii

- **SLI dostępności:** odsetek udanych sond przez bramę (odpowiedź poprawna w ≤ 1 s) w oknie 5 min.
- **SLO (laboratorium):** 99,5% w oknach testowych poza zaplanowanymi scenariuszami awarii.
- **Definicja awarii** (dla etykiet AI i pomiarów): co najmniej 3 kolejne nieudane sondy ośrodka Edge (sonda co 5 s, czyli ok. 15 s niedostępności). Początek awarii to pierwsza nieudana sonda w tej serii.

## 6. Dashboardy

Dashboardy są provisionowane jako kod (JSON w `monitoring/grafana/dashboards/`), więc każde uruchomienie środowiska ma ten sam widok.

| ID | Dashboard | Zawartość |
|---|---|---|
| D1 | **Ciągłość działania** (główny, do demonstracji) | aktywny ośrodek, stan Edge i DR, SLI, p95 czasu odpowiedzi, błędy 5xx, opóźnienie replikacji, wiek ostatniego WAL w archiwum, wiek kopii pełnej i różnicowej, wynik i czas ostatniego testu odtworzenia, ostatnie zmierzone RTO/RPO, ryzyko AI |
| D2 | Edge — szczegóły | zasoby, połączenia, WAL, slot replikacji, archiwizacja |
| D3 | Cloud/DR — szczegóły | stan repliki, odtwarzanie WAL, gotowość `app-standby` |
| D4 | Kopie zapasowe | harmonogram, czasy i rozmiary kopii, `verify`, testy odtworzenia, żądania i odmowy w S3 |
| D5 | AI — ryzyko i jakość detekcji | ryzyko w czasie na tle zdarzeń awarii; w rozszerzeniu US-43 metryki jakości z ewaluacji |

Na wykresach pojawiają się adnotacje pobierane z Loki: wstrzyknięcia awarii (skrypty chaos), przełączenia i odtworzenia (skrypty procedur), alerty. Dzięki temu na jednym wykresie widać przyczynę, alert i reakcję.

**Stan implementacji (11.12.2026, US-36, zakres Must z ADR-012 — tylko D1).** D1 jest w [`monitoring/grafana/dashboards/d1-ciaglosc-dzialania.json`](../monitoring/grafana/dashboards/d1-ciaglosc-dzialania.json) (uid `feniks-d1`, folder FENIKS) i pokazuje: aktywny ośrodek wg HAProxy (`haproxy_server_status` backendu `be_orders`), sondy bramy, Edge i DR, SLI z 1 h, p95, ruch i 5xx, ryzyko AI z linią progu θ, świeżość predyktora, zaległość slotu `dr_slot`, opóźnienie repliki, wolne miejsce na wolumenie WAL, wiek archiwum WAL, błędy `archive_command` i tabelę aktywnych alertów. Panele kopii pełnej i różnicowej, testu odtworzenia oraz RTO/RPO dojdą razem z metrykami z US-22/US-23/US-26 (M5). Adnotacje z Loki to Should (US-65).

## 7. Reguły alertów

| ID | Alert | Warunek (skrót) | Czas trwania | Waga | Reakcja |
|---|---|---|---|---|---|
| AL-01 | ServiceDownViaGateway | `probe_success{target="gateway"} == 0` | 15 s | critical | sprawdzić aktywny ośrodek; RB-01 |
| AL-02 | EdgeSiteDown | `probe_success{target="edge"} == 0` | 30 s | critical | RB-01 |
| AL-03 | DrSiteDown | `pg_up` w DR = 0 lub `probe_success{target="dr-live"} == 0` | 1 min | critical | utracona gotowość DR — naprawa repliki |
| AL-04 | ReplicationLagHigh | opóźnienie replikacji > 30 s | 1 min | warning | RPO zagrożone; sprawdzić tunel |
| AL-05 | ReplicaNotStreaming | brak aktywnego połączenia replikacji w Edge | 1 min | critical | sprawdzić replikę i tunel |
| AL-06 | WalArchiveFailing | `increase(pg_stat_archiver_failed_count[5m]) > 0` | natychmiast | warning | sprawdzić połączenie z S3 i klucze |
| AL-07 | WalArchiveStale | wiek ostatniego zarchiwizowanego WAL > 300 s | 2 min | critical | RPO odtworzenia zagrożone |
| AL-08 | BackupTooOld | wiek ostatniej udanej kopii pełnej > 2 × interwał harmonogramu | 5 min | critical | uruchomić kopię, sprawdzić harmonogram |
| AL-09 | RestoreTestFailed | `feniks_restore_test_success == 0` | natychmiast | critical | RB-05, analiza kopii |
| AL-10 | VolumeWillFillSoon (metoda bazowa B1) | `predict_linear` wolnego miejsca na wolumenie WAL (okno 15 min, horyzont 30 min) < 0 | 2 min | warning | sprawdzić archiwizację i slot |
| AL-11 | PredictedFailureRisk (AI) | `feniks_failure_risk{site="edge"}` > θ (próg z walidacji, wstępnie 0,8) | 1 min | warning (predykcyjny) | rozważyć RB-01P |
| AL-12 | HighLatency (metoda bazowa B0) | p95 czasu odpowiedzi Edge > 0,8 s | 2 min | warning | diagnoza obciążenia |
| AL-13 | HighErrorRate (metoda bazowa B0) | odsetek odpowiedzi 5xx > 5% | 2 min | warning | diagnoza aplikacji |
| AL-14 | CertificateExpiringSoon | do wygaśnięcia certyfikatu < 14 dni | 1 h | warning | odnowić certyfikat |
| AL-15 | Watchdog | zawsze aktywny (`vector(1)`) | — | none | brak powiadomień = awaria potoku alertów |
| AL-16 | PredictorDown | `up{job="ai-predictor"} == 0` lub ostatnia ocena starsza niż 60 s | 2 min | warning | restart predyktora; alerty reaktywne działają dalej |

Przykład reguły w formacie Prometheusa:

```yaml
groups:
  - name: feniks-predictive
    rules:
      - alert: PredictedFailureRisk
        expr: feniks_failure_risk{site="edge"} > 0.8   # próg θ ustalony na zbiorze walidacyjnym
        for: 1m
        labels:
          severity: warning
          kind: predictive
        annotations:
          summary: "Wysokie ryzyko awarii ośrodka Edge w ciągu 10 minut"
          runbook: "docs/06-backup-i-dr.md, RB-01P (przełączenie planowe)"
```

Reguły AL-12 i AL-13 (progi) oraz AL-10 (ekstrapolacja trendu) są jednocześnie **metodami bazowymi B0 i B1**, z którymi porównujemy model AI ([dokument 08](08-ai-ml.md)).

**Stan implementacji (11.12.2026, US-37 — szkic do przeglądu przez właściciela US-37).** Reguły Must z ADR-012 (AL-01, 02, 04, 07, 11, 12, 13) oraz AL-16 są w [`monitoring/prometheus/rules/`](../monitoring/prometheus/rules/), a ich testy jednostkowe promtool w [`monitoring/prometheus/tests/rules_test.yml`](../monitoring/prometheus/tests/rules_test.yml) (`tests/monitoring/check-monitoring.sh`). Alerty widać w Grafanie (tabela na D1) i w Prometheusie; routing do Mailpit to Should (US-67). Odstępstwa od tabeli powyżej, wynikające z pomiarów na żywym stosie:

- **AL-04** odpala także, gdy zaległość slotu `dr_slot` przekracza 16 MiB. Podczas przerwy łącza (S1) `pg_replication_lag_seconds` w DR wynosi 0 — replika nie dostaje WAL, więc nie ma czego odtwarzać i nie widzi opóźnienia. Rośnie dopiero zaległość slotu w Edge.
- **AL-07** wymaga jednocześnie wieku archiwum > 300 s i błędów `archive_command` w ostatnich 10 min. Przy małym ruchu WAL bywa archiwizowany rzadziej niż co 5 min, a sam wiek dawałby fałszywe alarmy.
- **AL-11** porównuje ryzyko z metryką `feniks_failure_risk_threshold`, którą predyktor wystawia z karty modelu. Próg nie jest wpisany w regułę, więc ponowny trening nie wymaga jej zmiany (zgodność θ modelu i karty sprawdza `ai/tests/test_model_card.py`). Treść alertu wskazuje panele D1 zamiast „trzech najbardziej odbiegających cech” — to wyjaśnianie przesunęliśmy do M5.
- **AL-01** sonduje bramę na `/health/ready`, a nie przez API zamówień z kluczem, bo nie ma klucza tylko do odczytu, który mógłby trafić do konfiguracji Prometheusa.

## 8. Routing powiadomień

| Waga | Odbiornik | Grupowanie | Powtórzenie |
|---|---|---|---|
| critical | e-mail do Mailpit + webhook zapisujący zdarzenie w logu | `alertname`, `site`; oczekiwanie 10 s | co 15 min |
| warning | e-mail do Mailpit | `alertname`, `site`; oczekiwanie 30 s | co 1 h |
| Watchdog | osobna skrzynka w Mailpit | — | co 5 min |

**Wyciszanie zależne (inhibition):** gdy aktywny jest AL-02 EdgeSiteDown, wyciszamy ostrzeżenia z `site="edge"` (AL-04, AL-05, AL-06, AL-10, AL-11, AL-12, AL-13) — w czasie awarii liczy się jeden jasny komunikat, a predykcja traci sens.

## 9. Parametry konfiguracji

| Parametr | Wartość (laboratorium) | Uzasadnienie |
|---|---|---|
| Interwał zbierania: sondy i metryki dostępności | 5 s | rozdzielczość pomiaru RTO i danych dla AI |
| Interwał zbierania: pozostałe metryki | 15 s | mniejsze obciążenie |
| Interwał ewaluacji reguł | 5 s | szybkie wykrycie awarii |
| Retencja Prometheusa | 15 dni | wystarcza na kampanię testów i eksport danych dla AI |
| Retencja Loki | 7 dni | dowody eksportujemy do `evidence/` |
| Odbiór remote-write | włączony w Prometheusie | agenty wysyłają dane na zewnątrz |

## 10. Ograniczenia

- Jedna instancja Prometheusa i Loki — w produkcji para HA lub usługa zarządzana.
- Watchdog powinien w produkcji trafiać do zewnętrznej usługi „dead man's switch”; w laboratorium sprawdzamy go testem MON-02.
- Na Docker Desktop node_exporter widzi system plików maszyny wirtualnej Dockera — dla scenariusza S1 wolumen WAL ma twardy limit rozmiaru w przebiegach laboratoryjnych.
- Krótki interwał zbierania (5 s) zwiększa zużycie zasobów — akceptowalne w skali laboratorium.
