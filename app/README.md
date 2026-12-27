# Usługa zamówień FENIKS (US-10, US-11, US-12)

FastAPI + PostgreSQL. Schemat bazy: [`../db/init/20-schema.sql`](../db/init/20-schema.sql).

## Endpointy

| Metoda i ścieżka | Klucz API (zakres) | Opis |
|---|---|---|
| `POST /api/v1/orders` | tak (`orders:write`) | tworzy zamówienie (cena z cennika w chwili zamówienia); 201 + `Location`, 422 dla błędnych danych lub nieznanego klienta/produktu |
| `GET /api/v1/orders` | tak (`orders:read`) | lista od najnowszych; filtry `status`, `customer_id`; stronicowanie kursorem `before_id` (`limit` 1–200) |
| `GET /api/v1/orders/{id}` | tak (`orders:read`) | zamówienie z pozycjami; 404, gdy brak |
| `PATCH /api/v1/orders/{id}/status` | tak (`orders:write`) | zmiana statusu; 409 dla niedozwolonego przejścia |
| `GET /health/live` | nie | proces żyje (nie dotyka bazy) |
| `GET /health/ready` | nie | 200 tylko gdy baza przyjmuje zapisy; 503 dla repliki w trybie odtwarzania, bazy tylko do odczytu lub niedostępnej |
| `GET /metrics` | nie | Prometheus: `http_requests_total`, `http_request_duration_seconds`, `feniks_orders_created_total`, metryki procesu |
| `GET /openapi.json`, `/docs` | nie | specyfikacja generowana automatycznie |

Brak `DELETE` (405) — anulowanie to zmiana statusu. Statusy: `new → confirmed → shipped`, `new/confirmed → cancelled`; `shipped` i `cancelled` są końcowe.
Kwoty w JSON są łańcuchami znaków (`"149.80"`) — bez błędów zaokrągleń.
Zapis (`POST`, `PATCH`) na bazie tylko do odczytu — np. bezpośrednio do `app-standby` przed promocją repliki — kończy się 503 z tą samą treścią co `/health/ready` (`{"status": "not_ready", "reason": "baza w trybie odtwarzania (replika)"}`), a nie błędem 500. Odczyty na replice działają.

## Klucze API (US-12)

Każde żądanie do `/api/v1/*` musi mieć nagłówek `X-API-Key` z kluczem klienta (dokument 05, rozdział 3). `/health/*`, `/metrics` i `/openapi.json` działają bez klucza; `/metrics` i `/docs` blokuje z zewnątrz brama (404) (dokument 05, rozdział 3).

- **Klucze** to 32 losowe bajty zapisane jako 64 małe znaki szesnastkowe, w plikach katalogu sekretów `api_key_loadgen` i `api_key_rpo_probe` (bez znaku nowej linii na końcu). Dostają je tylko klienci.
- **Baza zna wyłącznie skróty.** Plik sekretu `api_key_hashes` — linie `<klient> <sha256 klucza> <zakresy>`, np. `loadgen <skrót> orders:read,orders:write`, `#` to komentarz — wczytuje do tabeli `api_keys` ([`21-api-keys.sql`](../db/init/21-api-keys.sql)) skrypt [`22-api-keys.sh`](../db/init/22-api-keys.sh), jeden raz, przy inicjalizacji pustego wolumenu `db-primary`. Skrót liczony jest z tekstu klucza, np. `printf '%s' "$(cat secrets/api_key_loadgen)" | sha256sum`.
- **Sprawdzenie:** aplikacja liczy SHA-256 z nagłówka i szuka go wśród kluczy nieunieważnionych. Brak klucza, klucz nieznany albo unieważniony → `401` z nagłówkiem `WWW-Authenticate: ApiKey` i JSON `{"detail": "…"}`. Klucz nie trafia do logów; log dostępu zawiera nazwę klienta (`"client": "loadgen"`).
- **Zmiany kluczy po inicjalizacji** robi administrator SQL-em jako `postgres` na `db-primary`, np. unieważnienie: `UPDATE api_keys SET revoked_at = now() WHERE client = 'loadgen';` — działa od następnego żądania. Rola `app_rw` ma do `api_keys` tylko `SELECT`.
- **Zakresy** (kolumna w tabeli wyżej i `api_keys.scopes`) są zapisane, ale niewymuszane: 403 dla klucza bez zakresu i logowanie odmów to Should, niezrobione (US-60, ADR-012).

Przykład przez bramę (US-17; port 8443 hosta, certyfikat lokalnego CA):

```bash
curl --cacert secrets/pki/ca.crt -H "X-API-Key: $(cat secrets/api_key_loadgen)" \
     "https://localhost:8443/api/v1/orders?limit=5"
```

## Konfiguracja (zmienne środowiskowe)

`FENIKS_DB_HOST`, `FENIKS_DB_PORT`, `FENIKS_DB_NAME` (`orders`), `FENIKS_DB_USER` (`app_rw`), `FENIKS_DB_PASSWORD_FILE` (Docker secret) lub `FENIKS_DB_PASSWORD`, `FENIKS_DB_SSLMODE` (domyślnie `verify-full`), `FENIKS_DB_SSLROOTCERT`, `FENIKS_SITE` (`edge`/`dr`), `FENIKS_READY_TIMEOUT` (s).

## Uruchomienie i testy

```bash
pip install -r requirements-dev.txt
uvicorn --factory feniks_app.main:app_factory      # wymaga bazy ze schematem
python -m pytest                                   # ~3 s
```

Testy (FUN-01…FUN-04 oraz SEC-01 bez zakresów — `tests/test_api_keys.py`) startują tymczasowy klaster PostgreSQL i jego replikę (hot standby) z binariów systemowych (`FENIKS_TEST_PG_BIN`, domyślnie `/usr/lib/postgresql/*/bin`); bez nich są pomijane. Test uprawnień (FUN-03, część SQL) używa roli `app_rw` z grantami z dokumentu 05. Klucz API do testów jest losowany przy każdym przebiegu, a baza dostaje tylko jego skrót.
