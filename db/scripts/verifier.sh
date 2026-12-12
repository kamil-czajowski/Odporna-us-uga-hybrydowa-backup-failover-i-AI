#!/usr/bin/env bash
# backup-verifier (C10) — polecenia na żądanie (US-24 — RB-05, US-23 — RB-02):
#   verifier.sh verify                 pgbackrest verify (sumy kontrolne plików kopii i WAL w repozytorium)
#   verifier.sh info                   pgbackrest info
#   verifier.sh restore [opcje]        odtworzenie do pustego katalogu i start PostgreSQL na pierwszym planie;
#                                      opcje pgBackRest, np. --type=xid --target=123 --target-exclusive
#                                      --target-action=promote; bez opcji — do końca archiwum WAL
# Sterowanie i walidację danych robią scripts/verify_backup.py i scripts/restore.py (z hosta).
set -euo pipefail
PGDATA=/var/lib/postgresql/18/docker
mode=${1:-}
shift || true
case $mode in
    verify) exec gosu postgres pgbackrest --stanza=feniks verify "$@" ;;
    info)   exec gosu postgres pgbackrest --stanza=feniks info "$@" ;;
    restore)
        mkdir -p "$PGDATA"
        chown -R postgres:postgres /var/lib/postgresql
        chmod 0700 "$PGDATA"
        find "$PGDATA" -mindepth 1 -delete
        echo "[verifier] pgbackrest restore $*"
        gosu postgres pgbackrest --stanza=feniks "$@" restore
        echo "[verifier] start PostgreSQL z odtworzonego katalogu"
        exec gosu postgres postgres -c config_file=/etc/postgresql/postgresql.conf
        ;;
    *) sed -n '2,7p' "$0" | sed 's/^# *//' >&2; exit 2 ;;
esac
