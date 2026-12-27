#!/usr/bin/env bash
# Testy bezpieczeństwa Must na działającym środowisku (US-32; dokument 09, rozdział 6 — SEC):
#   SEC-01 uwierzytelnianie API i blokada ścieżek wewnętrznych na bramie
#   SEC-02 klucz zapisu pgbr-writer-edge nie zniszczy kopii (Object Lock, wersjonowanie)
#   SEC-03 aplikacje nie sięgają magazynu kopii, tunelu ani bazy drugiego ośrodka
#   SEC-04 ochrona replikacji (nieuprawniony kontener, bez TLS, zła nazwa w certyfikacie)
#   SEC-10 poufność kopii (obiekty w S3 nieczytelne bez hasła szyfrowania)
#   SEC-12 izolacja API wewnętrznych magazynu kopii (T-22) z sieci net-vpn-cloud i net-dr-vault
# SEC-06 (gitleaks) — pytest tests/security; SEC-09 (brak split-brain) — w każdym przebiegu DR-01
# (scripts/dr_test.py). Każda kontrola negatywna ma kontrolę pozytywną tej samej metody.
#
# Użycie (po make up i make seed; na hoście docker, curl, jq):  make test-sec
#   albo: tests/security/check-sec.sh [katalog-na-dowody]
# Skrypt tworzy w buckecie obiekt testowy sec-tests/SEC-02-<czas>.txt (pod Object Lock zostaje 7 dni);
# kopii pgBackRest nie zmienia. Kod wyjścia 0 = brak FAIL.
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
P=${COMPOSE_PROJECT_NAME:-feniks}
SECRETS=${FENIKS_SECRETS_DIR:-$ROOT/secrets}
case $SECRETS in /*) ;; *) SECRETS=$ROOT/$SECRETS ;; esac
GW=https://localhost:8443
CA=$SECRETS/pki/ca.crt
BUCKET=feniks-pgbackrest
AWS_IMAGE=amazon/aws-cli:2.42.1@sha256:b0102d2269f87d8531d931c1a59e248101ace586886e6c077058d94c1c37b846
DB_IMAGE=feniks/postgres-pgbackrest:18.7
OUT=${1:-}
[ -n "$OUT" ] && { mkdir -p "$OUT" && OUT=$(cd "$OUT" && pwd); }

pass=0; fail=0; skip=0
ok()   { printf 'PASS  %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf 'FAIL  %s%s\n' "$1" "${2:+ — $2}"; fail=$((fail + 1)); }
skp()  { printf 'SKIP  %s — %s\n' "$1" "$2"; skip=$((skip + 1)); }
note() { printf '      %s\n' "$@"; }
section() { printf '\n== %s\n' "$1"; }
expect_ok()   { local d=$1; shift; if "$@" >/dev/null 2>&1; then ok "$d"; else bad "$d"; fi; }
expect_fail() { local d=$1; shift; if "$@" >/dev/null 2>&1; then bad "$d" "operacja się udała"; else ok "$d"; fi; }
odmowa() { # $1 opis, $2 wzorzec komunikatu, dalej polecenie — ma się nie udać i to z tego właśnie powodu
    local d=$1 wzor=$2 w; shift 2
    if w=$("$@" 2>&1); then bad "$d" "operacja się udała"
    elif grep -qE "$wzor" <<<"$w"; then ok "$d"
    else bad "$d" "inny powód: $(tr '\n' ' ' <<<"$w" | tail -c 200)"; fi
}
cn()  { echo "$P-$1-1"; }
ip()  { docker inspect -f "{{(index .NetworkSettings.Networks \"${P}_$2\").IPAddress}}" "$(cn "$1")"; }
tcp_from_app() { # $1 usługa, dalej cele host:port — wypisuje te, z którymi aplikacja się połączyła
    docker exec -i "$(cn "$1")" python - "${@:2}" <<'PY'
import socket, sys
for cel in sys.argv[1:]:
    host, port = cel.rsplit(":", 1)
    try:
        socket.create_connection((host, int(port)), 2).close()
    except OSError:
        continue
    print(cel)
PY
}
tcp_from_net() { # $1 sieć, $2 host, $3 port — jednorazowy kontener z bash w danej sieci
    docker run --rm --network "${P}_$1" --entrypoint bash "$DB_IMAGE" -c "timeout 3 bash -c 'exec 3<>/dev/tcp/$2/$3'"
}
code() { curl -s -o /dev/null -w '%{http_code}' --cacert "$CA" "$@"; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
( umask 077
  for prof in reader:pgbr_reader writer:pgbr_writer_edge breakglass:breakglass; do
      name=${prof%%:*}; f=${prof#*:}
      printf '[%s]\naws_access_key_id = %s\naws_secret_access_key = %s\n' \
          "$name" "$(cat "$SECRETS/${f}_key")" "$(cat "$SECRETS/${f}_secret")"
  done ) > "$tmp/credentials"
aws_() { # $1 profil, reszta — argumenty aws; strefa kopii N09, HTTPS z weryfikacją CA
    local profile=$1; shift
    docker run --rm --network "${P}_net-dr-vault" \
        -v "$tmp/credentials:/aws/credentials:ro" -v "$CA:/aws/ca.crt:ro" -v "$tmp:/out" \
        -e AWS_SHARED_CREDENTIALS_FILE=/aws/credentials -e AWS_CA_BUNDLE=/aws/ca.crt \
        -e AWS_DEFAULT_REGION=us-east-1 -e AWS_ENDPOINT_URL=https://object-storage:8333 \
        -e AWS_MAX_ATTEMPTS=1 -e AWS_PAGER= \
        "$AWS_IMAGE" --profile "$profile" --output json "$@"
}

# ------------------------------------------------------------------------------------------------
section "SEC-01. Uwierzytelnianie API i ścieżki wewnętrzne (SR-02, SR-03)"
c=$(code -X POST "$GW/api/v1/orders" -H 'Content-Type: application/json' -d '{}')
[ "$c" = 401 ] && ok "SEC-01a POST /api/v1/orders bez klucza → 401" || bad "SEC-01a bez klucza" "$c"
c=$(code -H "X-API-Key: $(openssl rand -hex 32)" "$GW/api/v1/orders?limit=1")
[ "$c" = 401 ] && ok "SEC-01b losowy klucz → 401" || bad "SEC-01b zły klucz" "$c"
( umask 077; printf 'X-API-Key: %s\n' "$(cat "$SECRETS/api_key_loadgen")" > "$tmp/klucz" )   # nie w argumentach curl
c=$(code -H "@$tmp/klucz" "$GW/api/v1/orders?limit=1")
[ "$c" = 200 ] && ok "SEC-01c kontrola pozytywna: klucz loadgen → 200" || bad "SEC-01c poprawny klucz" "$c"
for path in /metrics /docs /lab/status /redoc; do
    c=$(code "$GW$path")
    [ "$c" = 404 ] && ok "SEC-01d $path przez bramę → 404 (zablokowane)" || bad "SEC-01d $path" "$c"
done
c=$(code "$GW/health/ready")
[ "$c" = 200 ] && ok "SEC-01e kontrola pozytywna: /health/ready przez bramę → 200" || bad "SEC-01e" "$c"
c=$(curl -s -o /dev/null -w '%{http_code}' "$GW/health/ready" 2>/dev/null)
[ "$c" = 000 ] && ok "SEC-01f bez lokalnego CA klient odrzuca certyfikat bramy (TLS weryfikowany)" || bad "SEC-01f" "$c"
skp "SEC-01g klucz orders:read na POST → 403" "wymuszanie zakresów to US-60 (Should, ADR-012)"

# ------------------------------------------------------------------------------------------------
section "SEC-02. Klucz zapisu nie zniszczy kopii (SR-04, SR-05)"
key="sec-tests/SEC-02-$(date -u +%Y%m%dT%H%M%SZ).txt"
echo "wersja 1" > "$tmp/v1.txt"; echo "wersja 2" > "$tmp/v2.txt"
v1=$(aws_ writer s3api put-object --bucket $BUCKET --key "$key" --body /out/v1.txt 2>&1 | jq -r '.VersionId // empty')
[ -n "$v1" ] && ok "SEC-02a pgbr-writer-edge zapisuje obiekt (wersja $v1)" || bad "SEC-02a zapis kluczem writer"
aws_ writer s3api put-object --bucket $BUCKET --key "$key" --body /out/v2.txt >/dev/null 2>&1
n=$(aws_ reader s3api list-object-versions --bucket $BUCKET --prefix "$key" 2>/dev/null | jq '[.Versions[]?] | length')
[ "${n:-0}" -ge 2 ] && ok "SEC-02b nadpisanie tworzy nową wersję — poprzednia dostępna ($n wersje)" || bad "SEC-02b wersje" "$n"
out=$(aws_ writer s3api delete-object --bucket $BUCKET --key "$key" --version-id "$v1" 2>&1)
if [[ "$out" == *AccessDenied* || "$out" == *"Object Lock"* || "$out" == *"WORM"* || "$out" == *"locked"* ]]; then
    ok "SEC-02c usunięcie wersji kluczem writer → odmowa"
else
    bad "SEC-02c usunięcie wersji" "$(echo "$out" | head -c 200)"
fi
aws_ writer s3api delete-object --bucket $BUCKET --key "$key" >/dev/null 2>&1
vers=$(aws_ reader s3api list-object-versions --bucket $BUCKET --prefix "$key" 2>/dev/null)
nv=$(echo "$vers" | jq '[.Versions[]?] | length'); nm=$(echo "$vers" | jq '[.DeleteMarkers[]?] | length')
[ "${nv:-0}" -ge 2 ] && [ "${nm:-0}" -ge 1 ] && ok "SEC-02d usunięcie bez wersji → tylko znacznik usunięcia ($nv wersje zostają)" \
    || bad "SEC-02d znacznik usunięcia" "wersje $nv, znaczniki $nm"
man=$(aws_ reader s3api list-objects-v2 --bucket $BUCKET --prefix feniks/backup/feniks/ \
      --query "Contents[?ends_with(Key, 'backup.manifest')].Key | [0]" 2>/dev/null | jq -r .)
if [ -n "$man" ] && [ "$man" != null ]; then
    vid=$(aws_ reader s3api list-object-versions --bucket $BUCKET --prefix "$man" 2>/dev/null | jq -r '.Versions[0].VersionId')
    out=$(aws_ writer s3api delete-object --bucket $BUCKET --key "$man" --version-id "$vid" 2>&1)
    if [[ "$out" == *AccessDenied* || "$out" == *"Object Lock"* || "$out" == *"WORM"* || "$out" == *"locked"* ]]; then
        ok "SEC-02e wersja manifestu kopii pgBackRest ($man) — usunięcie kluczem writer → odmowa"
    else
        bad "SEC-02e usunięcie wersji kopii" "$(echo "$out" | head -c 200)"
    fi
    out=$(aws_ reader s3api delete-object --bucket $BUCKET --key "$key" 2>&1)
    [[ "$out" == *AccessDenied* ]] && ok "SEC-02f kontrola: klucz pgbr-reader nie usuwa nawet bez wersji" \
        || bad "SEC-02f reader usuwa" "$(echo "$out" | head -c 200)"
else
    skp "SEC-02e usunięcie wersji kopii" "brak kopii w repozytorium (poczekaj na pierwszą kopię pełną)"
fi
note "odtwarzalność kopii po tych próbach: make verify (RB-05)"

# ------------------------------------------------------------------------------------------------
section "SEC-03. Aplikacje nie sięgają kopii, tunelu ani bazy drugiego ośrodka (SR-04, SR-09)"
s3a=$(ip object-storage net-vpn-cloud); s3b=$(ip object-storage net-dr-vault)
wan1=$(ip vpn-link net-vpn-edge); wan2=$(ip vpn-link net-vpn-cloud)
while read -r app baza obca siec; do
    db=$(ip "$obca" "$siec")
    if [ -z "$s3a" ] || [ -z "$s3b" ] || [ -z "$wan1" ] || [ -z "$wan2" ] || [ -z "$db" ]; then
        bad "SEC-03 $app" "brak adresu któregoś z celów"; continue
    fi
    # po adresie IP i po nazwie: sama nieznana nazwa nie dowodzi, że nie ma drogi w sieci
    cele=("$s3a:8333" "$s3b:8333" "$s3a:18333" "$wan1:18333" "$wan2:15432" "$db:5432"
          object-storage:8333 dr-s3.vpn:18333 edge-db.vpn:15432 "$obca:5432")
    if w=$(tcp_from_app "$app" "${cele[@]}" 2>&1) && [ -z "$w" ]; then
        ok "SEC-03 $app: magazyn kopii, tunel i $obca nieosiągalne (${#cele[@]} prób)"
    else
        bad "SEC-03 $app" "$w"
    fi
    [ "$(tcp_from_app "$app" "$baza:5432")" = "$baza:5432" ] \
        && ok "SEC-03 kontrola pozytywna: $app łączy się ze swoją bazą $baza" || bad "SEC-03 kontrola pozytywna $app"
done <<'CELE'
app-primary db-primary db-replica net-dr-data
app-standby db-replica db-primary net-edge-data
CELE

section "SEC-04. Ochrona replikacji (SR-01, SR-03)"
( umask 077; printf '*:*:*:replicator:%s\n' "$(cat "$SECRETS/replicator_password")" > "$tmp/pgpass" )
repl_from_net() { # $1 sieć, $2 host, $3 port, $4 sslmode — połączenie replikacyjne z jednorazowego kontenera
    docker run --rm --network "${P}_$1" -v "$tmp/pgpass:/tmp/pgpass:ro" -v "$CA:/tmp/ca.crt:ro" \
        --entrypoint bash "$DB_IMAGE" -c "cp /tmp/pgpass /tmp/p && chmod 600 /tmp/p && PGPASSFILE=/tmp/p PGCONNECT_TIMEOUT=5 \
        psql 'host=$2 port=$3 user=replicator replication=true sslmode=$4 sslrootcert=/tmp/ca.crt' -XAtc IDENTIFY_SYSTEM"
}
odmowa "SEC-04a replikacja z nieuprawnionego kontenera w net-edge-data (poprawne hasło, TLS) → odrzucona przez pg_hba" \
    'no pg_hba.conf entry for replication connection' repl_from_net net-edge-data db-primary 5432 verify-full
odmowa "SEC-04b replikacja bez TLS przez tunel (sslmode=disable) → odrzucona (tylko hostssl)" \
    'no pg_hba.conf entry for replication connection.*no encryption' docker exec "$(cn db-replica)" bash -c 'PGPASSFILE=/run/feniks/replicator.pgpass PGCONNECT_TIMEOUT=5 \
        psql "host=edge-db.vpn port=15432 user=replicator replication=true sslmode=disable" -XAtc IDENTIFY_SYSTEM'
vip=$(ip vpn-link net-vpn-cloud)
odmowa "SEC-04c verify-full z nazwą spoza certyfikatu (adres $vip zamiast edge-db.vpn) → odrzucona" \
    'does not match host name' docker exec "$(cn db-replica)" bash -c "PGPASSFILE=/run/feniks/replicator.pgpass PGCONNECT_TIMEOUT=5 \
        psql 'host=$vip port=15432 user=replicator replication=true sslmode=verify-full sslrootcert=/run/feniks/ca.crt' -XAtc IDENTIFY_SYSTEM"
expect_ok "SEC-04d kontrola pozytywna: replikacja z db-replica przez tunel, verify-full (edge-db.vpn)" \
    docker exec "$(cn db-replica)" bash -c 'PGPASSFILE=/run/feniks/replicator.pgpass PGCONNECT_TIMEOUT=5 \
        psql "host=edge-db.vpn port=15432 user=replicator replication=true sslmode=verify-full sslrootcert=/run/feniks/ca.crt" -XAtc IDENTIFY_SYSTEM'

# ------------------------------------------------------------------------------------------------
section "SEC-10. Poufność kopii (SR-06)"
if [ -n "$man" ] && [ "$man" != null ]; then
    aws_ reader s3api get-object --bucket $BUCKET --key "$man" /out/manifest >/dev/null 2>&1
    head8=$(head -c 8 "$tmp/manifest" 2>/dev/null); plain=$(grep -a -c -e '\[backup\]' -e '\[db\]' "$tmp/manifest" 2>/dev/null)
    [ "$head8" = Salted__ ] && [ "${plain:-1}" = 0 ] \
        && ok "SEC-10a manifest kopii pobrany kluczem pgbr-reader: koperta szyfru Salted__, bez jawnego tekstu" \
        || bad "SEC-10a szyfrowanie manifestu" "nagłówek '$head8', jawne sekcje: $plain"
    wal=$(aws_ reader s3api list-objects-v2 --bucket $BUCKET --prefix feniks/archive/feniks/ \
          --query "Contents[?!ends_with(Key, '.info') && !ends_with(Key, '.copy')].Key | [0]" 2>/dev/null | jq -r .)
    aws_ reader s3api get-object --bucket $BUCKET --key "$wal" /out/wal >/dev/null 2>&1
    [ "$(head -c 8 "$tmp/wal" 2>/dev/null)" = Salted__ ] && ok "SEC-10b segment WAL w archiwum zaszyfrowany ($wal)" \
        || bad "SEC-10b szyfrowanie WAL" "$wal"
    n=$(docker exec -u postgres "$(cn backup-scheduler)" pgbackrest --stanza=feniks repo-get "${man#feniks/}" 2>/dev/null | grep -c '^\[backup\]')
    [ "${n:-0}" -ge 1 ] && ok "SEC-10c kontrola: pgbackrest z hasłem odszyfrowuje ten sam manifest" || bad "SEC-10c odszyfrowanie" "$n"
    # to samo polecenie z właściwym hasłem musi działać — inaczej odmowa mogłaby mieć każdy inny powód
    if docker exec -u postgres "$(cn db-replica)" pgbackrest --stanza=feniks repo-get backup/feniks/backup.info 2>/dev/null \
            | grep -q '^\[backup:current\]'; then
        odmowa "SEC-10d z błędnym hasłem szyfrowania repozytorium nie da się odczytać (błąd kryptograficzny [095])" \
            'ERROR: \[095\]' docker exec -u postgres -e PGBACKREST_REPO1_CIPHER_PASS=zle-haslo "$(cn db-replica)" \
            pgbackrest --stanza=feniks repo-get backup/feniks/backup.info
    else
        bad "SEC-10d błędne hasło szyfrowania" "z właściwym hasłem odczyt też się nie udaje"
    fi
else
    skp "SEC-10" "brak kopii w repozytorium"
fi

# ------------------------------------------------------------------------------------------------
section "SEC-12. Izolacja API wewnętrznych magazynu kopii (SR-05, SR-09; T-22, ADR-011)"
for net in net-vpn-cloud net-dr-vault; do
    for port in 8888 9333 8080 18888 19333; do
        expect_fail "SEC-12a z $net: object-storage:$port nieosiągalny" tcp_from_net "$net" object-storage "$port"
    done
    expect_ok "SEC-12b kontrola pozytywna z $net: object-storage:8333 (S3) osiągalny" tcp_from_net "$net" object-storage 8333
done
# zwykłe HTTP na port S3: serwer TLS odpowiada wyłącznie „400 … HTTP request to an HTTPS server” (bez obsługi S3)
resp=$(docker run --rm --network "${P}_net-dr-vault" --entrypoint bash "$DB_IMAGE" -c \
    "exec 3<>/dev/tcp/object-storage/8333; printf 'GET /$BUCKET HTTP/1.1\r\nHost: object-storage\r\nConnection: close\r\n\r\n' >&3; timeout 3 cat <&3" 2>/dev/null | tr -d '\0\r' | head -c 400)
if [ -z "$resp" ] || [[ "$resp" == *"HTTP request to an HTTPS server"* ]]; then
    ok "SEC-12c zwykłe HTTP na 8333 odrzucone przez warstwę TLS (${resp:+400, }bez obsługi S3) — S3 wyłącznie przez HTTPS"
else
    bad "SEC-12c zwykłe HTTP na 8333" "$(echo "$resp" | head -1)"
fi

# ------------------------------------------------------------------------------------------------
printf '\nWYNIK testów SEC: %d PASS, %d FAIL, %d SKIP\n' "$pass" "$fail" "$skip"
[ "$fail" -eq 0 ]
