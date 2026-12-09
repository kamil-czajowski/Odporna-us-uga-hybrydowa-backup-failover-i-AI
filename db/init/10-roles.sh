#!/usr/bin/env bash
# Role bazy głównej (US-29, Security) — dokument 05, rozdziały 2 i 4.
#
# Obraz postgres uruchamia ten skrypt raz, przy pustym wolumenie danych, przed 20-schema.sql (kolejność
# nazw — db/init/README.md): jako użytkownik postgres, z serwerem tymczasowym dostępnym tylko przez
# gniazdo uniksowe. Replika dostaje role razem z klonem bazy głównej.
#
#   app_rw      — usługa zamówień: SELECT, INSERT, UPDATE na tabelach i USAGE na sekwencjach schematu
#                 public bazy orders; tabelom z 20-schema.sql (tworzy je później ta sama rola co
#                 ten skrypt) prawa nadaje ALTER DEFAULT PRIVILEGES; bez DELETE, TRUNCATE i DDL;
#   replicator  — wyłącznie replikacja (atrybut REPLICATION, bez praw do danych);
#   monitoring  — rola pg_monitor (statystyki), bez odczytu danych biznesowych;
#   dr_operator — wyłącznie pg_promote() w bazie postgres (skrypt failover na replice).
# Skąd i do której bazy rola może się połączyć, określa pg_hba (db/config/pg_hba-*.conf).
#
# Hasła czyta psql z plików /run/feniks/<rola>_password (kopie sekretów Compose robi
# db/image/feniks-entrypoint.sh) — nie trafiają do argumentów procesów, zmiennych środowiskowych ani
# logu serwera: sesja wyłącza zapis treści poleceń, także przy błędzie. Serwer zapisuje je jako
# SCRAM-SHA-256 (password_encryption w db/config/postgresql.conf) — skrypt to sprawdza na końcu.

# Podpowłoka: bez prawa wykonania (np. po klonowaniu na Windows) obraz wczytuje *.sh przez `.`,
# a wtedy ustawienia powłoki i exit nie mogą dotknąć skryptu startowego obrazu.
(
    set -euo pipefail
    for role in app_rw replicator monitoring dr_operator; do
        if [ ! -s "/run/feniks/${role}_password" ]; then
            echo "10-roles.sh: brak /run/feniks/${role}_password — sekret ${role}_password (scripts/init-secrets.sh)" >&2
            exit 1
        fi
    done

    PGHOST='' PGHOSTADDR='' psql -X -q -v ON_ERROR_STOP=1 --no-password \
        --username "${POSTGRES_USER:-postgres}" --dbname orders <<'SQL'
-- treść poleceń z hasłami nie może trafić do logu serwera (log_statement, błąd, czas wykonania)
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SET log_min_duration_statement = -1;

\set app_rw_password `cat /run/feniks/app_rw_password`
\set replicator_password `cat /run/feniks/replicator_password`
\set monitoring_password `cat /run/feniks/monitoring_password`
\set dr_operator_password `cat /run/feniks/dr_operator_password`

CREATE ROLE app_rw LOGIN PASSWORD :'app_rw_password';
GRANT CONNECT ON DATABASE orders TO app_rw;
GRANT USAGE ON SCHEMA public TO app_rw;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO app_rw;   -- bez DELETE, TRUNCATE i DDL
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO app_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO app_rw;

CREATE ROLE replicator LOGIN REPLICATION PASSWORD :'replicator_password';

CREATE ROLE monitoring LOGIN PASSWORD :'monitoring_password';
GRANT pg_monitor TO monitoring;

CREATE ROLE dr_operator LOGIN PASSWORD :'dr_operator_password';

\unset app_rw_password
\unset replicator_password
\unset monitoring_password
\unset dr_operator_password

-- pg_promote() jest obiektem bazy, więc uprawnienie nadajemy w bazie postgres, z którą łączy się
-- dr_operator (pg_hba-dr.conf; tak jak w PoC-1) — nadane w bazie orders nie działa w bazie postgres
\connect postgres
GRANT EXECUTE ON FUNCTION pg_promote(boolean, integer) TO dr_operator;   -- wyłącznie promocja repliki

DO $$
BEGIN
    IF (SELECT count(*) FROM pg_authid
        WHERE rolname IN ('app_rw', 'replicator', 'monitoring', 'dr_operator')
          AND rolpassword LIKE 'SCRAM-SHA-256$%') <> 4 THEN
        RAISE EXCEPTION '10-roles.sh: hasła ról nie są zapisane jako SCRAM-SHA-256 (password_encryption)';
    END IF;
END
$$;
SQL
    echo "10-roles.sh: role app_rw, replicator, monitoring, dr_operator (hasła SCRAM-SHA-256)"
)
