#!/usr/bin/env bash
# INT-02 (dokument 09; NFR-07): odtworzenie środowiska na czystej maszynie — świeży klon repozytorium,
# make init, make up, make seed i test INT-01 (tests/infra/check-e2e.sh) w ≤ 15 min, z pobraniem obrazów.
#
# Użycie (z katalogu repozytorium):
#   tests/infra/int-02.sh                 na tej maszynie; wymagania hosta: dokument 12, rozdziały 1–2
#   tests/infra/int-02.sh --kontener      w jednorazowym kontenerze z własnym, pustym Dockerem (docker:dind):
#                                         nie dotyka obrazów, kontenerów ani wolumenów tej maszyny
# Opcje: --zostaw         nie usuwaj środowiska po teście (np. żeby przejść dalej do pokazu)
#        --zrodlo ADRES   skąd klonować (domyślnie: to repozytorium, bieżący commit)
#        --dowody KATALOG gdzie zapisać wynik (domyślnie evidence/INT-02/<czas UTC>)
#        --platforma linux/amd64  obrazy na inny procesor, przez emulację Dockera; czas nie jest wtedy miarą NFR-07,
#                                 a Grafana dostaje wyższy limit pamięci (emulacja zużywa jej więcej)
#
# Wynik: report.json (czasy etapów, maszyna, wersje, czy obrazy były już pobrane), przebieg.txt (pełne
# wyjście poleceń), SHA256SUMS. Nazwy maszyny i użytkownika nie zapisujemy — repozytorium jest publiczne.
# Kod wyjścia: 0 — zaliczony; 1 — niezaliczony; 2 — nie można uruchomić (nic nie zmieniono).
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd -P)
DIND=docker:29.10.2-dind@sha256:2e5afaf0dca61bfd7da2939d4d446772b9fdcd2f9da0d18a4613d4a454dfb30c
NAZWA=feniks-int02
LIMIT_S=900
KONTENER=nie; ZOSTAW=nie; ZRODLO=$ROOT; OUT=""; PLATFORMA=""

die() { printf 'INT-02: %s\n' "$*" >&2; exit 2; }
while [ $# -gt 0 ]; do
    case $1 in
        --kontener) KONTENER=tak ;;
        --zostaw) ZOSTAW=tak ;;
        --zrodlo) ZRODLO=${2:?}; shift ;;
        --dowody) OUT=${2:?}; shift ;;
        --platforma) PLATFORMA=${2:?}; shift ;;
        *) sed -n '5,14p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2 ;;
    esac
    shift
done
[ -n "$OUT" ] || OUT=$ROOT/evidence/INT-02/$(date -u +%Y-%m-%dT%H-%M-%SZ)
docker info >/dev/null 2>&1 || die "Docker nie działa — uruchom Docker Desktop albo usługę docker"
COMMIT=$(git -C "$ROOT" rev-parse HEAD)

# ------------------------------------------------------------------ tryb: czysta maszyna w kontenerze
if [ "$KONTENER" = tak ]; then
    docker container inspect "$NAZWA" >/dev/null 2>&1 && die "kontener $NAZWA już istnieje — usuń: docker rm -fv $NAZWA"
    mkdir -p "$OUT"
    # Kontener jest uprzywilejowany, więc znika zawsze: po teście, po błędzie przygotowania i po Ctrl+C
    posprzataj() { trap '' INT TERM HUP; [ "$ZOSTAW" = tak ] || docker rm -fv "$NAZWA" >/dev/null 2>&1; }
    trap posprzataj EXIT; trap 'exit 130' INT TERM HUP
    docker run -d --privileged --name "$NAZWA" --label feniks.int02=true -e DOCKER_TLS_CERTDIR= \
        -v "$ROOT:/zrodlo:ro" "$DIND" >/dev/null || die "nie udało się uruchomić $DIND"
    for _ in $(seq 60); do docker exec "$NAZWA" docker info >/dev/null 2>&1 && break; sleep 1; done
    # to, co dokument 12 wymienia jako oprogramowanie hosta — przygotowanie maszyny, poza pomiarem;
    # coreutils i perl-utils (shasum), bo skrypty zakładają narzędzia z Ubuntu albo macOS, a nie busybox
    docker exec "$NAZWA" apk add --no-cache -q bash make python3 openssl curl jq git coreutils perl-utils \
        || die "instalacja narzędzi w kontenerze nie powiodła się"
    docker exec "$NAZWA" git config --global --add safe.directory '*'
    docker exec "$NAZWA" bash /zrodlo/tests/infra/int-02.sh --zrodlo /zrodlo --dowody /dowody \
        $([ "$ZOSTAW" = tak ] && echo --zostaw) ${PLATFORMA:+--platforma "$PLATFORMA"}
    rc=$?
    docker cp -q "$NAZWA:/dowody/." "$OUT/" 2>/dev/null || true
    [ "$ZOSTAW" = nie ] \
        || echo "Środowisko działa w kontenerze $NAZWA (docker exec -it $NAZWA bash); usunięcie: docker rm -fv $NAZWA"
    echo "Dowody: $OUT"
    exit "$rc"
