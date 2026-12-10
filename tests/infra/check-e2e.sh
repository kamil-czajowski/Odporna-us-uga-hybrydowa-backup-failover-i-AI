#!/usr/bin/env bash
# INT-01 (dokument 09): przepływ end-to-end na działającym środowisku — zamówienie przez bramę →
# widoczne w replice DR (≤ 5 s) → segment WAL z zamówieniem w S3 (≤ 2 min) → `pgbackrest info`
# pokazuje kopię. Do tego kontrole bramy (US-17) i klucza API (US-12, gdy jest).
# Wymaga `make up` i `make seed`; FENIKS_SECRETS_DIR jak dla Compose. Kod wyjścia 0 = brak FAIL.
# Użycie (z katalogu repozytorium): tests/infra/check-e2e.sh
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
export COMPOSE_PROFILES=${COMPOSE_PROFILES:-core,monitoring}
SECRETS=${FENIKS_SECRETS_DIR:-./secrets}
CA=$SECRETS/pki/ca.crt
URL=https://localhost:8443          # nazwa localhost jest w SAN certyfikatu bramy
KEYFILE=$SECRETS/api_key_loadgen    # klucz klienta loadgen (US-12)

pass=0; fail=0; skip=0
ok()  { printf 'PASS  %s\n' "$1"; pass=$((pass + 1)); }
bad() { printf 'FAIL  %s — %s\n' "$1" "$2"; fail=$((fail + 1)); }
skp() { printf 'SKIP  %s — %s\n' "$1" "$2"; skip=$((skip + 1)); }
section() { printf '\n== %s\n' "$*"; }
now_ms() { python3 -c 'import time; print(int(time.time() * 1000))'; }
sql() { docker compose exec -T -u postgres "$1" psql -XAtq -d "$2" -c "$3" 2>/dev/null; }
gw() { curl -sS --cacert "$CA" --max-time 10 "$@"; }
code_of() { gw -o /dev/null -w '%{http_code}' "$@" 2>/dev/null || true; }
finish() {
    printf '\nWYNIK INT-01 i kontroli bramy: %d PASS, %d FAIL, %d SKIP\n' "$pass" "$fail" "$skip"
    [ "$fail" = 0 ]; exit
}

# nagłówek z kluczem w pliku tymczasowym: klucz nie trafia do argumentów procesu ani do logu
key=(); hdr=$(mktemp)   # ${key[@]+…}: pusta tablica przy set -u w bash 3.2 (macOS); trap 'rm -f "$hdr"' EXIT
if [ -f "$KEYFILE" ]; then printf 'X-API-Key: %s\n' "$(cat "$KEYFILE")" > "$hdr"; key=(-H "@$hdr"); fi

section "E. Brama (US-17)"
c=$(code_of "$URL/health/ready")
[ "$c" = 200 ] && ok "E1 /health/ready przez bramę: 200, TLS z certyfikatem lokalnego CA" \
    || bad "E1 /health/ready przez bramę" "kod $c"
blocked=""
for p in /metrics /docs /lab/stan; do c=$(code_of "$URL$p"); [ "$c" = 404 ] || blocked+=" $p($c)"; done
[ -z "$blocked" ] && ok "E2 ścieżki wewnętrzne /metrics, /docs, /lab/* zablokowane na bramie (404)" \
    || bad "E2 ścieżki wewnętrzne dostępne z zewnątrz" "$blocked"
st=$(scripts/gateway.sh state 2>/dev/null)
edge=$(awk '$1 == "edge" { print $2 }' <<<"$st"); dr=$(awk '$1 == "dr" { print $2 }' <<<"$st")
[ "$edge" = UP ] && [ "$dr" = DOWN ] \
    && ok "E3 runtime API: edge UP (główny), dr DOWN (zapasowy, replika tylko do odczytu)" \
    || bad "E3 stan serwerów w bramie" "edge=$edge dr=$dr"

