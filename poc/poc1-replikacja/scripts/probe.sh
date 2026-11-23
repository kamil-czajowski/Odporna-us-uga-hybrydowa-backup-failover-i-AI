#!/usr/bin/env bash
# Sonda RPO (uproszczona C23): zapis kontrolny co INTERVAL s w jednej sesji TLS (verify-full)
# jako app_rw. Każdy zatwierdzony zapis trafia na stdout jako:
#   <czas_epoch_ms> ACK <numer_klienta> <seq_w_bazie>
# Po awarii bazy sesja się zrywa i sonda kończy pracę — liczy się ostatni potwierdzony numer.
set -uo pipefail

PGPASSWORD="$(cat /run/feniks/app_rw_password)"
export PGPASSWORD
CONN="host=${TARGET_HOST} port=5432 dbname=orders user=app_rw sslmode=verify-full sslrootcert=/run/feniks/ca.crt application_name=rpo-probe connect_timeout=5"

i=0
while :; do
    i=$((i + 1))
    printf "INSERT INTO rpo_probe(client_seq) VALUES (%d) RETURNING 'ACK', client_seq, seq;\n" "$i"
    sleep "${INTERVAL:-0.1}"
done | stdbuf -oL psql "$CONN" -X -q -A -t -F ' ' -v ON_ERROR_STOP=1 2>&1 |
while IFS= read -r line; do
    printf '%s %s\n' "$(date +%s%3N)" "$line"
done
