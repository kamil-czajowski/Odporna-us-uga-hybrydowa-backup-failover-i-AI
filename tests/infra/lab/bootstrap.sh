#!/usr/bin/env bash
# Przygotowanie laboratorium po `docker compose up` — do testów infrastruktury na żywym środowisku.
# Zastępstwa elementów innych ról już tu nie ma — skrypt korzysta z wersji docelowych:
#   - role app_rw, replicator, monitoring, dr_operator tworzy inicjalizacja bazy głównej
#     (db/init/10-roles.sh, US-29) — tu tylko kontrola;
#   - bucket feniks-pgbackrest z wersjonowaniem i Object Lock GOVERNANCE 7 dni zakłada
#     storage/create-bucket.sh (US-21) — skrypt go wywołuje;
#   - slot dr_slot tworzy db/init/30-replication.sql (US-20), stanzę pgBackRest — backup-scheduler
#     (US-22) — tu kontrola slotu i oczekiwanie na stanzę, pierwszą kopię pełną i streaming repliki.
# Skrypt jest idempotentny i niczego nie nadpisuje.
#
# Użycie (po `docker compose up`, z katalogu głównego repozytorium; katalog sekretów jak dla
# Compose — z scripts/init-secrets.sh albo tests/infra/make-test-secrets.sh):
#   FENIKS_SECRETS_DIR=<katalog> tests/infra/lab/bootstrap.sh
set -euo pipefail

REPO=$(cd "$(dirname "$0")/../../.." && pwd -P)
SECRETS=$(cd "${FENIKS_SECRETS_DIR:-./secrets}" && pwd)   # bezwzględna ścieżka dla storage/create-bucket.sh
PROJECT=${COMPOSE_PROJECT_NAME:-feniks}
PRIMARY=$PROJECT-db-primary-1
REPLICA=$PROJECT-db-replica-1
SCHEDULER=$PROJECT-backup-scheduler-1

log() { printf '[bootstrap] %s\n' "$*"; }
die() { printf '[bootstrap] BŁĄD: %s\n' "$*" >&2; exit 1; }

wait_healthy() { # $1 kontener, $2 limit [s]
    local c=$1 t=${2:-180} s
    for ((i = 0; i < t; i++)); do
        s=$(docker inspect -f '{{.State.Health.Status}}' "$c" 2>/dev/null || echo brak)
        [ "$s" = healthy ] && return 0
        sleep 1
    done
    die "$c nie jest healthy po ${t} s (stan: $s)"
}

# ------------------------------------------------------------------ PostgreSQL: role i slot (kontrola)
wait_healthy "$PRIMARY"
missing=$(docker exec -u postgres "$PRIMARY" psql -X -At -d postgres -c \
    "SELECT string_agg(r, ' ') FROM unnest(ARRAY['app_rw', 'replicator', 'monitoring', 'dr_operator']) AS r
     WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r)")
[ -z "$missing" ] || die "brak ról: $missing — wolumen bazy sprzed db/init/10-roles.sh? (docker compose down -v)"
log "role z db/init/10-roles.sh: app_rw, replicator, monitoring, dr_operator"
slot=$(docker exec -u postgres "$PRIMARY" psql -X -At -d postgres -c \
    "SELECT slot_type || ', rezerwacja WAL od ' || coalesce(restart_lsn::text, 'brak')
     FROM pg_replication_slots WHERE slot_name = 'dr_slot'")
[ -n "$slot" ] || die "brak slotu dr_slot — wolumen sprzed db/init/30-replication.sql? (docker compose down -v)"
log "slot dr_slot (db/init/30-replication.sql): $slot"

# ------------------------------------------------------------------ S3: bucket z Object Lock (US-21)
FENIKS_SECRETS_DIR=$SECRETS COMPOSE_PROJECT_NAME=$PROJECT "$REPO/storage/create-bucket.sh" \
    | sed 's/^/[bootstrap] /'

# ------------------------------------------------------------------ pgBackRest: stanza (US-22)
# backup-scheduler ponawia stanza-create, dopóki bucketu nie ma; potem robi pierwszą kopię pełną
# i dopiero wtedy jest healthy
if docker inspect "$SCHEDULER" >/dev/null 2>&1; then
    log "czekam, aż backup-scheduler utworzy stanzę i pierwszą kopię pełną"
    wait_healthy "$SCHEDULER" 300
    log "backup-scheduler: stanza feniks gotowa"
fi

# ------------------------------------------------------------------ replika
if docker inspect "$REPLICA" >/dev/null 2>&1; then
    log "czekam, aż replika sklonuje bazę główną przez tunel i zacznie streaming"
    wait_healthy "$REPLICA" 180
    for ((i = 0; i < 60; i++)); do
        st=$(docker exec -u postgres "$PRIMARY" psql -X -At -d postgres -c \
            "SELECT state FROM pg_stat_replication WHERE application_name = 'db-replica'")
        [ "$st" = streaming ] && break
        sleep 1
    done
    [ "${st:-}" = streaming ] || die "replikacja nie jest w stanie streaming (stan: '${st:-brak}')"
    log "replikacja: streaming"
fi
log "gotowe"
