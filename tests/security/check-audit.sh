#!/usr/bin/env bash
# Próba negatywna przeglądu konfiguracji (US-33): czy scripts/config_review.py naprawdę wykrywa odstępstwa.
# Wprowadza w laboratorium celowe błędy (uprawnienia bazy, obcy kontener z sekretem i otwartym portem,
# wyłączony ślad zmian, konto w Grafanie …), uruchamia przegląd i sprawdza, że każdy dostał wynik NIEZGODNE.
# Potem wszystko cofa (także po Ctrl+C) i sprawdza, że przegląd znów nie ma niezgodności.
#
# Tylko laboratorium FENIKS z danymi syntetycznymi. Użycie: tests/security/check-audit.sh [katalog dowodów]
# Kod wyjścia: 0 — wszystkie błędy wykryte i cofnięte; 1 — przegląd coś przeoczył albo środowisko nie wróciło.
set -uo pipefail
cd "$(dirname "$0")/../.."
P=${COMPOSE_PROJECT_NAME:-feniks}
S=${FENIKS_SECRETS_DIR:-./secrets}
OUT=${1:-$(mktemp -d)}
OBCY=$P-obcy-1
GRAFANA=http://127.0.0.1:3000/api
mkdir -p "$OUT"

sql() { docker compose exec -T -u postgres db-primary psql -XAtq -v ON_ERROR_STOP=1 -d "${2:-orders}" -c "$1"; }
grafana() { # $1 metoda, $2 ścieżka, $3 treść; hasło przez stdin, żeby nie trafiło do listy procesów
    printf 'user = "admin:%s"\n' "$(cat "$S/grafana_admin_password")" |
        curl -s -K - -X "$1" -H 'content-type: application/json' ${3:+-d "$3"} "$GRAFANA$2"
}
cofnij() {
    trap - EXIT INT TERM
    sql "revoke delete on orders from app_rw; revoke select on orders from dr_operator;
         alter role monitoring nocreatedb; alter table customers drop column if exists email"
    sql "revoke execute on function pg_promote(boolean, integer) from monitoring" postgres
    sql "alter system reset log_statement" postgres; sql "select pg_reload_conf()" postgres > /dev/null
    docker rm -f "$OBCY" > /dev/null 2>&1
    chmod 700 "$S"
    local id
    id=$(grafana GET '/users/lookup?loginOrEmail=obcy' | jq -r '.id // empty')
    [ -z "$id" ] || grafana DELETE "/admin/users/$id" > /dev/null
}
curl -s -o /dev/null --retry 30 --retry-delay 1 --retry-all-errors --fail "$GRAFANA/health" || { echo "Grafana nie odpowiada" >&2; exit 1; }
trap cofnij EXIT; trap 'exit 130' INT TERM

sql "grant delete on orders to app_rw; grant select on orders to dr_operator;
     alter role monitoring createdb; alter table customers add column email text" || exit 1
sql "grant execute on function pg_promote(boolean, integer) to monitoring" postgres
sql "alter system set log_statement = 'none'" postgres; sql "select pg_reload_conf()" postgres > /dev/null
HASLO=$(cat "$S/app_rw_password") docker run -d --privileged --user 0 --name "$OBCY" \
    --label com.docker.compose.project="$P" --label com.docker.compose.service=obcy \
    --network "${P}_net-client" -p 0.0.0.0:9999:80 -e HASLO \
    -v "$(cd "$S" && pwd -P)/breakglass_key:/run/secrets/breakglass_key:ro" --entrypoint sh \
    feniks/postgres-pgbackrest:18.7 -c 'cat /run/secrets/breakglass_key; echo
      exec perl -MIO::Socket::INET -e "\$s = IO::Socket::INET->new(LocalPort => 80, Listen => 5) or die; sleep 900"' \
    > /dev/null || exit 1
chmod 755 "$S"
grafana POST /admin/users '{"name":"obcy","login":"obcy","password":"laboratorium-obcy"}' > /dev/null

python3 scripts/config_review.py --out "$OUT/z-bledami" > "$OUT/z-bledami.txt"
rc=0
while IFS= read -r k; do
    w=$(jq -r --arg k "$k" '[.wyniki[] | select(.kontrola | startswith($k)) | .wynik] | first // "brak kontroli"' "$OUT/z-bledami/wyniki.json")
    if [ "$w" = NIEZGODNE ]; then echo "WYKRYTE      $k"; else echo "PRZEOCZONE   $k ($w)"; rc=1; fi
done <<'K'
żaden kontener nie jest uprzywilejowany
porty na hoście
porty niedostępne z sieci lokalnej
limit pamięci i CPU
procesy główne bez uprawnień roota
z sieci klienta dostępna jest tylko brama
każdy kontener dostaje tylko swoje sekrety
klucz CA, break-glass
wartości sekretów nie widać w docker inspect
wartości sekretów i skrótów kluczy nie ma w logach
katalog sekretów 0700
role mają tylko potrzebne atrybuty
app_rw: SELECT, INSERT, UPDATE
app_rw nie usunie danych
monitoring, dr_operator i replicator nie czytają
promocję repliki może wykonać
TLS, sumy kontrolne stron, archiwizacja i log zmian
zmiana danych zostawia ślad
Grafana: bez dostępu anonimowego
schemat nie przechowuje danych osobowych
K
cofnij
python3 scripts/config_review.py --out "$OUT/po-cofnieciu" > "$OUT/po-cofnieciu.txt" || rc=1
tail -1 "$OUT/po-cofnieciu.txt"
[ "$rc" -eq 0 ] && echo "WYNIK próby negatywnej: wszystkie błędy wykryte, środowisko przywrócone" || echo "WYNIK próby negatywnej: BŁĄD"
exit "$rc"