section "K. Klucz API (US-12)"
if [ ${#key[@]} -gt 0 ]; then
    c1=$(code_of "$URL/api/v1/orders")
    c2=$(code_of -H "X-API-Key: zly-klucz-0000" "$URL/api/v1/orders")
    c3=$(code_of ${key[@]+"${key[@]}"} "$URL/api/v1/orders")
    [ "$c1" = 401 ] && [ "$c2" = 401 ] && [ "$c3" = 200 ] \
        && ok "K1 bez klucza 401, zły klucz 401, klucz loadgen 200" \
        || bad "K1 uwierzytelnianie kluczem" "bez klucza $c1, zły $c2, poprawny $c3"
else
    skp "K1 uwierzytelnianie kluczem" "brak $KEYFILE (US-12)"
fi

section "INT-01. Zamówienie → replika → WAL w S3 → kopia"
cust=$(sql db-primary orders "select id from customers order by id limit 1")
sku=$(sql db-primary orders "select sku from products order by sku limit 1")
if [ -z "$cust" ] || [ -z "$sku" ]; then bad "I0 dane startowe" "brak klientów lub produktów — make seed"; finish; fi
body=$(printf '{"customer_id": %s, "items": [{"sku": "%s", "quantity": 2}]}' "$cust" "$sku")
t0=$(now_ms)
resp=$(gw ${key[@]+"${key[@]}"} -H 'Content-Type: application/json' -d "$body" -w '\n%{http_code}' "$URL/api/v1/orders" 2>&1)
code=${resp##*$'\n'}
id=$(python3 -c 'import json, sys; print(json.load(sys.stdin)["id"])' <<<"${resp%$'\n'*}" 2>/dev/null)
if [ "$code" = 201 ] && [ -n "$id" ]; then ok "I1 POST /api/v1/orders przez bramę: 201, zamówienie $id"
else bad "I1 POST /api/v1/orders przez bramę" "kod $code"; finish; fi
# segment WAL bieżącej pozycji zapisu — zatwierdzone zamówienie jest w nim albo we wcześniejszym
seg=$(sql db-primary postgres "select pg_walfile_name(pg_current_wal_insert_lsn())")

seen=""
while [ $(($(now_ms) - t0)) -le 5000 ]; do
    [ "$(sql db-replica orders "select 1 from orders where id = $id")" = 1 ] && { seen=$(($(now_ms) - t0)); break; }
done
[ -n "$seen" ] && ok "I2 zamówienie $id widoczne w db-replica po $seen ms (próg 5000 ms)" \
    || bad "I2 zamówienie w replice" "nie pojawiło się w 5 s"

c=$(code_of ${key[@]+"${key[@]}"} "$URL/api/v1/orders/$id")
[ "$c" = 200 ] && ok "I3 GET /api/v1/orders/$id przez bramę: 200" || bad "I3 odczyt zamówienia przez bramę" "kod $c"

archived=""
while [ $(($(now_ms) - t0)) -le 150000 ]; do
    last=$(sql db-primary postgres "select coalesce(last_archived_wal, '') from pg_stat_archiver")
    # ta sama linia czasu: porównujemy numer segmentu (16 ostatnich cyfr szesnastkowych nazwy)
    if [ ${#last} = 24 ] && (( 16#${last:8} >= 16#${seg:8} )); then archived=$(($(now_ms) - t0)); break; fi
    sleep 2
done
if [ -n "$archived" ] && [ "$archived" -le 120000 ]; then
    ok "I4 segment WAL $seg z zamówieniem w S3 po $((archived / 1000)) s (próg 120 s; archive_timeout 60 s)"
else bad "I4 segment WAL $seg w S3" "${archived:-brak po 150000} ms"; fi

info=$(docker compose exec -T -u postgres backup-scheduler pgbackrest --stanza=feniks --output=json info 2>/dev/null)
read -r nb last_label status < <(python3 -c '
import json, sys
s = json.load(sys.stdin)[0]
b = s.get("backup", [])
print(len(b), b[-1]["label"] if b else "-", s["status"]["message"].replace(" ", "_"))' <<<"$info" 2>/dev/null) || nb=0
[ "${nb:-0}" -ge 1 ] && ok "I5 pgbackrest info: kopie w repozytorium — $nb, ostatnia $last_label (stanza: $status)" \
    || bad "I5 kopia w pgbackrest info" "brak kopii"

finish
