#!/usr/bin/env bash
# Inicjalizacja bazy głównej PoC-1 (uruchamiana raz, przy pustym katalogu danych).
# Role według dokumentu 05 (rozdział 4); hasła z plików sekretów, nie z argumentów.
set -euo pipefail

psql -v ON_ERROR_STOP=1 -X --username postgres --dbname orders <<'SQL'
\set replicator_password `cat /run/feniks/replicator_password`
\set dr_operator_password `cat /run/feniks/dr_operator_password`
\set app_rw_password `cat /run/feniks/app_rw_password`

CREATE ROLE replicator LOGIN REPLICATION PASSWORD :'replicator_password';
CREATE ROLE dr_operator LOGIN PASSWORD :'dr_operator_password';
CREATE ROLE app_rw LOGIN PASSWORD :'app_rw_password';

-- Tabela sondy RPO: numer zapisu po stronie klienta + czas zatwierdzenia po stronie serwera
CREATE TABLE rpo_probe (
    seq        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_seq bigint      NOT NULL,
    written_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
REVOKE ALL ON rpo_probe FROM PUBLIC;
GRANT SELECT, INSERT ON rpo_probe TO app_rw;          -- bez UPDATE, DELETE, TRUNCATE

-- Fizyczny slot: WAL nie zniknie, zanim odbierze go replika (limit: max_slot_wal_keep_size)
SELECT pg_create_physical_replication_slot('dr_slot');

-- pg_promote() jest obiektem bazy, więc uprawnienie nadajemy w bazie postgres,
-- z którą łączy się dr_operator. Replikacja przenosi je na replikę przed awarią.
\connect postgres
GRANT EXECUTE ON FUNCTION pg_promote(boolean, integer) TO dr_operator;
SQL
