#!/usr/bin/env bash
# Kontrole działającego środowiska FENIKS: segmentacja i reguły z docker-compose.yml (US-15),
# łącze WAN vpn-link (US-18), izolacja backup-scheduler (US-22) oraz — gdy istnieją role —
# replikacja przez tunel (US-20). Uzupełnia testy statyczne tests/infra/test_compose.py
# o sprawdzenie na uruchomionych kontenerach: tego, co Docker faktycznie utworzył, i tego, co
# faktycznie da się połączyć. Kopie, archiwizację WAL i archive-get sprawdza check-backup.sh.
#
# Użycie (z katalogu głównego repozytorium, po `docker compose up` profili core i monitoring):
#   FENIKS_SECRETS_DIR=<katalog> tests/infra/check-env.sh
# Kod wyjścia 0 = brak FAIL. SKIP oznacza kontrolę, której nie da się jeszcze wykonać
# (brak usługi lub elementu z innego zadania) — z podaną przyczyną.
#
# Sekcja J chwilowo spowalnia i przerywa łącze vpn-link (na kilka sekund), więc nie uruchamiaj
# skryptu w trakcie innego testu awarii.
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
P=${COMPOSE_PROJECT_NAME:-feniks}
SECRETS=${FENIKS_SECRETS_DIR:-$ROOT/secrets}
API=http://127.0.0.1:8475

pass=0; fail=0; skip=0
ok()   { printf 'PASS  %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf 'FAIL  %s%s\n' "$1" "${2:+ — $2}"; fail=$((fail + 1)); }
skp()  { printf 'SKIP  %s — %s\n' "$1" "$2"; skip=$((skip + 1)); }
expect_ok()   { local n=$1; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }
expect_fail() { local n=$1; shift; if "$@" >/dev/null 2>&1; then bad "$n" "nieoczekiwanie się udało"; else ok "$n"; fi; }
section() { printf '\n== %s\n' "$1"; }

cn()  { echo "$P-$1-1"; }
running() { [ "$(docker inspect -f '{{.State.Running}}' "$(cn "$1")" 2>/dev/null)" = true ]; }
health()  { docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}brak{{end}}' "$(cn "$1")" 2>/dev/null; }
ip()  { docker inspect -f "{{(index .NetworkSettings.Networks \"${P}_$2\").IPAddress}}" "$(cn "$1")"; }
tcp() { docker exec "$(cn "$1")" timeout 3 bash -c "exec 3<>/dev/tcp/$2/$3"; }   # kontener z bash
ncz() { docker exec "$(cn "$1")" nc -z -w 3 "$2" "$3"; }                          # kontener z busybox
dns() { docker exec "$(cn "$1")" getent hosts "$2"; }
sql() { docker exec -u postgres "$(cn "$1")" psql -X -At -d postgres -c "$2" 2>/dev/null; }
tls_verify() { # $1 kontener, $2 host:port, $3 nazwa do weryfikacji, $4 dodatkowe opcje s_client
    local out
    out=$(docker exec "$(cn "$1")" bash -c "echo | timeout 8 openssl s_client ${4:-} -connect $2 \
        -servername $3 -verify_hostname $3 -CAfile /run/feniks/ca.crt -verify_return_error 2>&1")
    [[ "$out" == *"Verify return code: 0 (ok)"* ]]
}
hs_ms() { # czas uzgadniania TLS z db-replica do edge-db.vpn:15432 [ms]
    docker exec "$(cn db-replica)" bash -c 's=$(date +%s%N); echo | timeout 15 openssl s_client -starttls postgres \
        -connect edge-db.vpn:15432 -verify_hostname edge-db.vpn -CAfile /run/feniks/ca.crt \
        -verify_return_error >/dev/null 2>&1; e=$(date +%s%N); echo $(( (e - s) / 1000000 ))'
}
median3() { printf '%s\n' "$@" | sort -n | sed -n 2p; }
proxy() { curl -sf -X PATCH "$API/proxies/$1" -H 'Content-Type: application/json' -d "$2" >/dev/null; }
wait_streaming() { # $1 limit [s]
    for ((i = 0; i < $1; i++)); do
        [ "$(sql db-primary "SELECT state FROM pg_stat_replication WHERE application_name = 'db-replica'")" = streaming ] \
            && return 0
        sleep 1
    done
    return 1
}

# ------------------------------------------------------------------------------------------------
section "A. Usługi profili core i monitoring"
missing=""; waiting=0
for s in $(docker compose -f "$ROOT/docker-compose.yml" --profile core --profile monitoring config --services 2>/dev/null); do
    if running "$s"; then continue; fi
    case $s in
        gateway) [ -f "$ROOT/gateway/haproxy.cfg" ] || { skp "A1 $s" "brak gateway/haproxy.cfg (US-17)"; waiting=$((waiting + 1)); continue; } ;;
        app-primary|app-standby) [ -f "$ROOT/app/Dockerfile" ] || { skp "A1 $s" "brak app/ (US-10, US-11)"; waiting=$((waiting + 1)); continue; } ;;
    esac
    missing+=" $s"
