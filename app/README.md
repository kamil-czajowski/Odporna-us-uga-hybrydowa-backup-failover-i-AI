# Usługa zamówień FENIKS (US-10, US-11)

FastAPI + PostgreSQL. Schemat bazy: [`../db/init/20-schema.sql`](../db/init/20-schema.sql).

## Endpointy

| Metoda i ścieżka | Zakres (US-12) | Opis |
|---|---|---|
| `POST /api/v1/orders` | `orders:write` | tworzy zamówienie (cena z cennika w chwili zamówienia); 201 + `Location`, 422 dla błędnych danych lub nieznanego klienta/produktu |
| `GET /api/v1/orders` | `orders:read` | lista od najnowszych; filtry `status`, `customer_id`; stronicowanie kursorem `before_id` (`limit` 1–200) |
| `GET /api/v1/orders/{id}` | `orders:read` | zamówienie z pozycjami; 404, gdy brak |
| `PATCH /api/v1/orders/{id}/status` | `orders:write` | zmiana statusu; 409 dla niedozwolonego przejścia |
| `GET /health/live` | — | proces żyje (nie dotyka bazy) |
| `GET /health/ready` | — | 200 tylko gdy baza przyjmuje zapisy; 503 dla repliki w trybie odtwarzania, bazy tylko do odczytu lub niedostępnej |
| `GET /metrics` | — | Prometheus: `http_requests_total`, `http_request_duration_seconds`, `feniks_orders_created_total`, metryki procesu |
| `GET /openapi.json`, `/docs` | — | specyfikacja generowana automatycznie |

Brak `DELETE` (405) — anulowanie to zmiana statusu. Statusy: `new → confirmed → shipped`, `new/confirmed → cancelled`; `shipped` i `cancelled` są końcowe.
Kwoty w JSON są łańcuchami znaków (`"149.80"`) — bez błędów zaokrągleń.
Zapis (`POST`, `PATCH`) na bazie tylko do odczytu — np. bezpośrednio do `app-standby` przed promocją repliki — kończy się 503 z tą samą treścią co `/health/ready` (`{"status": "not_ready", "reason": "baza w trybie odtwarzania (replika)"}`), a nie błędem 500. Odczyty na replice działają.

**Bezpieczeństwo:** do czasu US-12 endpointy nie wymagają klucza API (`feniks_app/security.py` to punkt zaczepienia). Nie wystawiać poza sieć laboratoryjną.

## Konfiguracja (zmienne środowiskowe)

`FENIKS_DB_HOST`, `FENIKS_DB_PORT`, `FENIKS_DB_NAME` (`orders`), `FENIKS_DB_USER` (`app_rw`), `FENIKS_DB_PASSWORD_FILE` (Docker secret) lub `FENIKS_DB_PASSWORD`, `FENIKS_DB_SSLMODE` (domyślnie `verify-full`), `FENIKS_DB_SSLROOTCERT`, `FENIKS_SITE` (`edge`/`dr`), `FENIKS_READY_TIMEOUT` (s).

## Uruchomienie i testy

```bash
pip install -r requirements-dev.txt
uvicorn --factory feniks_app.main:app_factory      # wymaga bazy ze schematem
python -m pytest                                   # ~3 s
```

Testy (FUN-01…FUN-04) startują tymczasowy klaster PostgreSQL i jego replikę (hot standby) z binariów systemowych (`FENIKS_TEST_PG_BIN`, domyślnie `/usr/lib/postgresql/*/bin`); bez nich są pomijane. Test uprawnień (FUN-03, część SQL) używa roli `app_rw` z grantami z dokumentu 05.
