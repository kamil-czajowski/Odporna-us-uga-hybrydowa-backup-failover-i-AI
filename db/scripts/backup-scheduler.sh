#!/usr/bin/env bash
# Start usługi backup-scheduler (C05, US-22) — pgBackRest i supercronic w Edge.
#
# Kontener korzysta z obrazu bazy (db/image), ale nie uruchamia PostgreSQL: pliki klastra
# db-primary widzi przez wspólny wolumen (tylko do odczytu), a z serwerem łączy się przez jego
# gniazdo uniksowe we wspólnym wolumenie (/var/run/postgresql, rola postgres, metoda peer).
# Do repozytorium w S3 łączy się przez tunel (dr-s3.vpn, klucz pgbr-writer-edge).
#
# 1. Sprawdza harmonogram (supercronic -test) i czeka na bazę główną.
# 2. Tworzy stanzę `feniks` (polecenie idempotentne) — ponawia co 10 s, dopóki brama S3 i bucket
#    z Object Lock (US-21: storage/create-bucket.sh) nie są gotowe. Do tego
#    czasu archive_command w db-primary zawodzi, a PostgreSQL ponawia archiwizację sam.
# 3. Gdy repozytorium nie ma żadnej kopii, od razu robi kopię pełną — punkt startowy PITR,
#    zanim zadziała harmonogram.
# 4. Zapisuje znacznik gotowości (healthcheck) i uruchamia supercronic jako postgres.
set -euo pipefail

CRONTAB=${FENIKS_CRONTAB:-/etc/feniks/backup.crontab}
READY=/tmp/backup-scheduler.ready
PGDATA=${PGDATA:-/var/lib/postgresql/18/docker}

log() { printf '%s [backup-scheduler] %s\n' "$(date -u +%FT%TZ)" "$*"; }
pause() { sleep "$1" & wait $!; }          # sleep w tle, żeby SIGTERM nie czekał na koniec pauzy
trap 'log "zatrzymanie (sygnał)"; exit 143' TERM INT

rm -f "$READY"
command -v supercronic >/dev/null || {
    log "BŁĄD: obraz bez supercronic (zbudowany z innej gałęzi?) — przebuduj: docker compose build backup-scheduler"
    exit 1
}
supercronic -test "$CRONTAB" >/dev/null || { log "BŁĄD: niepoprawny harmonogram $CRONTAB"; exit 1; }

until [ -s "$PGDATA/PG_VERSION" ] && gosu postgres psql -X -At -d postgres -c 'SELECT 1' >/dev/null 2>&1; do
    log "czekam na bazę główną (pliki $PGDATA, gniazdo /var/run/postgresql)"
    pause 5
done

attempt=1
until out=$(gosu postgres pgbackrest --stanza=feniks stanza-create 2>&1); do
    log "stanza-create nieudane (próba $attempt), ponowienie za 10 s: $(grep -m1 'ERROR' <<<"$out" || tail -1 <<<"$out")"
    attempt=$((attempt + 1))
    pause 10
done
printf '%s\n' "$out"
log "stanza feniks gotowa (próba $attempt)"

info=$(gosu postgres pgbackrest --stanza=feniks --output=json info)
if grep -q '"backup":\[\]' <<<"$info"; then
    log "repozytorium bez kopii — pierwsza kopia pełna"
    backup.sh full || log "pierwsza kopia pełna nieudana — ponowi ją harmonogram (diff bez kopii pełnej = full)"
else
    gosu postgres backup-metrics.sh || log "UWAGA: metryki kopii dla D1 niezapisane"
fi

touch "$READY"
log "harmonogram ($CRONTAB, UTC): $(grep -v -e '^#' -e '^[[:space:]]*$' "$CRONTAB" | tr -s ' ' | paste -sd ';' -)"
exec gosu postgres supercronic -passthrough-logs "$CRONTAB"
