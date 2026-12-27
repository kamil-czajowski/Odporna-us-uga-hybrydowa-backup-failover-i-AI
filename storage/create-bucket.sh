#!/usr/bin/env bash
# Bucket repozytorium pgBackRest w magazynie kopii (US-21) — to polecenie wywołuje `make up`, gdy
# object-storage już działa.
#
# Bucket (repo1-s3-bucket z db/config/pgbackrest-edge.conf) powstaje z Object Lock — S3 włącza przy tym
# wersjonowanie — i z domyślną retencją GOVERNANCE 7 dni (dokument 05, rozdział 5; dokument 06).
# Skrypt używa tożsamości break-glass: w SeaweedFS 4.54 tylko akcja Admin pozwala założyć bucket
# oraz odczytać i ustawić konfigurację Object Lock (klucze pgBackRest dostają AccessDenied).
#
# Skrypt można uruchamiać wielokrotnie:
#   - brak bucketu — zakłada go i ustawia domyślną retencję;
#   - Object Lock bez domyślnej retencji (np. przerwane pierwsze uruchomienie) — ustawia retencję;
#   - po ustawieniu retencji nadaje ją (GOVERNANCE, teraz + 7 dni) wersjom obiektów zapisanym
#     wcześniej: backup-scheduler ponawia stanza-create co 10 s i może zapisać pliki stanzy między
#     założeniem bucketu a ustawieniem retencji, a wersję bez retencji klucz zapisu może usunąć;
#   - ustawienia inne niż docelowe (brak Object Lock, wersjonowanie inne niż Enabled, inny tryb lub
#     okres retencji) — błąd, bez zmian w buckecie: zmianę zostawiamy człowiekowi z break-glass.
#
# Użycie: storage/create-bucket.sh [--sprawdz]
#   --sprawdz  tylko porównuje ustawienia i niczego nie zmienia (przegląd konfiguracji, make audit): brak bucketu
#              albo domyślnej retencji to wtedy błąd, a nie powód do naprawy
# Zmienne:
#   FENIKS_SECRETS_DIR    katalog sekretów jak dla Compose (domyślnie secrets w repozytorium):
#                         breakglass_key, breakglass_secret i pki/ca.crt ze scripts/init-secrets.sh;
#   COMPOSE_PROJECT_NAME  projekt Compose (domyślnie feniks) — aws-cli działa w sieci
#                         <projekt>_net-dr-vault (strefa kopii N09) i łączy się z object-storage:8333;
#   FENIKS_S3_NETWORK     inna sieć dla kontenera aws-cli, np. container:<kontener> w testach;
#   FENIKS_S3_WAIT        ile sekund czekać, aż brama S3 odpowie (domyślnie 120).
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd -P)
AWS_IMAGE=amazon/aws-cli:2.42.1@sha256:b0102d2269f87d8531d931c1a59e248101ace586886e6c077058d94c1c37b846
ENDPOINT=https://object-storage:8333
LOCK_MODE=GOVERNANCE
LOCK_DAYS=7

log() { printf 'create-bucket: %s\n' "$*"; }
die() { printf 'create-bucket: BŁĄD: %s\n' "$*" >&2; exit 1; }

TYLKO_SPRAWDZ=nie
case ${1:-} in
    '') ;;
    --sprawdz) TYLKO_SPRAWDZ=tak ;;
    *) die "nieznana opcja $1 (użycie: storage/create-bucket.sh [--sprawdz])" ;;
esac

