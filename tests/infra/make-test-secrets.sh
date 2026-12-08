#!/usr/bin/env bash
# Testowe sekrety i certyfikaty dla docker-compose.yml — do testów infrastruktury na żywym
# środowisku, dopóki nie ma `make init` (US-30) i docelowego PKI (US-16). Tylko laboratorium.
#
# Tworzy pliki z sekcji `secrets:` w docker-compose.yml oraz:
#   breakglass_key, breakglass_secret — tożsamość S3 z uprawnieniem Admin (tests/infra/lab/bootstrap.sh)
#   ca-private/ca.key                 — prywatny klucz CA; Compose go nie montuje (docs/05, rozdział 6)
# Hasła i klucze są losowe (openssl rand), certyfikaty ECDSA P-256 ważne 30 dni (poc/common/pki.sh).
#
# Użycie: tests/infra/make-test-secrets.sh <katalog>
#   katalog musi leżeć poza repozytorium albo być ignorowany przez Git (np. ./secrets);
#   niepusty katalog nadpisze tylko wtedy, gdy utworzył go wcześniej ten skrypt.
# Potem: FENIKS_SECRETS_DIR=<katalog> COMPOSE_PROFILES=core,monitoring docker compose up -d
set -euo pipefail

[ $# -eq 1 ] || { echo "użycie: $0 <katalog>" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd)
IMAGE=feniks/postgres-pgbackrest:18.7
MARKER=.feniks-test-secrets

die() { echo "BŁĄD: $*" >&2; exit 1; }

umask 077
mkdir -p "$1"
OUT=$(cd "$1" && pwd)
case "$OUT" in
    "$REPO") die "katalog sekretów nie może być katalogiem repozytorium" ;;
    "$REPO"/*)
        git -C "$REPO" check-ignore -q "${OUT#"$REPO"/}/probe" \
            || die "$OUT jest w repozytorium i nie jest ignorowany przez Git (.gitignore: secrets/)" ;;
esac
if [ -n "$(ls -A "$OUT")" ] && [ ! -f "$OUT/$MARKER" ]; then
    die "$OUT nie jest pusty i nie utworzył go ten skrypt — nie nadpisuję"
fi
find "$OUT" -mindepth 1 -delete

chmod 0700 "$OUT"
mkdir -p "$OUT/pki" "$OUT/ca-private"
echo "testowe sekrety FENIKS (tests/infra/make-test-secrets.sh) — tylko laboratorium" > "$OUT/$MARKER"

# openssl w kontenerze (wersja 3.x niezależnie od systemu hosta)
docker image inspect "$IMAGE" >/dev/null 2>&1 \
    || docker compose -f "$REPO/docker-compose.yml" build db-primary >/dev/null
docker run --rm --user "$(id -u):$(id -g)" \
    -v "$OUT/ca-private:/pki" -v "$REPO/poc/common/pki.sh:/pki.sh:ro" \
    --entrypoint bash "$IMAGE" /pki.sh /pki \
    gateway=gateway,localhost \
    app-primary=app-primary \
    app-standby=app-standby \
    db-primary=db-primary,edge-db.vpn \
    db-replica=db-replica \
    object-storage=object-storage,dr-s3.vpn >/dev/null

for f in "$OUT"/ca-private/*.crt "$OUT"/ca-private/*.key; do
    [ "$(basename "$f")" = ca.key ] && continue
    mv "$f" "$OUT/pki/"
done
rm -f "$OUT"/ca-private/*.srl
chmod 0644 "$OUT"/pki/*.crt
chmod 0600 "$OUT"/pki/*.key

rnd() { openssl rand -hex "$1"; }          # $1 bajtów → 2·$1 znaków szesnastkowych
put() { printf '%s' "$2" > "$OUT/$1"; }    # bez znaku nowej linii na końcu

for s in postgres_password app_rw_password replicator_password monitoring_password \
         dr_operator_password grafana_admin_password repo_cipher_pass; do
    put "$s" "$(rnd 24)"
done

# S3 (docs/05, rozdział 2): break-glass, zapis z Edge, odczyt w DR — jak w PoC-2
BG_K=$(rnd 10); BG_S=$(rnd 20)
W_K=$(rnd 10);  W_S=$(rnd 20)
R_K=$(rnd 10);  R_S=$(rnd 20)
put breakglass_key "$BG_K";        put breakglass_secret "$BG_S"
put pgbr_writer_edge_key "$W_K";   put pgbr_writer_edge_secret "$W_S"
put pgbr_reader_key "$R_K";        put pgbr_reader_secret "$R_S"
cat > "$OUT/s3_identities.json" <<EOF
{
  "identities": [
    {"name": "breakglass", "credentials": [{"accessKey": "$BG_K", "secretKey": "$BG_S"}],
     "actions": ["Admin", "Read", "Write", "List", "Tagging"]},
    {"name": "pgbr-writer-edge", "credentials": [{"accessKey": "$W_K", "secretKey": "$W_S"}],
     "actions": ["Read:feniks-pgbackrest", "Write:feniks-pgbackrest", "List:feniks-pgbackrest"]},
    {"name": "pgbr-reader", "credentials": [{"accessKey": "$R_K", "secretKey": "$R_S"}],
     "actions": ["Read:feniks-pgbackrest", "List:feniks-pgbackrest"]}
  ]
}
EOF

echo "testowe sekrety: $OUT"
find "$OUT" -type f ! -name "$MARKER" | sed "s|^$OUT/|  |" | sort
