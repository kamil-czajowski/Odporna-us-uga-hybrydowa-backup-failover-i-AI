#!/usr/bin/env bash
# Świeży komplet testowych sekretów i certyfikatów dla docker-compose.yml — do testów infrastruktury
# na żywym środowisku. Pliki tworzy docelowy generator scripts/init-secrets.sh (US-16, US-30; ten sam,
# który wywołuje `make init`); ten skrypt dokłada tylko zasadę „zawsze od nowa”: czyści katalog, który
# sam wcześniej utworzył (plik .feniks-test-secrets), i generuje wszystko ponownie. Nowe sekrety
# wymagają nowych wolumenów (`docker compose down -v`) — hasła ról zapisuje baza przy inicjalizacji.
#
# Użycie: tests/infra/make-test-secrets.sh <katalog>
#   katalog musi leżeć poza repozytorium albo być ignorowany przez Git (np. ./secrets);
#   niepusty katalog nadpisze tylko wtedy, gdy utworzył go wcześniej ten skrypt.
# Potem: FENIKS_SECRETS_DIR=<katalog> COMPOSE_PROFILES=core,monitoring docker compose up -d
set -euo pipefail

[ $# -eq 1 ] || { echo "użycie: $0 <katalog>" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd -P)
MARKER=.feniks-test-secrets

die() { echo "BŁĄD: $*" >&2; exit 1; }

umask 077
new_dir=no
[ -d "$1" ] || new_dir=yes
mkdir -p "$1"
OUT=$(cd "$1" && pwd -P)
refuse() {
    if [ "$new_dir" = yes ]; then rmdir "$OUT" 2>/dev/null || true; fi
    die "$1"
}
case "$OUT" in
    "$REPO") refuse "katalog sekretów nie może być katalogiem repozytorium" ;;
    "$REPO"/*)
        git -C "$REPO" check-ignore -q "${OUT#"$REPO"/}/probe" \
            || refuse "$OUT jest w repozytorium i nie jest ignorowany przez Git (.gitignore: secrets/)" ;;
esac
if [ -n "$(ls -A "$OUT")" ] && [ ! -f "$OUT/$MARKER" ]; then
    die "$OUT nie jest pusty i nie utworzył go ten skrypt — nie nadpisuję"
fi
find "$OUT" -mindepth 1 -delete

echo "testowe sekrety FENIKS (tests/infra/make-test-secrets.sh) — tylko laboratorium" > "$OUT/$MARKER"
"$REPO/scripts/init-secrets.sh" "$OUT" >/dev/null

echo "testowe sekrety: $OUT"
find "$OUT" -type f ! -name "$MARKER" | sed "s|^$OUT/|  |" | sort