BUCKET=$(sed -n 's/^repo1-s3-bucket=//p' "$REPO/db/config/pgbackrest-edge.conf")
[ -n "$BUCKET" ] || die "brak repo1-s3-bucket w db/config/pgbackrest-edge.conf"
SECRETS=${FENIKS_SECRETS_DIR:-secrets}
case $SECRETS in /*) ;; *) SECRETS=$REPO/$SECRETS ;; esac   # względna — od repozytorium, jak w Compose
for f in breakglass_key breakglass_secret pki/ca.crt; do
    [ -s "$SECRETS/$f" ] || die "brak $SECRETS/$f — najpierw scripts/init-secrets.sh (make init)"
done
SECRETS=$(cd "$SECRETS" && pwd -P)
NET=${FENIKS_S3_NETWORK:-${COMPOSE_PROJECT_NAME:-feniks}_net-dr-vault}
case $NET in
    container:*) ;;
    *) docker network inspect "$NET" >/dev/null 2>&1 || die "brak sieci $NET — czy środowisko działa (make up)?" ;;
esac

# Poświadczenie w pliku w katalogu sekretów (0700) — nie w argumentach ani w zmiennych środowiskowych
# kontenera; katalog roboczy znika po zakończeniu skryptu.
TMP=$(mktemp -d "$SECRETS/.create-bucket.XXXXXX")
trap 'rm -rf "$TMP"' EXIT
( umask 077
  printf '[default]\naws_access_key_id = %s\naws_secret_access_key = %s\n' \
      "$(cat "$SECRETS/breakglass_key")" "$(cat "$SECRETS/breakglass_secret")" > "$TMP/credentials" )

aws_() { # aws-cli w jednorazowym kontenerze: wyłącznie HTTPS bramy S3 z weryfikacją lokalnego CA
    docker run --rm --network "$NET" \
        -v "$TMP/credentials:/aws/credentials:ro" -v "$SECRETS/pki/ca.crt:/aws/ca.crt:ro" \
        -e AWS_SHARED_CREDENTIALS_FILE=/aws/credentials -e AWS_CA_BUNDLE=/aws/ca.crt \
        -e AWS_DEFAULT_REGION=us-east-1 -e AWS_ENDPOINT_URL="$ENDPOINT" \
        -e AWS_MAX_ATTEMPTS=1 -e AWS_PAGER= \
        "$AWS_IMAGE" "$@" </dev/null
}
lock_conf() { # → „Enabled GOVERNANCE 7 None” (ObjectLockEnabled, tryb, dni, lata; None — brak)
    aws_ s3api get-object-lock-configuration --bucket "$BUCKET" --output text --query \
        'ObjectLockConfiguration.[ObjectLockEnabled,Rule.DefaultRetention.Mode,Rule.DefaultRetention.Days,Rule.DefaultRetention.Years]' \
        2>"$TMP/err"
}

# ------------------------------------------------------------------ brama S3
deadline=$((SECONDS + ${FENIKS_S3_WAIT:-120}))
until aws_ s3api list-buckets >/dev/null 2>"$TMP/err"; do
    if [ "$SECONDS" -ge "$deadline" ]; then
        cat "$TMP/err" >&2
        die "brama S3 ($ENDPOINT, sieć $NET) nie odpowiada"
    fi
    sleep 2
done

# ------------------------------------------------------------------ bucket z Object Lock
if aws_ s3api head-bucket --bucket "$BUCKET" >/dev/null 2>"$TMP/err"; then
    log "bucket $BUCKET istnieje — sprawdzam ustawienia"
elif grep -q '(404)' "$TMP/err"; then
    [ "$TYLKO_SPRAWDZ" = nie ] || die "brak bucketu $BUCKET"
    aws_ s3api create-bucket --bucket "$BUCKET" --object-lock-enabled-for-bucket >/dev/null
    log "utworzono bucket $BUCKET z Object Lock"
else
    cat "$TMP/err" >&2
    die "nie udało się sprawdzić bucketu $BUCKET"
fi

if ! conf=$(lock_conf); then
    if grep -q ObjectLockConfigurationNotFound "$TMP/err"; then
        die "bucket $BUCKET nie ma Object Lock — skrypt nie zmienia istniejącego bucketu;" \
            "decyzja i zmiana: Security (break-glass), dokument 05, rozdział 2"
    fi
    cat "$TMP/err" >&2
    die "nie udało się odczytać konfiguracji Object Lock bucketu $BUCKET"
fi
read -r enabled mode days years <<<"$conf"
[ "$enabled" = Enabled ] || die "bucket $BUCKET: Object Lock = $enabled (oczekiwano Enabled)"

rule_set=no
if [ "$mode" = None ] && [ "$days" = None ] && [ "$years" = None ]; then
    [ "$TYLKO_SPRAWDZ" = nie ] || die "bucket $BUCKET ma Object Lock bez domyślnej retencji — nowe kopie nie są chronione"
    aws_ s3api put-object-lock-configuration --bucket "$BUCKET" --object-lock-configuration \
        "{\"ObjectLockEnabled\":\"Enabled\",\"Rule\":{\"DefaultRetention\":{\"Mode\":\"$LOCK_MODE\",\"Days\":$LOCK_DAYS}}}"
    rule_set=yes
    conf=$(lock_conf) || { cat "$TMP/err" >&2; die "nie udało się odczytać konfiguracji Object Lock"; }
    read -r enabled mode days years <<<"$conf"
    log "ustawiono domyślną retencję $LOCK_MODE $LOCK_DAYS dni"
fi
[ "$mode $days $years" = "$LOCK_MODE $LOCK_DAYS None" ] \
    || die "bucket $BUCKET: domyślna retencja $mode, dni $days, lata $years — oczekiwano $LOCK_MODE $LOCK_DAYS dni;" \
           "bez zmian (decyzja: Security)"

versioning=$(aws_ s3api get-bucket-versioning --bucket "$BUCKET" --query Status --output text)
[ "$versioning" = Enabled ] || die "bucket $BUCKET: wersjonowanie $versioning (oczekiwano Enabled)"

# ------------------------------------------------------------------ wersje sprzed ustawienia retencji
if [ "$rule_set" = yes ]; then
    aws_ s3api list-object-versions --bucket "$BUCKET" --output text \
        --query 'Versions[].[Key,VersionId]' > "$TMP/versions"
    # Termin liczony po pobraniu listy: każda wersja z listy powstała wcześniej, więc nowy termin
    # tylko wydłuża retencję tych, które już ją mają (skrócenie wymagałoby obejścia blokady).
    retain_until=$(date -u -d "+$LOCK_DAYS days" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null \
        || date -u -v+"$LOCK_DAYS"d +%Y-%m-%dT%H:%M:%SZ)
    n=0
    while IFS=$'\t' read -r key version; do
        if [ -z "$key" ] || [ "$key" = None ]; then continue; fi
        aws_ s3api put-object-retention --bucket "$BUCKET" --key "$key" --version-id "$version" \
            --retention "{\"Mode\":\"$LOCK_MODE\",\"RetainUntilDate\":\"$retain_until\"}"
        n=$((n + 1))
    done < "$TMP/versions"
    if [ "$n" -gt 0 ]; then
        log "retencja $LOCK_MODE do $retain_until dla $n wersji zapisanych przed ustawieniem reguły"
    fi
fi
log "bucket $BUCKET: wersjonowanie $versioning, Object Lock $mode $days dni"
