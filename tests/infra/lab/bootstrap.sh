#!/usr/bin/env bash
# Zastępstwo testowe (tylko laboratorium) elementów z zadań innych ról, bez których nie da się
# przetestować na żywym środowisku replikacji, kopii i scenariuszy awarii. Wersje docelowe:
#   - role app_rw, replicator, monitoring, dr_operator  → db/init/10-roles.* (US-29, Security)
#   - bucket feniks-pgbackrest: wersjonowanie, Object Lock GOVERNANCE 7 dni (docs/06) → US-21
# Slot dr_slot tworzy już inicjalizacja bazy głównej (db/init/30-replication.sql, US-20), a stanzę
# pgBackRest — backup-scheduler (US-22); skrypt tylko sprawdza slot i czeka na gotowość stanzy.
#
# Skrypt jest idempotentny i niczego nie nadpisuje: rola albo bucket, które już istnieją (np. z wersji
# docelowej), zostają bez zmian. Po scaleniu US-29 i US-21 skrypt można usunąć.
#
# Użycie (po `docker compose up`, z katalogu głównego repozytorium; katalog sekretów jak dla
# Compose — z plikami breakglass_key i breakglass_secret z tests/infra/make-test-secrets.sh):
#   FENIKS_SECRETS_DIR=<katalog> tests/infra/lab/bootstrap.sh
set -euo pipefail

SECRETS=$(cd "${FENIKS_SECRETS_DIR:-./secrets}" && pwd)   # bezwzględna ścieżka dla `docker run -v`
PROJECT=${COMPOSE_PROJECT_NAME:-feniks}
PRIMARY=$PROJECT-db-primary-1
REPLICA=$PROJECT-db-replica-1
SCHEDULER=$PROJECT-backup-scheduler-1
BUCKET=feniks-pgbackrest
AWS_IMAGE=amazon/aws-cli:2.42.1@sha256:b0102d2269f87d8531d931c1a59e248101ace586886e6c077058d94c1c37b846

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

# ------------------------------------------------------------------ PostgreSQL: role (i kontrola slotu)
wait_healthy "$PRIMARY"
log "role w $PRIMARY (istniejące zostają bez zmian)"
# Hasła czyta psql w kontenerze (\set z poleceniem w odwrotnych apostrofach) — nie trafiają
# do argumentów procesów ani na hosta. Uprawnienia jak w docs/05, rozdział 4.
docker exec -i -u postgres "$PRIMARY" psql -X -q -v ON_ERROR_STOP=1 -d orders <<'SQL'
\set app_rw_password `cat /run/feniks/app_rw_password`
\set replicator_password `cat /run/feniks/replicator_password`
\set monitoring_password `cat /run/feniks/monitoring_password`
\set dr_operator_password `cat /run/feniks/dr_operator_password`

SELECT NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_rw') AS nowa_app_rw,
       NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'replicator') AS nowa_replicator,
       NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'monitoring') AS nowa_monitoring,
       NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dr_operator') AS nowa_dr_operator \gset

\if :nowa_app_rw
CREATE ROLE app_rw LOGIN PASSWORD :'app_rw_password';
GRANT CONNECT ON DATABASE orders TO app_rw;
GRANT USAGE ON SCHEMA public TO app_rw;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO app_rw;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO app_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE ON SEQUENCES TO app_rw;
\echo [bootstrap] utworzono rolę app_rw
\endif
\if :nowa_replicator
CREATE ROLE replicator LOGIN REPLICATION PASSWORD :'replicator_password';
\echo [bootstrap] utworzono rolę replicator
\endif
\if :nowa_monitoring
CREATE ROLE monitoring LOGIN PASSWORD :'monitoring_password';
GRANT pg_monitor TO monitoring;
\echo [bootstrap] utworzono rolę monitoring
\endif
\if :nowa_dr_operator
CREATE ROLE dr_operator LOGIN PASSWORD :'dr_operator_password';
GRANT EXECUTE ON FUNCTION pg_promote(boolean, integer) TO dr_operator;
\echo [bootstrap] utworzono rolę dr_operator
\endif
SQL
slot=$(docker exec -u postgres "$PRIMARY" psql -X -At -d postgres -c \
    "SELECT slot_type || ', rezerwacja WAL od ' || coalesce(restart_lsn::text, 'brak')
     FROM pg_replication_slots WHERE slot_name = 'dr_slot'")
[ -n "$slot" ] || die "brak slotu dr_slot — wolumen sprzed db/init/30-replication.sql? (docker compose down -v)"
log "slot dr_slot (db/init/30-replication.sql): $slot"

# ------------------------------------------------------------------ S3: bucket z Object Lock
[ -s "$SECRETS/breakglass_key" ] && [ -s "$SECRETS/breakglass_secret" ] \
    || die "brak $SECRETS/breakglass_key lub breakglass_secret (tests/infra/make-test-secrets.sh)"
net=${PROJECT}_net-dr-vault
docker network inspect "$net" >/dev/null 2>&1 || die "brak sieci $net — czy object-storage działa?"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
( umask 077
  printf '[default]\naws_access_key_id = %s\naws_secret_access_key = %s\n' \
      "$(cat "$SECRETS/breakglass_key")" "$(cat "$SECRETS/breakglass_secret")" > "$tmp/credentials" )

# aws-cli w jednorazowym kontenerze w strefie kopii (N09), jak backup-verifier: tylko HTTPS
# bramy S3 z weryfikacją CA; tożsamość break-glass z uprawnieniem Admin (docs/05, rozdział 2)
aws_() {
    docker run --rm --network "$net" \
        -v "$tmp/credentials:/aws/credentials:ro" \
        -v "$SECRETS/pki/ca.crt:/aws/ca.crt:ro" \
        -e AWS_SHARED_CREDENTIALS_FILE=/aws/credentials -e AWS_CA_BUNDLE=/aws/ca.crt \
        -e AWS_DEFAULT_REGION=us-east-1 -e AWS_ENDPOINT_URL=https://object-storage:8333 \
        -e AWS_MAX_ATTEMPTS=1 -e AWS_PAGER= \
        "$AWS_IMAGE" "$@"
}

for ((i = 0; i < 60; i++)); do aws_ s3api list-buckets >/dev/null 2>&1 && break; sleep 2; done
aws_ s3api list-buckets >/dev/null || die "brama S3 nie odpowiada"

if aws_ s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
    log "bucket $BUCKET już istnieje — bez zmian"
else
    aws_ s3api create-bucket --bucket "$BUCKET" --object-lock-enabled-for-bucket >/dev/null
    aws_ s3api put-object-lock-configuration --bucket "$BUCKET" --object-lock-configuration \
        '{"ObjectLockEnabled":"Enabled","Rule":{"DefaultRetention":{"Mode":"GOVERNANCE","Days":7}}}'
    log "utworzono bucket $BUCKET (wersjonowanie, Object Lock GOVERNANCE 7 dni)"
fi
aws_ s3api get-object-lock-configuration --bucket "$BUCKET" --output text \
    --query 'ObjectLockConfiguration.[ObjectLockEnabled,Rule.DefaultRetention.Mode,Rule.DefaultRetention.Days]' \
    | sed 's/^/[bootstrap] Object Lock: /'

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
