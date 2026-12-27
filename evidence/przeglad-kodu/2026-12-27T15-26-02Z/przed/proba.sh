#!/usr/bin/env bash
# Próba „przed” (commit d3977cb): co przegląd i alerty przeoczają — uwagi z przeglądu kodu
set -uo pipefail
cd /praca/feniks; export COMPOSE_MENU=0 COMPOSE_PROGRESS=quiet COMPOSE_PROFILES=core,monitoring
O=/dziennik/przed; mkdir -p $O
git log --oneline -1; date -u +%T
make init >/dev/null 2>&1 && make up >/dev/null 2>&1 && make seed >/dev/null 2>&1; echo "stos rc=$? $(date -u +%T)"
make verify 2>&1 | tail -1
H=$(awk '$1 == "loadgen" { print $2 }' secrets/api_key_hashes)
echo "== 1. zapytanie o klucz API dłuższe niż 500 ms (tabela api_keys zablokowana na 1,5 s)"
docker compose exec -T -u postgres db-primary psql -Xq -d orders -c "begin; lock table api_keys in access exclusive mode; select pg_sleep(1.5); commit" </dev/null >/dev/null &
sleep 0.5; curl -s -o /dev/null -w 'API: %{http_code} po %{time_total} s\n' --cacert secrets/pki/ca.crt -H "X-API-Key: $(cat secrets/api_key_loadgen)" "https://localhost:8443/api/v1/orders?limit=1"; wait
sleep 1; docker compose logs --no-log-prefix db-primary 2>&1 | grep -A1 "FROM api_keys" | sed "s/$H/<PEŁNY SKRÓT KLUCZA loadgen>/" | tail -4
echo "wystąpienia pełnego skrótu w logu bazy: $(docker compose logs --no-log-prefix db-primary 2>&1 | grep -c "$H")"
echo "== 2. zatrzymane: pg-exporter-dr i blackbox"; docker compose stop pg-exporter-dr blackbox >/dev/null 2>&1; date -u +%T
sleep 100
docker compose exec -T prometheus wget -qO- 'http://localhost:9090/api/v1/query?query=ALERTS' </dev/null | jq -r '.data.result[].metric | "alert: \(.alert_id) \(.alertstate)"' | sort -u; echo "(koniec listy alertów) $(date -u +%T)"
docker compose exec -T prometheus wget -qO- 'http://localhost:9090/api/v1/query?query=up' </dev/null | jq -r '.data.result[] | "\(.value[1]) \(.metric.job) \(.metric.site // "-") \(.metric.instance)"' | sort
python3 scripts/config_review.py --out $O/audyt > $O/audyt.txt 2>&1; echo "audyt rc=$?"; grep -E "NIEZGODNE|K-17|K-39|K-40|K-41|WYNIK" $O/audyt.txt
docker compose start pg-exporter-dr blackbox >/dev/null 2>&1
echo "KONIEC przed $(date -u +%T)"
