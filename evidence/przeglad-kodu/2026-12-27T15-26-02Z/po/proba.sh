#!/usr/bin/env bash
# Próba „po” na poprawionym kodzie: świeże środowisko, te same trzy sytuacje co w „przed”, potem pełny przegląd, próba negatywna i SEC
set -uo pipefail
cd /praca/feniks; export COMPOSE_MENU=0 COMPOSE_PROGRESS=quiet COMPOSE_PROFILES=core,monitoring
O=/dziennik/po; rm -rf $O; mkdir -p $O
docker compose --profile '*' down -v >/dev/null 2>&1; git fetch -q origin feat/M6-M7-final && git checkout -q -f FETCH_HEAD; git log --oneline -1; date -u +%T
make init >/dev/null 2>&1 && make up >/dev/null 2>&1; echo "up rc=$? $(date -u +%T)"; make seed >/dev/null 2>&1
prom() { docker compose exec -T prometheus wget -qO- "http://localhost:9090/api/v1/query?query=$(jq -rn --arg q "$1" '$q|@uri')" </dev/null | jq -r "$2"; }
echo "alerty po starcie (15 s co 3 s):"; for _ in 1 2 3 4 5; do prom 'ALERTS{alertstate="firing"}' '[.data.result[].metric.alert_id] | sort | join(" ")'; sleep 3; done
make verify 2>&1 | tail -1
H=$(awk '$1 == "loadgen" { print $2 }' secrets/api_key_hashes); umask 077; printf 'X-API-Key: %s\n' "$(cat secrets/api_key_loadgen)" > /tmp/k; umask 022
u="https://localhost:8443/api/v1/orders?limit=1"
echo "== 1. wolne zapytanie o klucz API"
for _ in $(seq 12); do curl -s -o /dev/null --cacert secrets/pki/ca.crt -H @/tmp/k "$u"; done
docker compose exec -T -u postgres db-primary psql -Xq -d orders -c "begin; lock table api_keys in access exclusive mode; select pg_sleep(1.5); commit" </dev/null >/dev/null &
sleep 0.5; for _ in 1 2 3; do curl -s -o /dev/null -w 'API: %{http_code} po %{time_total} s\n' --cacert secrets/pki/ca.crt -H @/tmp/k "$u" & done; wait; rm -f /tmp/k; sleep 1
docker compose logs --no-log-prefix --since 20s db-primary 2>&1 | grep -A1 "duration.*bind.*FROM api_keys" | sed "s/${H:0:20}[0-9a-f]*/<POCZĄTEK SKRÓTU>/" | head -4
echo "wystąpienia pełnego skrótu w logu bazy: $(docker compose logs --no-log-prefix db-primary 2>&1 | grep -c "$H")"
echo "== 2. przegląd na zdrowym środowisku"; python3 scripts/config_review.py --out $O/audyt > $O/audyt.txt 2>&1; echo "rc=$?"; grep -E "NIEZGODNE|odstępstwo|K-13|K-17|K-30|K-40|K-41|K-44|K-47|WYNIK" $O/audyt.txt
echo "== 3. zatrzymane: pg-exporter-dr i blackbox"; docker compose stop pg-exporter-dr blackbox >/dev/null 2>&1; date -u +%T; sleep 45
prom 'ALERTS{alertstate="firing"}' '.data.result[].metric | "alert: \(.alert_id) \(.alertstate)"' | sort -u; date -u +%T
python3 scripts/config_review.py --out $O/audyt-bez-sond > $O/audyt-bez-sond.txt 2>&1; echo "rc=$?"; grep -E "NIEZGODNE|WYNIK" $O/audyt-bez-sond.txt
docker compose start pg-exporter-dr blackbox >/dev/null 2>&1; sleep 25
echo "== 4. próba negatywna"; bash tests/security/check-audit.sh $O/negatywna > $O/negatywna.txt 2>&1; echo "rc=$?"; grep -vc WYKRYTE $O/negatywna.txt; tail -3 $O/negatywna.txt; grep PRZEOCZONE $O/negatywna.txt
echo "== 5. SEC"; bash tests/security/check-sec.sh $O/sec > $O/check-sec.txt 2>&1; echo "rc=$?"; grep -E "FAIL|SEC-04|SEC-10d|WYNIK" $O/check-sec.txt
echo "KONIEC po $(date -u +%T)"
