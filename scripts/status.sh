#!/usr/bin/env bash
# make status (US-19; dokument 12, rozdział 5): stan usług, bramy, replikacji Edge → DR i kopii.
# Test odtworzenia (RB-05, backup-verifier) to US-24 (M5) — do tego czasu sekcja tylko o tym mówi.
set -uo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROFILES=${COMPOSE_PROFILES:-core,monitoring}
C="docker compose"

section() { printf '\n== %s\n' "$*"; }
psql_on() { # $1 usługa, $2 baza, $3 zapytanie — gniazdo lokalne, rola postgres (peer)
    $C exec -T -u postgres "$1" psql -X -q -d "$2" -P footer=off -c "$3" 2>&1
}

section "Usługi"
$C ps --format 'table {{.Service}}\t{{.Status}}'

section "Brama (backend be_orders)"
scripts/gateway.sh state 2>/dev/null || echo "brama nie działa"

section "Replikacja Edge → DR (db-primary, pg_stat_replication)"
psql_on db-primary postgres "select application_name as replika, state as stan,
    pg_size_pretty(pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn)) as \"zaległość\",
    coalesce(replay_lag, '0'::interval) as \"opóźnienie\" from pg_stat_replication"
psql_on db-replica postgres "select case when pg_is_in_recovery() then 'replika (hot standby)'
    else 'baza główna (po promocji)' end as db_replica,
    now() - pg_last_xact_replay_timestamp() as od_ostatniej_transakcji"

section "Kopie (pgBackRest, repozytorium S3 w DR)"
$C exec -T -u postgres backup-scheduler pgbackrest --stanza=feniks info 2>&1

section "Dane startowe (złota suma kontrolna)"
if [ "$($C exec -T -u postgres db-primary psql -XAtq -d orders \
        -c "select to_regclass('public.seed_info') is not null" 2>/dev/null)" = t ]; then
    psql_on db-primary orders "select * from seed_info"
else
    echo "brak danych startowych — make seed"
fi

section "Test odtworzenia"
echo "RB-05 (pgbackrest verify i test odtworzenia, backup-verifier) — US-24, M5"