fi

# ------------------------------------------------------------------ pomiar
for t in git make python3 openssl curl jq; do command -v "$t" >/dev/null || die "brak $t (dokument 12, rozdział 2)"; done
[ -z "$(docker ps -aq --filter label=com.docker.compose.project=feniks)" ] \
    || die "istnieje już środowisko feniks — usuń je (docker compose --profile '*' down -v) albo użyj --kontener"
# make down zostawia wolumeny: test wystartowałby na starych danych, a na końcu by je usunął
[ -z "$(docker volume ls -q --filter label=com.docker.compose.project=feniks)" ] \
    || die "są wolumeny z danymi środowiska feniks, a ten test je na końcu usuwa — użyj --kontener albo, jeśli dane są" \
           "niepotrzebne, usuń je sam: docker compose --profile '*' down -v"
mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd -P); LOG=$OUT/przebieg.txt; : > "$LOG"
PRACA=$(mktemp -d "${TMPDIR:-/tmp}/feniks-int02.XXXXXX")
now() { python3 -c 'import time; print(f"{time.time():.1f}")'; }
diff_s() { python3 -c "print(f'{$2 - $1:.1f}')"; }
ETAPY=""; BLAD=""
etap() { # $1 nazwa, reszta — polecenie
    local n=$1 a b; shift
    [ -z "$BLAD" ] || return 0
    printf '\n===== %s: %s\n' "$n" "$*" >> "$LOG"
    a=$(now); "$@" >> "$LOG" 2>&1 || BLAD=$n; b=$(now)
    ETAPY+="${ETAPY:+,}\"$n\":$(diff_s "$a" "$b")"
    printf 'INT-02: %-13s %6s s  %s\n' "$n" "$(diff_s "$a" "$b")" "$([ -z "$BLAD" ] && echo ok || echo BŁĄD)"
    [ -z "$BLAD" ] || tail -n 5 "$LOG" | sed 's/^/    /'       # przyczyna od razu na ekranie, całość w przebieg.txt
}
T0=$(now)
etap klon git clone -q "$ZRODLO" "$PRACA/feniks"
cd "$PRACA/feniks" || die "klonowanie nie powiodło się: $ZRODLO"
git -c advice.detachedHead=false checkout -q "$COMMIT" 2>/dev/null || COMMIT=$(git rev-parse HEAD)
unset COMPOSE_FILE COMPOSE_PROFILES FENIKS_SECRETS_DIR COMPOSE_PROJECT_NAME DOCKER_DEFAULT_PLATFORM
EMULACJA=nie
if [ -n "$PLATFORMA" ]; then
    export DOCKER_DEFAULT_PLATFORM=$PLATFORMA
    case $(uname -m) in x86_64 | amd64) WLASNA=linux/amd64 ;; *) WLASNA=linux/arm64 ;; esac
    if [ "$PLATFORMA" != "$WLASNA" ]; then
        # emulator trzyma przetłumaczony kod w pamięci kontenera: Grafana potrzebuje 770–930 MiB zamiast ok. 320
        EMULACJA=tak
        echo 'services: { grafana: { deploy: { resources: { limits: { memory: 1G } } } } }' > docker-compose.override.yml
    fi
fi
# shellcheck disable=SC2207 # nazwy obrazów bez spacji; bez mapfile, bo macOS ma bash 3.2
OBRAZY=($(docker compose --profile core --profile monitoring config --images 2>/dev/null | sort -u))
byly=0; for o in "${OBRAZY[@]}"; do docker image inspect "$o" >/dev/null 2>&1 && byly=$((byly + 1)); done
uslugi() { # działają wszystkie usługi profili core i monitoring: po make up (D-06) i jeszcze raz na końcu (D-19)
    local brak u id
    brak=$(comm -23 <(docker compose --profile core --profile monitoring config --services | sort) \
                    <(docker compose --profile '*' ps --services --status running | sort) | tr '\n' ' ')
    [ -n "$brak" ] || { echo "działają wszystkie usługi profili core i monitoring"; return 0; }
    echo "nie działają usługi: $brak"
    for u in $brak; do
        id=$(docker compose --profile '*' ps -aq "$u")
        [ -z "$id" ] || docker inspect -f \
            "$u: {{.State.Status}}, kod wyjścia {{.State.ExitCode}}, zabity z braku pamięci: {{.State.OOMKilled}}" "$id"
    done
    return 1
}
etap init make init
etap up make up
etap uslugi uslugi
etap seed make seed
etap INT-01 tests/infra/check-e2e.sh
etap uslugi-koniec uslugi
RAZEM=$(diff_s "$T0" "$(now)")
INT01=$(grep '^WYNIK INT-01' "$LOG" | tail -1)

