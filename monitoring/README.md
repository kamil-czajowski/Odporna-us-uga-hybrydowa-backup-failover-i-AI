# Monitoring (US-34 – US-37)

Projekt: [dokument 07](../docs/07-monitoring.md). Profil Compose `monitoring`.

| Ścieżka | Usługa | Co robi |
|---|---|---|
| `prometheus/prometheus.yml` | Prometheus | sondy blackbox co 5 s, HAProxy, Alloy, ai-predictor, rpo-probe; odbiór remote-write; reguły co 5 s |
| `prometheus/rules/feniks-reaktywne.yml` | Prometheus | AL-01, 02, 04, 07, 12, 13 (US-37) |
| `prometheus/rules/feniks-ai.yml` | Prometheus | AL-11 (ryzyko AI > θ z karty modelu), AL-16 (predyktor nie działa) |
| `prometheus/tests/rules_test.yml` | promtool | testy jednostkowe reguł |
| `alloy/config.alloy` | Alloy (jeden agent, US-35) | metryki aplikacji, postgres_exporter i node_exporter obu ośrodków → remote-write |
| `blackbox/blackbox.yml` | blackbox_exporter | moduł `https_2xx` z lokalnym CA |
| `grafana/provisioning/` | Grafana | źródło danych `prometheus` i folder FENIKS |
| `grafana/dashboards/d1-ciaglosc-dzialania.json` | Grafana | dashboard D1 (US-36) |

## Uruchomienie i sprawdzenie

```bash
make up                                     # COMPOSE_PROFILES=core,monitoring (domyślnie)
tests/monitoring/check-monitoring.sh        # promtool: konfiguracja, reguły, testy reguł; JSON dashboardów
```

Grafana: <http://127.0.0.1:3000> (użytkownik `admin`, hasło w `$FENIKS_SECRETS_DIR/grafana_admin_password`),
dashboard **FENIKS → D1 — Ciągłość działania**. Prometheus nie ma portu na hoście:
`docker compose exec prometheus wget -qO- 'http://localhost:9090/api/v1/alerts'`.

Zmiana reguł na działającym stosie: `docker compose kill -s HUP prometheus` (ponowne wczytanie konfiguracji).
