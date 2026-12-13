#!/usr/bin/env bash
# Nakładka S1 (chaos/compose.s1.yml): pg_wal bazy Edge leży na tmpfs (wolumen edge-wal). Tmpfs znika
# przy restarcie Dockera (Docker Desktop, maszyna wirtualna, host) albo gdy żaden kontener go nie
# montuje — a bez plików WAL baza nie wstaje: „PANIC: could not locate a valid checkpoint record”.
#
# Ten skrypt opakowuje feniks-entrypoint.sh:
#   * przy zatrzymaniu (docker stop / zamknięcie Dockera) — po wyjściu serwera kopiuje pg_wal z tmpfs
#     na zwykły wolumen edge-wal-kopia;
#   * przy starcie — jeśli tmpfs jest pusty, a kopia istnieje, przywraca z niej pg_wal. Kopię usuwa
#     przy każdym starcie, więc użyta może być tylko kopia z ostatniego zatrzymania (nigdy starsza
#     od plików danych).
# Nie pomoże po twardym zabiciu całego Dockera (bez zatrzymania kontenerów) — wtedy kopii nie ma.
set -uo pipefail

WAL=/pgwal/pg_wal
KOPIA=/pgwal-kopia/pg_wal
PGDATA_DIR=${PGDATA:-/var/lib/postgresql/18/docker}

log() { echo "wal-tmpfs: $*" >&2; }
utracony=0   # WAL przepadł bez kopii — wtedy po wyjściu serwera nie zapisujemy „kopii” pustego katalogu

if [ -z "$(ls -A "$WAL" 2>/dev/null)" ]; then
    if [ -d "$KOPIA" ]; then
        log "tmpfs z WAL jest pusty (restart Dockera?) — przywracam pg_wal z kopii z ostatniego zatrzymania"
        rm -rf "$WAL"
        cp -a "$KOPIA" "$WAL" || { log "nie udało się skopiować $KOPIA do $WAL"; exit 1; }
    elif [ -f "$PGDATA_DIR/PG_VERSION" ]; then
        log "tmpfs z WAL jest pusty i brak kopii (ostatnie zatrzymanie nie było czyste) — serwer nie wstanie; laboratorium: make demo"
        utracony=1
    fi
fi
rm -rf "$KOPIA" "$KOPIA.tmp"

feniks-entrypoint.sh "$@" &
child=$!
# PID 1 dostaje sygnał zatrzymania (STOPSIGNAL obrazu: SIGINT = fast shutdown) — przekazujemy serwerowi.
trap 'kill -INT "$child" 2>/dev/null' INT
trap 'kill -TERM "$child" 2>/dev/null' TERM
trap 'kill -QUIT "$child" 2>/dev/null' QUIT
while kill -0 "$child" 2>/dev/null; do
    wait "$child"
done
wait "$child"
rc=$?

if [ "$utracony" = 0 ] && [ -d "$WAL" ]; then
    if cp -a "$WAL" "$KOPIA.tmp" && mv "$KOPIA.tmp" "$KOPIA"; then
        log "serwer zakończony (kod $rc) — kopia pg_wal zapisana w $KOPIA ($(du -sh "$KOPIA" | cut -f1))"
    else
        log "nie udało się zapisać kopii pg_wal"
        rm -rf "$KOPIA.tmp"
    fi
fi
exit "$rc"