if [ "$(uname -s)" = Darwin ]; then
    CPU=$(sysctl -n machdep.cpu.brand_string); RAM=$(($(sysctl -n hw.memsize) / 1000000000))
else
    CPU=$(sed -n 's/^model name[^:]*: //p' /proc/cpuinfo 2>/dev/null | head -1); RAM=$(($(sed -n 's/^MemTotal: *\([0-9]*\).*/\1/p' /proc/meminfo) / 1000000))
fi
[ -f /.dockerenv ] && SRODOWISKO="kontener docker:dind (pusty Docker)" || SRODOWISKO="host"
OUT=$OUT COMMIT=$COMMIT ETAPY="{$ETAPY}" RAZEM=$RAZEM BLAD=$BLAD INT01=$INT01 CPU=$CPU RAM=$RAM BYLY=$byly \
WSZYSTKIE=${#OBRAZY[@]} LIMIT_S=$LIMIT_S SRODOWISKO=$SRODOWISKO UNAME="$(uname -srm)" \
PLATFORMA=${PLATFORMA:-natywna} EMULACJA=$EMULACJA \
DOCKER="$(docker version -f '{{.Server.Version}}')" COMPOSE="$(docker compose version --short)" \
DCPU="$(docker info -f '{{.NCPU}}')" DMEM="$(docker info -f '{{.MemTotal}}')" python3 - <<'PY'
import datetime, json, os, pathlib
e = os.environ
razem, limit = float(e["RAZEM"]), int(e["LIMIT_S"])
czysta = int(e["BYLY"]) == 0
ok = not e["BLAD"] and razem <= limit
rep = {
    "test": "INT-02", "wymaganie": "NFR-07: środowisko na czystej maszynie w ≤ 15 min, z pobraniem obrazów",
    "koniec": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    "commit": e["COMMIT"], "srodowisko": e["SRODOWISKO"],
    "maszyna": {"system": e["UNAME"], "procesor": e["CPU"] or "nieznany", "ram_gb": int(e["RAM"]),
                "docker": e["DOCKER"], "compose": e["COMPOSE"], "docker_cpu": int(e["DCPU"]),
                "docker_ram_gb": round(int(e["DMEM"]) / 1e9, 1)},
    "platforma_obrazow": e["PLATFORMA"],
    "obrazy_juz_pobrane": f"{e['BYLY']}/{e['WSZYSTKIE']}", "czysta_maszyna": czysta,
    "etapy_s": json.loads(e["ETAPY"]), "razem_s": razem, "limit_s": limit,
    "int_01": e["INT01"], "etap_z_bledem": e["BLAD"] or None,
    "wynik": "zaliczony" if ok else "niezaliczony",
}
uwagi = []
if ok and not czysta:
    uwagi.append("część obrazów była już na maszynie — czas nie obejmuje ich pobrania")
if e["EMULACJA"] == "tak":
    uwagi.append(f"obrazy {e['PLATFORMA']} działały przez emulację — czas nie jest miarą NFR-07, "
                 "a Grafana miała limit pamięci 1 GiB zamiast 512 MiB")
if uwagi:
    rep["uwaga"] = "; ".join(uwagi)
pathlib.Path(e["OUT"], "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2) + "\n")
print(f"INT-02: {rep['wynik']} — {razem:.0f} s z {limit} s, obrazy pobrane wcześniej: {rep['obrazy_juz_pobrane']}; {rep['int_01']}")
PY
if [ "$ZOSTAW" = tak ]; then
    echo "Środowisko zostaje w $PRACA/feniks"
else
    docker compose --profile '*' down -v --remove-orphans >> "$LOG" 2>&1; cd "$ROOT" && rm -rf "$PRACA"
fi
# sumy na końcu: do przebieg.txt trafia jeszcze usunięcie środowiska
(cd "$OUT" && { shasum -a 256 report.json przebieg.txt 2>/dev/null || sha256sum report.json przebieg.txt; } > SHA256SUMS)
echo "Dowody: $OUT"
[ -z "$BLAD" ] && python3 -c "import sys; sys.exit(float('$RAZEM') > $LIMIT_S)"
