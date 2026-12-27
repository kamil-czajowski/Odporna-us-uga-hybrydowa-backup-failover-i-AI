#!/usr/bin/env bash
# Kampania przebiegów laboratoryjnych dla zbioru danych AI (US-39; dokument 08, rozdział 3.3).
#
# Każdy przebieg startuje na świeżym rdzeniu (core) z nakładką chaos/compose.s1.yml — S1 kończy się
# awarią bazy Edge, więc przed kolejnym przebiegiem usuwamy kontenery i wolumeny ośrodków. Usługi
# monitoringu (Prometheus, Alloy, exportery DR, Grafana) działają przez całą kampanię, więc historia
# metryk zostaje w Prometheusie; eksport okien przebiegów robi `python3 -m feniks_ai export` (ai/).
#
# Użycie (z katalogu głównego repozytorium, po `make init`):
#   ai/lab/campaign.sh "S1 S1 S7 S1 …" [katalog_przebiegów]
# Parametry przebiegów (zmienne środowiskowe):
#   PRZED_S (900)  — ruch normalny przed odcięciem łącza w S1: co najmniej okno cech 15 min, inaczej
#                     okna przed awarią mają niepełną historię (przy 300 s model uczył się artefaktu)
#   DEGR_MIN, DEGR_MAX (300, 720) — czas od odcięcia łącza do awarii (skrócone względem 5–20 min,
#                     żeby zmieścić kampanię w jednym dniu; zapisane w logu wstrzyknięć)
#   ARCHIVE_TIMEOUT_S — archive_timeout bazy Edge na czas kampanii (domyślnie bez zmiany: 60 s z konfiguracji).
#                     Przy 60 s PostgreSQL co minutę zamyka segment WAL (16 MiB), więc baza staje najpóźniej ok. 9 min
#                     po odcięciu łącza, niezależnie od planu. Gdy DEGR_MIN > 540, skrypt sam ustawia DEGR_MAX —
#                     inaczej dłuższej degradacji nie da się uzyskać
#   PO_S (120)     — obserwacja po awarii
#   S7_CZAS_S (900) — czas przebiegu z samymi zdarzeniami niegroźnymi
#   SEED0 (1000)   — ziarno pierwszego przebiegu; kolejne: SEED0 + numer
# Skrypt działa tylko w laboratorium: chaos/chaos.py sprawdza etykiety feniks.lab=true.
set -euo pipefail

SCEN=${1:?użycie: ai/lab/campaign.sh \"S1 S7 …\" [katalog]}
RUNS=${2:-ai/lab/runs}
PRZED_S=${PRZED_S:-900}
DEGR_MIN=${DEGR_MIN:-300}
DEGR_MAX=${DEGR_MAX:-720}
PO_S=${PO_S:-120}
ARCHIVE_TIMEOUT_S=${ARCHIVE_TIMEOUT_S:-}
if [ -z "$ARCHIVE_TIMEOUT_S" ] && [ "$DEGR_MIN" -gt 540 ]; then ARCHIVE_TIMEOUT_S=$DEGR_MAX; fi
S7_CZAS_S=${S7_CZAS_S:-900}
SEED0=${SEED0:-1000}

export COMPOSE_FILE=docker-compose.yml:chaos/compose.s1.yml
export COMPOSE_PROJECT_NAME=feniks
PROFILES_RUN=${COMPOSE_PROFILES:-core,monitoring}
export FENIKS_OPERATOR=${FENIKS_OPERATOR:-"AI/Monitoring (kampania US-39)"}

# Usługi i wolumeny ośrodków odtwarzane przed każdym przebiegiem (node-exporter-edge montuje tmpfs WAL).
SITE_SERVICES="gateway app-primary app-standby db-primary db-replica backup-scheduler object-storage vpn-link node-exporter-edge"
# edge-wal-kopia: WAL poprzedniego klastra zapisany przy jego zatrzymaniu — zostawiony, blokuje initdb (D-10).
SITE_VOLUMES="edge-pgdata edge-pgsocket edge-wal edge-wal-kopia dr-pgdata s3-data gateway-state"

log() { printf '[kampania %s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }

reset_sites() {
    log "odtwarzam ośrodki (świeże wolumeny, nakładka S1)"
    # shellcheck disable=SC2086
    docker compose rm -sf $SITE_SERVICES >/dev/null 2>&1 || true
    for v in $SITE_VOLUMES; do docker volume rm -f "${COMPOSE_PROJECT_NAME}_$v" >/dev/null 2>&1 || true; done
    COMPOSE_PROFILES=$PROFILES_RUN make up >/dev/null
    if [ -n "$ARCHIVE_TIMEOUT_S" ]; then
        docker compose exec -T -u postgres db-primary psql -X -q -v ON_ERROR_STOP=1 -d postgres \
            -c "ALTER SYSTEM SET archive_timeout = '${ARCHIVE_TIMEOUT_S}s'" -c "SELECT pg_reload_conf()" >/dev/null </dev/null
        log "archive_timeout bazy Edge: $(docker compose exec -T -u postgres db-primary psql -X -At -d postgres -c 'SHOW archive_timeout' </dev/null)"
    fi
    log "środowisko gotowe"
}

mkdir -p "$RUNS"
n=0
for s in $SCEN; do
    n=$((n + 1)); seed=$((SEED0 + n))
    reset_sites
    case $s in
        S1) log "przebieg $n: S1, ziarno $seed"
            python3 chaos/chaos.py S1 --seed "$seed" --katalog "$RUNS" --cicho \
                --przed-s "$PRZED_S" --degradacja-s "$DEGR_MIN" "$DEGR_MAX" --po-awarii-s "$PO_S" || log "S1 zakończony kodem $?" ;;
        S7) log "przebieg $n: S7, ziarno $seed"
            python3 chaos/chaos.py S7 --seed "$seed" --katalog "$RUNS" --cicho --czas-s "$S7_CZAS_S" || log "S7 zakończony kodem $?" ;;
        *) log "nieznany scenariusz $s — pomijam" ;;
    esac
done
log "koniec kampanii: $n przebiegów w $RUNS"
