#!/usr/bin/env bash
# Runtime API bramy (US-17; przepływ F16 — gniazdo uniksowe, dostęp przez docker compose exec):
#   scripts/gateway.sh state                       stan serwerów edge i dr w backendzie be_orders
#   scripts/gateway.sh maint|drain|ready edge|dr   zmiana stanu serwera i zapis pliku stanu
# Stan MAINT trafia do pliku stanu /var/lib/haproxy/server-state (wolumen gateway-state), więc
# odgrodzony Edge nie wróci do ruchu ani po restarcie, ani po przeładowaniu bramy (ADR-006,
# dokument 06, rozdział 7). Skrypt failover RB-01 (US-26) użyje tych samych poleceń.
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROFILES=${COMPOSE_PROFILES:-core,monitoring}

SOCK=/var/lib/haproxy/admin.sock
STATE=/var/lib/haproxy/server-state

api() { printf '%s\n' "$1" | docker compose exec -T gateway socat -t5 stdio "UNIX-CONNECT:$SOCK"; }
usage() { sed -n '2,3p' "$0" | sed 's/^# *//' >&2; exit 2; }

show_state() {
    api "show stat be_orders 4 -1" | awk -F, '
        NR == 1 { sub(/^# /, ""); for (i = 1; i <= NF; i++) h[$i] = i; next }
        NF > 1  { printf "%-6s %-7s %-12s %-18s %s\n", $h["svname"], $h["status"], $h["check_status"],
                         $h["addr"], ($h["bck"] == 1 ? "zapasowy" : "główny") }'
}

case ${1:-} in
    state)
        printf '%-6s %-7s %-12s %-18s %s\n' serwer stan health-check adres rola
        show_state
        ;;
    maint | drain | ready)
        [[ ${2:-} =~ ^(edge|dr)$ ]] || usage
        out=$(api "set server be_orders/$2 state $1")
        [ -z "$out" ] || { echo "runtime API: $out" >&2; exit 1; }
        docker compose exec -T gateway sh -c \
            "echo 'show servers state' | socat -t5 stdio UNIX-CONNECT:$SOCK > $STATE.new && mv $STATE.new $STATE"
        echo "serwer $2: $1 (zapisano plik stanu bramy)"
        show_state
        ;;
    *) usage ;;
esac
