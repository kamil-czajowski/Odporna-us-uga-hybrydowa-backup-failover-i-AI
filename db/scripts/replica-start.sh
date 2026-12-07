#!/usr/bin/env bash
# Start repliki hot standby (db-replica), przeniesiony z PoC-1. Przy pustym katalogu danych
# klonuje bazę główną przez tunel (pg_basebackup, sslmode=verify-full, slot dr_slot), potem
# uruchamia PostgreSQL. Dopóki na bazie głównej nie ma roli replicator (US-29) i slotu dr_slot
# (US-20), ponawia próbę co 2 s.
set -euo pipefail

PGDATA=${PGDATA:-/var/lib/postgresql/18/docker}

# libpq wymaga, by plik haseł należał do użytkownika i miał prawa 0600
printf '*:*:*:replicator:%s\n' "$(cat /run/feniks/replicator_password)" > /run/feniks/replicator.pgpass
chown postgres:postgres /run/feniks/replicator.pgpass
chmod 0600 /run/feniks/replicator.pgpass

mkdir -p "$PGDATA"
chown -R postgres:postgres /var/lib/postgresql
chmod 0700 "$PGDATA"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
    echo "[replica-start] klonowanie bazy głównej przez tunel: ${PRIMARY_CONNINFO}"
    until gosu postgres pg_basebackup \
            --dbname="${PRIMARY_CONNINFO}" \
            --pgdata="$PGDATA" \
            --wal-method=stream \
            --slot=dr_slot \
            --checkpoint=fast \
            --write-recovery-conf \
            --verbose; do
        echo "[replica-start] pg_basebackup nieudany — ponowienie za 2 s"
        find "$PGDATA" -mindepth 1 -delete
        sleep 2
    done
    echo "[replica-start] klon gotowy"
fi

exec gosu postgres postgres -c config_file=/etc/postgresql/postgresql.conf
