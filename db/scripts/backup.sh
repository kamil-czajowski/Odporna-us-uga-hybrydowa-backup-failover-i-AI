#!/usr/bin/env bash
# Jedna kopia pgBackRest w backup-scheduler (US-22): z harmonogramu (db/config/backup.crontab)
# i na żądanie — to polecenie wywołuje `make backup TYPE=full|diff` (US-19):
#   docker compose exec backup-scheduler backup.sh full
# Kopia różnicowa bez wcześniejszej kopii pełnej zostaje przez pgBackRest zamieniona na pełną.
# Po udanej kopii pgBackRest od razu wykonuje expire (expire-auto=y, repo1-retention-full=3).
# Kopie wykonujemy wyłącznie w tym kontenerze: blokada pgBackRest (lock-path) jest lokalna, więc
# równoległa kopia uruchomiona w db-primary nie byłaby z nią uzgodniona.
set -euo pipefail

type=${1:-}
case $type in
    full | diff) ;;
    *) echo "użycie: backup.sh full|diff" >&2; exit 2 ;;
esac

# pgBackRest nie działa jako root — `docker compose exec` bez `-u postgres` też ma zadziałać
if [ "$(id -u)" = 0 ]; then
    exec gosu postgres "${BASH_SOURCE[0]}" "$@"
fi

log() { printf '%s [backup] %s\n' "$(date -u +%FT%TZ)" "$*"; }

start=$(date +%s)
log "start: kopia $type"
if pgbackrest --stanza=feniks --type="$type" backup; then
    log "koniec: kopia $type — OK ($(($(date +%s) - start)) s)"
    backup-metrics.sh || log "UWAGA: metryki kopii dla D1 niezapisane (kopia jest poprawna)" >&2
else
    rc=$?
    log "koniec: kopia $type — BŁĄD (kod $rc)" >&2
    exit "$rc"
fi