done
[ -z "$missing" ] && ok "A1 działają wszystkie usługi core i monitoring, które mają już swoje pliki" \
    || bad "A1 nie działają:" "$missing"
for s in db-primary vpn-link backup-scheduler; do
    h=$(health "$s"); [ "$h" = healthy ] && ok "A2 $s healthy" || bad "A2 $s" "$h"
done
fatal=$( (docker logs "$(cn db-primary)" 2>&1; docker logs "$(cn db-replica)" 2>&1) | grep FATAL | grep -c ' 127\.0\.0\.1 ')
[ "$fatal" = 0 ] && ok "A3 healthcheck PostgreSQL nie zostawia w logach wpisów FATAL" || bad "A3 wpisy FATAL z 127.0.0.1" "$fatal"

CONTAINERS=$(docker ps --filter "label=com.docker.compose.project=$P" --format '{{.Names}}' | sort)

section "B. Etykiety, limity, porty, restart, sekrety (docker inspect)"
lab_bad=""; lim_bad=""; rp_bad=""; port_bad=""
for c in $CONTAINERS; do
    read -r lab site < <(docker inspect -f '{{index .Config.Labels "feniks.lab"}} {{index .Config.Labels "feniks.site"}}' "$c")
    [ "$lab" = true ] && [[ " edge dr global mgmt client " == *" $site "* ]] || lab_bad+=" $c"
    read -r mem cpu < <(docker inspect -f '{{.HostConfig.Memory}} {{.HostConfig.NanoCpus}}' "$c")
    [ "$mem" -gt 0 ] && [ "$cpu" -gt 0 ] || lim_bad+=" $c"
    rp=$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' "$c")
    [ "$rp" = no ] || [ -z "$rp" ] || rp_bad+=" $c($rp)"
    for hip in $(docker inspect -f '{{range $p,$b := .NetworkSettings.Ports}}{{range $b}}{{.HostIp}} {{end}}{{end}}' "$c"); do
        [ "$hip" = 127.0.0.1 ] || port_bad+=" $c($hip)"
    done
