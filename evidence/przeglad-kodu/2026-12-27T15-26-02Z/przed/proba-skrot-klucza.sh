#!/usr/bin/env bash
# Skrót klucza w logu: zapytanie już przygotowane (psycopg od 5. użycia), blokada trafia na etap „bind”
cd /praca/feniks; export COMPOSE_MENU=0 COMPOSE_PROFILES=core,monitoring
H=$(awk '$1 == "loadgen" { print $2 }' secrets/api_key_hashes); umask 077; printf 'X-API-Key: %s\n' "$(cat secrets/api_key_loadgen)" > /tmp/k
u="https://localhost:8443/api/v1/orders?limit=1"
for _ in $(seq 12); do curl -s -o /dev/null --cacert secrets/pki/ca.crt -H @/tmp/k "$u"; done
docker compose exec -T -u postgres db-primary psql -Xq -d orders -c "begin; lock table api_keys in access exclusive mode; select pg_sleep(1.5); commit" </dev/null >/dev/null &
sleep 0.5; for _ in 1 2 3; do curl -s -o /dev/null -w 'API: %{http_code} po %{time_total} s\n' --cacert secrets/pki/ca.crt -H @/tmp/k "$u" & done; wait; rm -f /tmp/k
sleep 1; docker compose logs --no-log-prefix --since 20s db-primary 2>&1 | grep -A1 "duration.*FROM api_keys" | sed "s/$H/<PEŁNY SKRÓT KLUCZA loadgen>/" | head -6
echo "wystąpienia pełnego skrótu w logu bazy: $(docker compose logs --no-log-prefix db-primary 2>&1 | grep -c "$H")"
