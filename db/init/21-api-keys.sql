-- Klucze API klientów usługi zamówień (US-12; dokument 05, rozdział 3; SR-02, zagrożenie T-01).
-- W bazie jest tylko skrót SHA-256 klucza (64 małe znaki szesnastkowe) — samego klucza nie zna
-- ani baza, ani jej kopie. Wiersze wstawia 22-api-keys.sh z sekretu api_key_hashes.
-- Aplikacja (app_rw) tylko czyta tabelę: klucze dodaje i unieważnia administrator jako postgres,
-- np. UPDATE api_keys SET revoked_at = now() WHERE client = 'loadgen'.
-- Zakresy (scopes) są zapisane, ale ich wymuszanie (403) to Should — US-60 (ADR-012).
-- Uruchamiany po rolach (10-roles.*) i schemacie (20-schema.sql) jako superużytkownik na bazie `orders`.

CREATE TABLE api_keys (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client     text        NOT NULL UNIQUE,
    key_sha256 char(64)    NOT NULL UNIQUE CHECK (key_sha256 ~ '^[0-9a-f]{64}$'),
    scopes     text[]      NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now(),
    revoked_at timestamptz
);

-- Domyślne uprawnienia schematu (ALTER DEFAULT PRIVILEGES z 10-roles.*) dałyby app_rw także
-- INSERT i UPDATE — tu zostaje wyłącznie odczyt (dokument 05, rozdział 4).
REVOKE ALL ON api_keys FROM app_rw;
REVOKE ALL ON SEQUENCE api_keys_id_seq FROM app_rw;
GRANT SELECT ON api_keys TO app_rw;