done
[ -z "$lab_bad" ] && ok "B1 każdy kontener ma feniks.lab=true i poprawne feniks.site" || bad "B1 etykiety" "$lab_bad"
[ -z "$lim_bad" ] && ok "B2 każdy kontener ma limit pamięci i CPU" || bad "B2 limity" "$lim_bad"
[ -z "$rp_bad" ]  && ok "B3 żaden kontener nie ma polityki restart" || bad "B3 restart" "$rp_bad"
[ -z "$port_bad" ] && ok "B4 porty opublikowane wyłącznie na 127.0.0.1" || bad "B4 porty" "$port_bad"
if [ -d "$SECRETS" ]; then
    leak=""
    # shellcheck disable=SC2086 # lista nazw kontenerów
    inspect_all=$(docker inspect $CONTAINERS)
    while IFS= read -r f; do
        # każdy wiersz osobno (api_key_hashes ma wiersz na klienta); puste wiersze i komentarze pomijamy,
        # bo pusty wzorzec grep -F pasuje do wszystkiego (fałszywy wyciek)
        while IFS= read -r v || [ -n "$v" ]; do
            v=${v%$'\r'}
            case $v in '' | '#'*) continue ;; esac
            [ ${#v} -ge 16 ] || continue
            if grep -qF -- "$v" <<<"$inspect_all"; then leak+=" $(basename "$f")"; break; fi
        done < "$f"
    done < <(find "$SECRETS" -maxdepth 1 -type f ! -name '*.json' ! -name '.*')
    [ -z "$leak" ] && ok "B5 żadna wartość sekretu nie występuje w docker inspect (zmienne, polecenia, etykiety)" \
        || bad "B5 wyciek sekretu" "$leak"
else
    skp "B5 wartości sekretów w docker inspect" "brak katalogu sekretów $SECRETS (FENIKS_SECRETS_DIR)"
fi

section "C. vpn-link — API sterujące (ADR-010)"
expect_ok   "C1 API Toxiproxy osiągalne z hosta (127.0.0.1:8475)" curl -sf "$API/version"
proxies=$(curl -sf "$API/proxies" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(" ".join(sorted("%s:%s->%s" % (k, v["listen"], v["upstream"]) for k, v in d.items())))')
[ "$proxies" = "dr-s3:10.207.5.10:18333->object-storage:8333 edge-pg:10.207.6.10:15432->db-primary:5432" ] \
    && ok "C2 proxy zgodne z F07/F08: $proxies" || bad "C2 proxy" "$proxies"
expect_fail "C3 API nieosiągalne z N05 (db-primary → 10.207.5.10:8474)"  tcp db-primary 10.207.5.10 8474
expect_fail "C4 API nieosiągalne z N05 (db-primary → 10.207.13.10:8474)" tcp db-primary 10.207.13.10 8474
expect_fail "C5 API nieosiągalne z N06 (db-replica → 10.207.6.10:8474)"  tcp db-replica 10.207.6.10 8474
expect_fail "C6 API nieosiągalne z N06 (db-replica → 10.207.13.10:8474)" tcp db-replica 10.207.13.10 8474
expect_fail "C7 proxy edge-pg nie nasłuchuje po stronie Edge (db-primary → 10.207.5.10:15432)" tcp db-primary 10.207.5.10 15432
expect_fail "C8 proxy dr-s3 nie nasłuchuje po stronie DR (db-replica → 10.207.6.10:18333)"    tcp db-replica 10.207.6.10 18333

section "D. F07 — replika → edge-db.vpn:15432 → db-primary"
expect_ok   "D1 TLS verify-full przez tunel (SAN edge-db.vpn)" tls_verify db-replica edge-db.vpn:15432 edge-db.vpn "-starttls postgres"
expect_fail "D2 kontrola negatywna: zła nazwa hosta odrzucona (verify_hostname zly.vpn)" \
    tls_verify db-replica edge-db.vpn:15432 zly.vpn "-starttls postgres"
expect_fail "D3 połączenie bez TLS odrzucone przez pg_hba (hostssl)" \
    docker exec "$(cn db-replica)" bash -c 'PGCONNECT_TIMEOUT=5 psql "host=edge-db.vpn port=15432 user=replicator dbname=postgres sslmode=disable" -c "select 1"'
# źródła połączeń sieciowych z logu (log_connections): loopback (healthcheck), adres tunelu
# 10.207.5.10 (F07) albo warstwa danych Edge N04 (app_rw, monitoring) — nic innego
src=$(docker logs "$(cn db-primary)" 2>&1 | grep -o 'connection received: host=[^ ]*' | sed 's/.*host=//' | sort -u \
      | grep -v -e '^127\.0\.0\.1$' -e '^\[local\]$' -e '^10\.207\.5\.10$' -e '^10\.207\.4\.[0-9]*$' | tr '\n' ' ')
[ -z "$src" ] && ok "D4 db-primary: połączenia sieciowe tylko z adresu tunelu 10.207.5.10 i z N04" \
    || bad "D4 nieoczekiwane źródła połączeń" "$src"

section "E. F08 — Edge → dr-s3.vpn:18333 → object-storage"
expect_ok "E1 TLS z weryfikacją certyfikatu S3 (SAN dr-s3.vpn)" tls_verify db-primary dr-s3.vpn:18333 dr-s3.vpn
code=$(docker exec "$(cn db-primary)" bash -c "printf 'GET / HTTP/1.1\r\nHost: dr-s3.vpn\r\nConnection: close\r\n\r\n' \
    | timeout 8 openssl s_client -quiet -connect dr-s3.vpn:18333 -servername dr-s3.vpn -verify_hostname dr-s3.vpn \
      -CAfile /run/feniks/ca.crt -verify_return_error 2>/dev/null | head -1" | tr -d '\r')
[[ "$code" == *" 403 "* ]] && ok "E2 brama S3 odpowiada 403 na żądanie bez podpisu ($code)" || bad "E2 S3 bez podpisu" "$code"

section "F. Izolacja stref (DNS i TCP)"
for h in db-replica object-storage prometheus grafana; do
    expect_fail "F1 db-primary nie rozwiązuje nazwy $h" dns db-primary "$h"
done
for h in db-primary prometheus grafana; do
    expect_fail "F2 db-replica nie rozwiązuje nazwy $h" dns db-replica "$h"
done
if running alloy; then
    expect_ok "F2b alloy widoczny z db-primary (wspólna N04 — jeden agent, ADR-012)" dns db-primary alloy
else
    skp "F2b alloy widoczny z db-primary" "alloy nie działa"
fi
expect_fail "F3 db-primary → db-replica (N06) :5432"     tcp db-primary "$(ip db-replica net-vpn-cloud)" 5432
expect_fail "F4 db-primary → db-replica (N08) :5432"     tcp db-primary "$(ip db-replica net-dr-data)" 5432
expect_fail "F5 db-primary → object-storage bez tunelu :8333" tcp db-primary "$(ip object-storage net-vpn-cloud)" 8333
expect_fail "F6 db-replica → db-primary (N04) :5432"     tcp db-replica "$(ip db-primary net-edge-data)" 5432
expect_fail "F7 db-replica → db-primary (N05) :5432"     tcp db-replica "$(ip db-primary net-vpn-edge)" 5432
expect_ok   "F8 kontrola pozytywna metody: db-primary → 127.0.0.1:5432" tcp db-primary 127.0.0.1 5432
expect_ok   "F9 kontrola pozytywna metody: db-replica → edge-db.vpn:15432" tcp db-replica edge-db.vpn 15432
# backup-scheduler (US-22): tylko N05 — S3 przez tunel; z bazą wyłącznie przez gniazdo uniksowe
for h in object-storage db-replica pg-exporter-edge; do
    expect_fail "F10 backup-scheduler nie rozwiązuje nazwy $h" dns backup-scheduler "$h"
done
expect_fail "F11 backup-scheduler → object-storage bez tunelu :8333" tcp backup-scheduler "$(ip object-storage net-vpn-cloud)" 8333
expect_fail "F12 backup-scheduler → db-primary (N04) :5432"        tcp backup-scheduler "$(ip db-primary net-edge-data)" 5432
expect_ok   "F13 kontrola pozytywna: backup-scheduler → dr-s3.vpn:18333 (F08)" tcp backup-scheduler dr-s3.vpn 18333
expect_ok   "F14 backup-scheduler łączy się z db-primary przez gniazdo uniksowe (peer, rola postgres)" \
    docker exec -u postgres "$(cn backup-scheduler)" psql -X -At -d postgres -c 'SELECT 1'

section "G. SeaweedFS — API wewnętrzne tylko na loopback (ADR-011, T-22)"
for port in 8888 9333 8080 18888 19333 18080; do
    expect_fail "G1 db-replica → object-storage:$port nieosiągalny" tcp db-replica object-storage "$port"
done
expect_ok "G2 kontrola pozytywna: db-replica → object-storage:8333 (brama S3)" tcp db-replica object-storage 8333
expect_ok "G3 filer działa na loopback w kontenerze (127.0.0.1:8888)" ncz object-storage 127.0.0.1 8888

section "H. Brak Internetu z sieci internal"
expect_fail "H1 db-primary → 1.1.1.1:443"            tcp db-primary 1.1.1.1 443
expect_fail "H2 db-replica → 1.1.1.1:443"            tcp db-replica 1.1.1.1 443
expect_fail "H3 object-storage → 1.1.1.1:443"        ncz object-storage 1.1.1.1 443
expect_fail "H4 db-primary: DNS example.com"         dns db-primary example.com
if running alloy; then
    expect_fail "H5 alloy (N04+N08+N10): DNS example.com" dns alloy example.com
else
    skp "H5 alloy bez Internetu" "alloy nie działa"
fi

section "I. Monitoring — Prometheus tylko z net-mgmt"
if running prometheus && running grafana; then
    expect_ok   "I1 grafana (N10) → prometheus:9090/-/ready" docker exec "$(cn grafana)" curl -sf --max-time 3 http://prometheus:9090/-/ready
    expect_fail "I2 db-primary → prometheus (IP N10) :9090"   tcp db-primary "$(ip prometheus net-mgmt)" 9090
    expect_fail "I3 db-replica → prometheus (IP N10) :9090"   tcp db-replica "$(ip prometheus net-mgmt)" 9090
    expect_ok   "I4 Grafana z hosta: 127.0.0.1:3000/api/health" curl -sf --max-time 3 http://127.0.0.1:3000/api/health
else
    skp "I1–I4" "profil monitoring nie działa"
fi

section "R. Replikacja przez tunel (US-20)"
repl=no
if [ "$(sql db-primary "SELECT count(*) FROM pg_roles WHERE rolname = 'replicator'")" != 1 ]; then
    skp "R1–R6" "brak roli replicator (US-29: db/init/10-roles.sh — wolumen bazy sprzed tej wersji? docker compose down -v)"
else
    repl=yes
    wait_streaming 60
    h=$(health db-replica); [ "$h" = healthy ] && ok "R1 db-replica healthy" || bad "R1 db-replica" "$h"
    row=$(sql db-primary "SELECT r.state, r.client_addr, s.ssl, s.version FROM pg_stat_replication r
                          JOIN pg_stat_ssl s USING (pid) WHERE r.application_name = 'db-replica'")
    [[ "$row" == "streaming|10.207.5.10|"* ]] && ok "R2 streaming, połączenie z adresu tunelu 10.207.5.10" || bad "R2 replikacja" "$row"
    [[ "$row" == *"|t|TLSv1."[23] ]] && ok "R3 połączenie replikacyjne szyfrowane (${row##*|})" || bad "R3 TLS replikacji" "$row"
    slot=$(sql db-primary "SELECT active FROM pg_replication_slots WHERE slot_name = 'dr_slot'")
    [ "$slot" = t ] && ok "R4 slot dr_slot aktywny" || bad "R4 slot dr_slot" "active='$slot'"
    [ "$(sql db-replica "SELECT pg_is_in_recovery()")" = t ] && ok "R5 db-replica w trybie standby (tylko odczyt)" \
        || bad "R5 db-replica nie jest w recovery"
    # zatwierdzona transakcja z przydzielonym xid zapisuje rekord WAL; potem pozycja końca WAL
    lsn=$(docker exec -u postgres "$(cn db-primary)" psql -X -At -d postgres \
        -c "SELECT txid_current()" -c "SELECT pg_current_wal_lsn()" | tail -1)
    applied=no
    for ((i = 0; i < 40; i++)); do
        [ "$(sql db-replica "SELECT pg_last_wal_replay_lsn() >= '$lsn'::pg_lsn")" = t ] && { applied=yes; break; }
        sleep 0.25
    done
    [ $applied = yes ] && ok "R6 WAL z bazy głównej odtworzony na replice (LSN $lsn, < 10 s)" || bad "R6 odtworzenie WAL" "LSN $lsn"
    rc=$(sql db-replica "SHOW restore_command")
    [[ "$rc" == "pgbackrest --stanza=feniks archive-get "* ]] && ok "R7 zapasowe źródło WAL repliki: restore_command = $rc" \
        || bad "R7 restore_command" "$rc"
fi

section "J. Sterowanie łączem WAN (podstawa US-38 i testów DR)"
b1=$(hs_ms); b2=$(hs_ms); b3=$(hs_ms); base=$(median3 "$b1" "$b2" "$b3")
curl -sf -X POST "$API/proxies/edge-pg/toxics" -H 'Content-Type: application/json' \
    -d '{"name":"check-env-lat","type":"latency","stream":"downstream","attributes":{"latency":300,"jitter":0}}' >/dev/null
l1=$(hs_ms); l2=$(hs_ms); l3=$(hs_ms); lat=$(median3 "$l1" "$l2" "$l3")
curl -sf -X DELETE "$API/proxies/edge-pg/toxics/check-env-lat" >/dev/null
a1=$(hs_ms); a2=$(hs_ms); a3=$(hs_ms); after=$(median3 "$a1" "$a2" "$a3")
[ $((lat - base)) -ge 250 ] && ok "J1 toksyna latency 300 ms działa: uzgadnianie TLS ${base} ms → ${lat} ms" || bad "J1 latency" "${base} → ${lat} ms"
[ $((after - base)) -lt 150 ] && ok "J2 po usunięciu toksyny czas wraca: ${after} ms" || bad "J2 powrót" "${after} ms"
proxy edge-pg '{"enabled":false}'
expect_fail "J3 wyłączony proxy edge-pg = przerwa łącza (S5, DR-04)" tcp db-replica edge-db.vpn 15432
proxy edge-pg '{"enabled":true}'
expect_ok   "J4 po włączeniu łącze wraca" tcp db-replica edge-db.vpn 15432
if [ $repl = yes ]; then
    if wait_streaming 30; then ok "J5 replikacja wraca do stanu streaming po przerwie łącza"; else bad "J5 replikacja po przerwie"; fi
fi

printf '\nWYNIK kontroli środowiska: %d PASS, %d FAIL, %d SKIP\n' "$pass" "$fail" "$skip"
[ "$fail" -eq 0 ]
