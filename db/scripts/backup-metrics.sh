#!/usr/bin/env bash
# Metryki kopii dla dashboardu D1 (FR-08, US-36): czas ostatniej udanej kopii każdego typu i liczba kopii.
# Źródłem jest `pgbackrest info`, czyli stan repozytorium w magazynie, a nie wynik skryptu kopii.
# Plik we wspólnym wolumenie backup-metrics czyta textfile collector w node-exporter-edge.
# Wywołują: backup.sh po każdej kopii i backup-scheduler.sh przy starcie. Uruchamiać jako postgres.
set -euo pipefail

OUT=${FENIKS_METRICS_DIR:-/var/lib/feniks-metrics}/backup.prom

info=$(pgbackrest --stanza=feniks --output=json info)
kopie=$(grep -oE '"stop":[0-9]+\},"type":"[a-z]+"' <<<"$info" | sed -E 's/"stop":([0-9]+)\},"type":"([a-z]+)"/\2 \1/') || kopie=""
{
    echo '# HELP feniks_backup_last_success_timestamp_seconds Koniec ostatniej udanej kopii w repozytorium pgBackRest'
    echo '# TYPE feniks_backup_last_success_timestamp_seconds gauge'
    awk 'NF { t[$1] = $2 }
         END { for (k in t) printf "feniks_backup_last_success_timestamp_seconds{type=\"%s\"} %s\n", k, t[k] }' <<<"$kopie"
    echo '# HELP feniks_backup_count Liczba kopii w repozytorium pgBackRest'
    echo '# TYPE feniks_backup_count gauge'
    awk 'NF { n++ } END { print "feniks_backup_count", n + 0 }' <<<"$kopie"
} > "$OUT.tmp"
mv "$OUT.tmp" "$OUT"
