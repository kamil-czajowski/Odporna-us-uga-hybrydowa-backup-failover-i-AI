#!/usr/bin/env bash
# make status (US-19; dokument 12, rozdział 5): stan usług, bramy, replikacji Edge → DR, kopii
# i wynik ostatniego testu odtworzenia (RB-05, make verify).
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

section "Test odtworzenia (RB-05, make verify)"
last=$(ls -d evidence/RB-05/*/ 2>/dev/null | sort | tail -1)
if [ -n "$last" ] && [ -f "${last}report.json" ]; then
    python3 -c '
import json, sys
r = json.load(open(sys.argv[1]))
k = r.get("kopia") or {}
print("ostatni wynik: %s, kopia %s, odtworzenie %s s, koniec %s"
      % (r.get("wynik"), k.get("etykieta", "-"), r.get("odtworzenie_s", "-"), r.get("koniec", "-")))' "${last}report.json"
    if git ls-files --error-unmatch "${last}report.json" >/dev/null 2>&1; then
        echo "dowód: $last — wynik z repozytorium, w tym środowisku testu jeszcze nie było (make verify)"
    else
        echo "dowód: $last"
    fi
else
    echo "brak wyniku — uruchom make verify"
fi
