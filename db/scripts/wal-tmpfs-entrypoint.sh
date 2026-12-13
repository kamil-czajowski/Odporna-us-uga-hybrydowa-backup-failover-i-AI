#!/usr/bin/env bash
# Nakładka S1 (chaos/compose.s1.yml): pg_wal bazy Edge leży na tmpfs (wolumen edge-wal). Tmpfs znika
# przy restarcie Dockera (Docker Desktop, maszyna wirtualna, host) albo gdy żaden kontener go nie
# montuje — a bez plików WAL baza nie wstaje: „PANIC: could not locate a valid checkpoint record”.
#
# Ten skrypt opakowuje feniks-entrypoint.sh:
#   * przy zatrzymaniu (docker stop, make stop, zamknięcie Dockera) przekazuje sygnał serwerowi i gdy
#     tylko pg_control pokaże „shut down” (punkt kontrolny zamknięcia zapisany — WAL już się nie zmieni),
#     kopiuje pg_wal z tmpfs na zwykły wolumen edge-wal-kopia. Nie czeka na wyjście serwera: po punkcie
#     kontrolnym archiwizator próbuje jeszcze wysłać ostatni segment przez tunel, który Docker właśnie
#     zatrzymuje, i serwer potrafi nie zdążyć przed SIGKILL (tak było 13.12.2026). Po wyjściu serwera
#     kopia jest odświeżana;
#   * przy starcie — jeśli tmpfs jest pusty, a kopia istnieje, przywraca z niej pg_wal. Kopię usuwa
#     przy każdym starcie, więc użyta może być tylko kopia z ostatniego zatrzymania (nigdy starsza
#     od plików danych).
# Nie pomoże po twardym zabiciu (docker kill, awaria hosta) — wtedy kopii nie ma.
set -uo pipefail

WAL=/pgwal/pg_wal
KOPIA=/pgwal-kopia/pg_wal
PGDATA_DIR=${PGDATA:-/var/lib/postgresql/18/docker}

log() { echo "wal-tmpfs: $*" >&2; }

zapisz_kopie() {
    rm -rf "$KOPIA.tmp"
    if cp -a "$WAL" "$KOPIA.tmp" && rm -rf "$KOPIA" && mv "$KOPIA.tmp" "$KOPIA"; then
        log "$1 — kopia pg_wal zapisana w $KOPIA ($(du -sh "$KOPIA" | cut -f1))"
    else
        log "$1 — nie udało się zapisać kopii pg_wal"
        rm -rf "$KOPIA.tmp"
    fi
}

klaster_zamkniety() {
    pg_controldata "$PGDATA_DIR" 2>/dev/null | grep -q '^Database cluster state: *shut down$'
}

utracony=0   # WAL przepadł bez kopii — wtedy nie zapisujemy „kopii” pustego katalogu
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
zatrzymanie=0
# PID 1 dostaje sygnał zatrzymania (STOPSIGNAL obrazu: SIGINT = fast shutdown) — przekazujemy serwerowi.
for sig in INT TERM QUIT; do
    # shellcheck disable=SC2064
    trap "zatrzymanie=1; kill -$sig \"\$child\" 2>/dev/null" "$sig"
done

zapisana=0
while kill -0 "$child" 2>/dev/null; do
    if [ "$zatrzymanie" = 0 ]; then
        wait "$child"          # przerywa go sygnał zatrzymania (trap) albo wyjście serwera
    else
        if [ "$zapisana" = 0 ] && [ "$utracony" = 0 ] && klaster_zamkniety; then
            zapisz_kopie "punkt kontrolny zamknięcia zapisany"
            zapisana=1
        fi
        sleep 0.2
    fi
done
wait "$child"
rc=$?

if [ "$utracony" = 0 ] && [ -d "$WAL" ]; then
    zapisz_kopie "serwer zakończony (kod $rc)"
fi
exit "$rc"
