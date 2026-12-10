#!/usr/bin/env bash
# Kontrole kopii pgBackRest na działającym środowisku (US-22) i zapasowego źródła WAL repliki
# (restore_command = archive-get, US-20): usługa backup-scheduler i harmonogram, archiwizacja WAL,
# kopie pełna i różnicowa, szyfrowanie repozytorium, retencja pod Object Lock, nadrabianie repliki
# z archiwum przy przerwie łącza replikacyjnego oraz brak sekretów w logach. Każda kontrola
# pozytywna ma kontrolę, która pokazuje, że metoda potrafi wykryć błąd.
#
# Użycie (z katalogu głównego repozytorium, po `docker compose up` i tests/infra/lab/bootstrap.sh;
# na hoście: docker, curl, jq):
#   FENIKS_SECRETS_DIR=<katalog> tests/infra/check-backup.sh [katalog-na-dowody]
# Kod wyjścia 0 = brak FAIL. Z podanym katalogiem zapisuje tam surowe wyniki: pgbackrest info,
# wyjście kopii (z expire), wersje obiektów wygasłej kopii w S3 i logi kontenerów.
#
# Skrypt zmienia stan laboratorium: robi kilka kopii pełnych (retencja usuwa najstarsze z widoku
# repozytorium) i na ok. minutę wyłącza proxy edge-pg łącza vpn-link (sekcja G). Nie uruchamiaj
# go w trakcie testów DR ani pomiarów.
set -uo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
P=${COMPOSE_PROJECT_NAME:-feniks}
SECRETS=${FENIKS_SECRETS_DIR:-$ROOT/secrets}
API=http://127.0.0.1:8475
BUCKET=feniks-pgbackrest
STANZA_PREFIX=feniks/backup/feniks
AWS_IMAGE=amazon/aws-cli:2.42.1@sha256:b0102d2269f87d8531d931c1a59e248101ace586886e6c077058d94c1c37b846
OUT=${1:-}
[ -n "$OUT" ] && { mkdir -p "$OUT" && OUT=$(cd "$OUT" && pwd); }

pass=0; fail=0; skip=0
ok()   { printf 'PASS  %s\n' "$1"; pass=$((pass + 1)); }
bad()  { printf 'FAIL  %s%s\n' "$1" "${2:+ — $2}"; fail=$((fail + 1)); }
skp()  { printf 'SKIP  %s — %s\n' "$1" "$2"; skip=$((skip + 1)); }
note() { printf '      %s\n' "$@"; }
section() { printf '\n== %s\n' "$1"; }
save() { [ -n "$OUT" ] && cat > "$OUT/$1" || cat >/dev/null; }   # stdin → plik dowodu

cn()  { echo "$P-$1-1"; }
health() { docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}brak{{end}}' "$(cn "$1")" 2>/dev/null; }
sql() { docker exec -u postgres "$(cn "$1")" psql -X -At -d postgres -c "$2" 2>/dev/null; }
pgbr() { local c=$1; shift; docker exec -u postgres "$(cn "$c")" pgbackrest --stanza=feniks "$@"; }
info() { pgbr backup-scheduler --output=json info 2>/dev/null | jq -r "$1"; }
fulls() { info '[.[0].backup[] | select(.type == "full") | .label] | join(" ")'; }
has_backup() { [[ " $(info '[.[0].backup[].label] | join(" ")') " == *" $1 "* ]]; }
backup() { docker exec "$(cn backup-scheduler)" backup.sh "$1" 2>&1; }   # skrypt sam przechodzi na postgres
proxy() { curl -sf -X PATCH "$API/proxies/$1" -H 'Content-Type: application/json' -d "$2" >/dev/null; }
wait_archived() { # $1 segment, $2 limit [s] → czas [s] na stdout; kod 0, gdy zarchiwizowany
    local t0=$SECONDS
    for ((i = 0; i < $2 * 2; i++)); do
        if [ "$(sql db-primary "SELECT coalesce(last_archived_wal >= '$1', false) FROM pg_stat_archiver")" = t ]; then
            echo $((SECONDS - t0)); return 0
        fi
        sleep 0.5
    done
    echo $((SECONDS - t0)); return 1
}
wait_replay() { # $1 LSN, $2 limit [s] → czas [s]; kod 0, gdy replika odtworzyła WAL do LSN
    local t0=$SECONDS
    for ((i = 0; i < $2 * 2; i++)); do
        if [ "$(sql db-replica "SELECT pg_last_wal_replay_lsn() >= '$1'::pg_lsn")" = t ]; then
            echo $((SECONDS - t0)); return 0
        fi
        sleep 0.5
    done
    echo $((SECONDS - t0)); return 1
}
wait_streaming() { # $1 limit [s]
    for ((i = 0; i < $1; i++)); do
        [ "$(sql db-primary "SELECT state FROM pg_stat_replication WHERE application_name = 'db-replica'")" = streaming ] \
            && return 0
        sleep 1
    done
    return 1
}
switch_wal() { # zapis z przydzielonym xid i przełączenie segmentu → nazwa zamkniętego segmentu
    docker exec -u postgres "$(cn db-primary)" psql -X -At -d postgres \
        -c "SELECT txid_current()" -c "SELECT pg_walfile_name(pg_switch_wal())" | tail -1
}

# aws-cli w jednorazowym kontenerze w strefie kopii (N09), jak backup-verifier: tylko HTTPS bramy S3
# z weryfikacją CA. Profil reader = pgbr-reader (docelowy klucz odczytu); breakglass tylko wtedy, gdy
# reader nie ma uprawnienia do danej operacji (zaznaczone w wyniku).
tmp=$(mktemp -d)
cleanup() { proxy edge-pg '{"enabled":true}' || true; rm -rf "$tmp"; }
trap cleanup EXIT
if [ -s "$SECRETS/pgbr_reader_key" ] && [ -s "$SECRETS/breakglass_key" ]; then
    ( umask 077
      printf '[reader]\naws_access_key_id = %s\naws_secret_access_key = %s\n' \
          "$(cat "$SECRETS/pgbr_reader_key")" "$(cat "$SECRETS/pgbr_reader_secret")"
      printf '[breakglass]\naws_access_key_id = %s\naws_secret_access_key = %s\n' \
          "$(cat "$SECRETS/breakglass_key")" "$(cat "$SECRETS/breakglass_secret")" ) > "$tmp/credentials"
    have_aws=yes
else
    have_aws=no
fi
aws_() { # $1 profil, reszta — argumenty aws
    local profile=$1; shift
    docker run --rm --network "${P}_net-dr-vault" \
        -v "$tmp/credentials:/aws/credentials:ro" -v "$SECRETS/pki/ca.crt:/aws/ca.crt:ro" -v "$tmp:/out" \
        -e AWS_SHARED_CREDENTIALS_FILE=/aws/credentials -e AWS_CA_BUNDLE=/aws/ca.crt \
        -e AWS_DEFAULT_REGION=us-east-1 -e AWS_ENDPOINT_URL=https://object-storage:8333 \
        -e AWS_MAX_ATTEMPTS=1 -e AWS_PAGER= \
        "$AWS_IMAGE" --profile "$profile" --output json "$@"
}

# ------------------------------------------------------------------------------------------------
section "K. backup-scheduler, stanza i harmonogram (US-22)"
h=$(health backup-scheduler)
[ "$h" = healthy ] && ok "K1 backup-scheduler healthy (stanza utworzona, harmonogram uruchomiony)" || bad "K1 backup-scheduler" "$h"
t=$(docker exec "$(cn backup-scheduler)" supercronic -test /etc/feniks/backup.crontab 2>&1)
if [[ "$t" == *"crontab is valid"* ]]; then
    ok "K2 harmonogram poprawny (supercronic -test):"
    docker exec "$(cn backup-scheduler)" grep -v -e '^#' -e '^[[:space:]]*$' /etc/feniks/backup.crontab | sed 's/^/        /'
else
    bad "K2 harmonogram" "$t"
fi
p1=$(docker exec "$(cn backup-scheduler)" sh -c 'echo "$(cat /proc/1/comm) uid=$(awk "/^Uid:/{print \$2}" /proc/1/status)"')
[ "$p1" = "supercronic uid=999" ] && ok "K3 supercronic jest procesem głównym i działa jako postgres ($p1)" || bad "K3 proces główny" "$p1"
s=$(sql db-primary "SELECT string_agg(name || '=' || setting, '; ' ORDER BY name) FROM pg_settings
                    WHERE name IN ('archive_mode', 'archive_command', 'archive_timeout')")
[ "$s" = "archive_command=pgbackrest --stanza=feniks archive-push %p; archive_mode=on; archive_timeout=60" ] \
    && ok "K4 db-primary: $s" || bad "K4 ustawienia archiwizacji" "$s"
out=$(pgbr backup-scheduler check 2>&1)
[ $? = 0 ] && ok "K5 pgbackrest check (backup-scheduler, klucz zapisu przez tunel): archiwizacja i repozytorium działają" \
    || bad "K5 pgbackrest check" "$(grep -m1 ERROR <<<"$out")"
out=$(pgbr backup-scheduler --repo1-s3-bucket=feniks-nie-ma-takiego check 2>&1)
[ $? != 0 ] && ok "K6 kontrola: check z nieistniejącym bucketem zawodzi ($(grep -o -m1 'ERROR: \[[0-9]*\]' <<<"$out"))" \
    || bad "K6 kontrola check" "nieoczekiwanie się udało"
s=$(sql db-replica "SHOW restore_command")
[ "$s" = 'pgbackrest --stanza=feniks archive-get %f "%p"' ] && ok "K7 db-replica: restore_command = $s" || bad "K7 restore_command" "$s"
st=$(pgbr db-replica --output=json info 2>/dev/null | jq -r '.[0].status.message, .[0].repo[0].status.message' | paste -sd/ -)
[[ "$st" == */ok ]] && ok "K8 db-replica widzi repozytorium bezpośrednio (object-storage:8333, klucz pgbr-reader): repo $st" \
    || bad "K8 repozytorium z repliki" "$st"

# ------------------------------------------------------------------------------------------------
section "W. Archiwizacja WAL (US-22)"
read -r failed0 archived0 < <(sql db-primary "SELECT failed_count, archived_count FROM pg_stat_archiver" | tr '|' ' ')
note "pg_stat_archiver na starcie sekcji: zarchiwizowane $archived0, nieudane $failed0 (próby sprzed utworzenia stanzy — okno startowe)"
seg=$(switch_wal)
if dt=$(wait_archived "$seg" 60); then
    ok "W1 wymuszone przełączenie WAL: segment $seg zarchiwizowany po ${dt} s (limit 60 s)"
else
    bad "W1 archiwizacja segmentu $seg" "brak po ${dt} s"
fi
cur=$(sql db-primary "SELECT pg_walfile_name(pg_current_wal_lsn())")
listing=$(pgbr backup-scheduler repo-ls --recurse archive/feniks 2>/dev/null)
grep -q "/$seg-" <<<"$listing" && ok "W2 segment $seg jest w repozytorium ($(grep -m1 "/$seg-" <<<"$listing"))" \
    || bad "W2 segment $seg w repozytorium"
grep -q "/$cur-" <<<"$listing" && bad "W3 kontrola: bieżący segment $cur" "jest w repozytorium przed zamknięciem" \
    || ok "W3 kontrola: bieżący, niezamknięty segment $cur nie jest w repozytorium"
if docker exec -u postgres "$(cn db-replica)" sh -c "pgbackrest --stanza=feniks archive-get $seg /tmp/wal-check >/dev/null 2>&1 \
        && [ \$(stat -c %s /tmp/wal-check) -eq 16777216 ]; rc=\$?; rm -f /tmp/wal-check; exit \$rc"; then
    ok "W4 replika pobiera segment $seg z archiwum kluczem odczytu (archive-get, 16 MiB)"
else
    bad "W4 archive-get $seg z repliki"
fi
docker exec -u postgres "$(cn db-replica)" pgbackrest --stanza=feniks archive-get "$cur" /tmp/wal-check >/dev/null 2>&1
rc=$?; docker exec "$(cn db-replica)" rm -f /tmp/wal-check
[ $rc = 1 ] && ok "W5 kontrola: archive-get niezarchiwizowanego segmentu $cur → kod 1 (brak pliku dla PostgreSQL)" \
    || bad "W5 kontrola archive-get" "kod $rc"
# archive_timeout: zmiana bez wymuszonego przełączenia trafia do archiwum najpóźniej po ok. 60 s
sql db-primary "SELECT txid_current()" >/dev/null
cur=$(sql db-primary "SELECT pg_walfile_name(pg_current_wal_lsn())")
if dt=$(wait_archived "$cur" 90); then
    [ "$dt" -le 75 ] && ok "W6 archive_timeout: segment $cur ze zmianą zarchiwizowany bez wymuszenia po ${dt} s (≤ 75 s)" \
        || bad "W6 archive_timeout" "${dt} s"
else
    bad "W6 archive_timeout" "segment $cur niezarchiwizowany po ${dt} s"
fi
read -r failed1 archived1 < <(sql db-primary "SELECT failed_count, archived_count FROM pg_stat_archiver" | tr '|' ' ')
[ "$failed1" = "$failed0" ] && ok "W7 brak nieudanych prób archiwizacji w trakcie kontroli (zarchiwizowane: $archived0 → $archived1)" \
    || bad "W7 nieudane próby archiwizacji" "$failed0 → $failed1"

# ------------------------------------------------------------------------------------------------
section "B. Kopie pełna i różnicowa (US-22)"
out=$(backup full); rc=$?
printf '%s\n' "$out" | save kopia-pelna.txt
F1=$(info '[.[0].backup[] | select(.type == "full")] | last | .label')
[ $rc = 0 ] && ok "B1 kopia pełna na żądanie (backup.sh full): $F1 — $(grep -o 'koniec: .*' <<<"$out")" || bad "B1 kopia pełna" "kod $rc"
sql db-primary "SELECT txid_current()" >/dev/null
out=$(backup diff); rc=$?
printf '%s\n' "$out" | save kopia-roznicowa.txt
read -r D1 dtype dprior < <(info '.[0].backup | last | "\(.label) \(.type) \(.prior)"')
[ $rc = 0 ] && [ "$dtype" = diff ] && [ "$dprior" = "$F1" ] \
    && ok "B2 kopia różnicowa na żądanie (backup.sh diff): $D1, oparta na pełnej $dprior" \
    || bad "B2 kopia różnicowa" "kod $rc, typ $dtype, prior $dprior"
read -r fsize dsize < <(info "[.[0].backup[] | select(.label == \"$F1\" or .label == \"$D1\") | .info.repository.delta | tostring] | join(\" \")")
[ "${dsize:-0}" -gt 0 ] && [ "$dsize" -lt "$fsize" ] \
    && ok "B3 kontrola: różnicowa zawiera tylko zmiany — w repozytorium $dsize B wobec $fsize B kopii pełnej" \
    || bad "B3 rozmiary kopii" "full $fsize B, diff $dsize B"
s=$(info '.[0].status.message')
[ "$s" = ok ] && ok "B4 pgbackrest info: stanza feniks — status $s, kopie: $(info '[.[0].backup[] | "\(.label) (\(.type))"] | join(", ")')" \
    || bad "B4 pgbackrest info" "$s"

# ------------------------------------------------------------------------------------------------
section "E. Szyfrowanie repozytorium (US-22, SEC-10)"
c=$(info '.[0].cipher')
[ "$c" = aes-256-cbc ] && ok "E1 pgbackrest info: repozytorium szyfrowane ($c)" || bad "E1 szyfr repozytorium" "$c"
if [ $have_aws = yes ]; then
    # największy obiekt danych kopii F1: paczka (repo1-bundle=y) albo duży plik z pg_data/
    data=$(aws_ reader s3api list-objects-v2 --bucket "$BUCKET" --prefix "$STANZA_PREFIX/$F1/" \
           --query "reverse(sort_by(Contents[?!contains(Key, 'backup.manifest')], &Size))[0].Key" 2>/dev/null | jq -r .)
    wal=$(aws_ reader s3api list-objects-v2 --bucket "$BUCKET" --prefix "feniks/archive/feniks/" \
          --query "Contents[?contains(Key, '$seg-')].Key | [0]" 2>/dev/null | jq -r .)
    enc_ok=yes; enc_rows=""
    for key in "$STANZA_PREFIX/$F1/backup.manifest" "$data" "$wal" "$STANZA_PREFIX/backup.info" "feniks/archive/feniks/archive.info"; do
        rm -f "$tmp/obj"
        aws_ reader s3api get-object --bucket "$BUCKET" --key "$key" /out/obj >/dev/null 2>&1
        head8=$(head -c 8 "$tmp/obj" 2>/dev/null)
        plain=$(grep -a -c -e '\[backup\]' -e '\[db\]' -e '\[archive' "$tmp/obj" 2>/dev/null)
        enc_rows+="$key: '$head8', jawne nagłówki: ${plain:-?}"$'\n'
        [ "$head8" = Salted__ ] && [ "${plain:-1}" = 0 ] || enc_ok=no
    done
    [ $enc_ok = yes ] && ok "E2 surowe obiekty z S3 (klucz pgbr-reader, bez hasła) zaczynają się kopertą szyfru Salted__, bez jawnego tekstu:" \
        || bad "E2 szyfrowanie obiektów" ""
    printf '%s' "$enc_rows" | sed 's/^/        /'
else
    skp "E2 surowe obiekty z S3" "brak kluczy pgbr_reader / breakglass w $SECRETS"
fi
n=$(pgbr backup-scheduler repo-get "backup/feniks/$F1/backup.manifest" 2>/dev/null | grep -c '^\[backup\]')
[ "$n" -ge 1 ] && ok "E3 kontrola: ten sam manifest odszyfrowany przez pgbackrest repo-get ma jawny nagłówek [backup]" \
    || bad "E3 kontrola odszyfrowania" "$n"
docker exec -u postgres -e PGBACKREST_REPO1_CIPHER_PASS=zle-haslo-szyfrowania "$(cn db-replica)" \
    pgbackrest --stanza=feniks repo-get backup/feniks/backup.info >/dev/null 2>&1
rc=$?
[ $rc != 0 ] && ok "E4 kontrola: z błędnym hasłem szyfrowania repozytorium nie da się odczytać (repo-get backup.info → kod $rc)" \
    || bad "E4 kontrola hasła" "odczyt z błędnym hasłem się udał"

# ------------------------------------------------------------------------------------------------
section "R. Retencja repo1-retention-full=3 pod Object Lock (US-22)"
amin0=$(info '.[0].archive[0].min')
note "przed: kopie pełne $(fulls); WAL w archiwum od $amin0"
exp_log=""
for n in 1 2 3; do
    out=$(backup full); rc=$?
    printf '%s\n' "$out" | save "kopia-pelna-retencja-$n.txt"
    [ $rc = 0 ] || bad "R0 kopia pełna nr $n" "kod $rc"
    exp_log+=$(grep -E 'expire (full|diff|incr) backup|remove expired backup|remove archive' <<<"$out")$'\n'
    if [ $n = 2 ]; then
        has_backup "$F1" && has_backup "$D1" \
            && ok "R1 kontrola: po 2 nowszych kopiach pełnych $F1 i zależna $D1 nadal są (mieszczą się w 3 ostatnich)" \
            || bad "R1 kontrola" "za wczesne wygaśnięcie: $(fulls)"
    fi
done
nf=$(fulls | wc -w | tr -d ' ')
[ "$nf" = 3 ] && ok "R2 po 3 nowszych kopiach pełnych zostały dokładnie 3: $(fulls)" || bad "R2 liczba kopii pełnych" "$nf: $(fulls)"
if ! has_backup "$F1" && ! has_backup "$D1" && grep -qE "expire full backup set:? .*$F1" <<<"$exp_log"; then
    ok "R3 expire po kopii usunął najstarszą pełną $F1 razem z zależną różnicową $D1:"
    grep -v '^$' <<<"$exp_log" | sed -e 's/^.*INFO: /        /'
else
    bad "R3 wygaśnięcie $F1 i $D1" "$(grep -v '^$' <<<"$exp_log" | tr '\n' ' ')"
fi
oldest=$(fulls | cut -d' ' -f1)
start=$(info ".[0].backup[] | select(.label == \"$oldest\") | .archive.start")
amin1=$(info '.[0].archive[0].min')
[[ "$amin1" > "$amin0" ]] && [[ ! "$amin1" > "$start" ]] \
    && ok "R4 WAL sprzed najstarszej zachowanej kopii ($oldest, start $start) usunięty z archiwum: od $amin0 → od $amin1" \
    || bad "R4 retencja WAL" "min $amin0 → $amin1, start $oldest: $start"
if [ $have_aws = yes ]; then
    prefix="$STANZA_PREFIX/$F1/"
    who=reader
    vers=$(aws_ reader s3api list-object-versions --bucket "$BUCKET" --prefix "$prefix" 2>/dev/null) \
        || { who=breakglass; vers=$(aws_ breakglass s3api list-object-versions --bucket "$BUCKET" --prefix "$prefix" 2>/dev/null); }
    printf '%s\n' "$vers" | save "s3-wersje-wygaslej-kopii-$F1.json"
    read -r nkeys nmark nver < <(jq -r '[([.Versions[]?.Key] | unique | length),
        ([.DeleteMarkers[]? | select(.IsLatest)] | length), ([.Versions[]?] | length)] | @tsv' <<<"$vers")
    count_current() { aws_ reader s3api list-objects-v2 --bucket "$BUCKET" --prefix "$1" 2>/dev/null \
                      | jq -s 'map((.Contents // []) | length) | add // 0'; }
    cur_n=$(count_current "$prefix")
    keep_n=$(count_current "$STANZA_PREFIX/$oldest/")
    key="${prefix}backup.manifest"
    vid=$(jq -r --arg k "$key" '[.Versions[] | select(.Key == $k)][0].VersionId' <<<"$vers")
    rwho=reader
    ret=$(aws_ reader s3api get-object-retention --bucket "$BUCKET" --key "$key" --version-id "$vid" 2>/dev/null) \
        || { rwho=breakglass; ret=$(aws_ breakglass s3api get-object-retention --bucket "$BUCKET" --key "$key" --version-id "$vid" 2>/dev/null); }
    read -r mode until < <(jq -r '"\(.Retention.Mode) \(.Retention.RetainUntilDate)"' <<<"$ret")
    read -r hours days < <(python3 -c "import datetime as d, sys
u = d.datetime.fromisoformat(sys.argv[1].replace('Z', '+00:00'))
h = (u - d.datetime.now(d.timezone.utc)).total_seconds() / 3600
print(int(h), f'{h / 24:.1f}'.replace('.', ','))" "$until" 2>/dev/null)
    rm -f "$tmp/obj"
    aws_ reader s3api get-object --bucket "$BUCKET" --key "$key" --version-id "$vid" /out/obj >/dev/null 2>&1
    readable=$( [ "$(head -c 8 "$tmp/obj" 2>/dev/null)" = Salted__ ] && echo tak || echo nie )
    [ "${cur_n:-x}" = 0 ] && [ "${keep_n:-0}" -gt 0 ] \
        && ok "R5 bieżący widok bucketu jak w pgBackRest: kopia $F1 — 0 obiektów, zachowana $oldest — $keep_n (kontrola metody)" \
        || bad "R5 bieżący widok bucketu" "$F1: $cur_n obiektów, $oldest: $keep_n"
    if [ "${nmark:-0}" -ge 1 ] && [ "$nmark" = "$nkeys" ] && [ "$nver" -ge "$nkeys" ] && [ "$mode" = GOVERNANCE ] \
            && [ "${hours:-0}" -ge 156 ] && [ "$readable" = tak ]; then
        ok "R6 Object Lock: $nkeys obiektów wygasłej kopii ma znaczniki usunięcia, a $nver zablokowanych wersji zostaje (lista: $who)"
        note "manifest $F1: blokada $mode do $until (jeszcze $days dni; odczyt retencji: $rwho), stara wersja do odczytu: $readable"
        [ "$rwho" = reader ] || note "klucz pgbr-reader nie ma prawa GetObjectRetention w SeaweedFS — retencję odczytano kontem break-glass (tylko test)"
    else
        bad "R6 wersje wygasłej kopii" "klucze $nkeys, znaczniki $nmark, wersje $nver, blokada $mode do $until ($hours h), odczyt $readable"
    fi
else
    skp "R5–R6 wersje obiektów w S3" "brak kluczy pgbr_reader / breakglass w $SECRETS"
fi

# ------------------------------------------------------------------------------------------------
section "G. Replika nadrabia z archiwum przy przerwie łącza replikacyjnego (US-20)"
if ! wait_streaming 60; then
    bad "G0 replikacja nie jest w stanie streaming — pomijam sekcję G"
else
    # świeży segment i replika na bieżąco — archive_timeout nie zamknie segmentu w trakcie kontroli
    seg0=$(switch_wal); wait_archived "$seg0" 60 >/dev/null
    wait_replay "$(sql db-primary "SELECT pg_current_wal_lsn()")" 30 >/dev/null
    since=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    proxy edge-pg '{"enabled":false}'
    for ((i = 0; i < 20; i++)); do
        [ "$(sql db-replica "SELECT count(*) FROM pg_stat_wal_receiver WHERE status = 'streaming'")" = 0 ] && break
        sleep 0.5
    done
    rec=$(sql db-replica "SELECT count(*) FROM pg_stat_wal_receiver WHERE status = 'streaming'")
    [ "$rec" = 0 ] && ok "G1 kontrola: przy wyłączonym proxy edge-pg replika nie ma połączenia replikacyjnego" \
        || bad "G1 połączenie replikacyjne" "nadal streaming"
    marker="archive-get-$(date -u +%Y%m%dT%H%M%SZ)"
    sql db-primary "CREATE TABLE IF NOT EXISTS feniks_check_wal (note text PRIMARY KEY, at timestamptz NOT NULL DEFAULT now())" >/dev/null
    sql db-primary "INSERT INTO feniks_check_wal (note) VALUES ('$marker')" >/dev/null
    lsn=$(sql db-primary "SELECT pg_current_wal_lsn()")
    seg=$(sql db-primary "SELECT pg_walfile_name(pg_current_wal_lsn())")
    sleep 6   # dłużej niż wal_retrieve_retry_interval (5 s): replika zdąży sprawdzić archiwum
    [ "$(sql db-replica "SELECT pg_last_wal_replay_lsn() >= '$lsn'::pg_lsn")" = f ] \
        && ok "G2 kontrola: zmiana (LSN $lsn) nie dociera do repliki, dopóki segment $seg nie trafi do archiwum" \
        || bad "G2 kontrola" "replika ma LSN $lsn bez łącza i bez archiwum"
    sw=$(sql db-primary "SELECT pg_walfile_name(pg_switch_wal())")
    if dt=$(wait_archived "$seg" 60); then
        ok "G3 segment $sw zarchiwizowany przez dr-s3.vpn po ${dt} s (łącze kopii działa, replikacyjne nie)"
    else
        bad "G3 archiwizacja $sw" "brak po ${dt} s"
    fi
    if dt=$(wait_replay "$lsn" 60); then
        line=$(docker logs --since "$since" "$(cn db-replica)" 2>&1 | grep -m1 "restored log file \"$seg\" from archive")
        if [ -n "$line" ]; then
            ok "G4 replika odtworzyła segment z archiwum (archive-get, pgbr-reader) po ${dt} s:"
            note "${line}"
        else
            bad "G4 odtworzenie z archiwum" "LSN osiągnięty, ale brak wpisu 'restored log file \"$seg\" from archive'"
        fi
    else
        bad "G4 odtworzenie z archiwum" "replika nie osiągnęła LSN $lsn po ${dt} s"
    fi
    [ "$(sql db-replica "SELECT count(*) FROM feniks_check_wal WHERE note = '$marker'")" = 1 ] \
        && ok "G5 wiersz kontrolny '$marker' widoczny na replice bez połączenia replikacyjnego" \
        || bad "G5 wiersz kontrolny na replice"
    proxy edge-pg '{"enabled":true}'
    if wait_streaming 60; then
        lsn2=$(sql db-primary "SELECT pg_current_wal_lsn()")
        dt=$(wait_replay "$lsn2" 30) && ok "G6 po włączeniu proxy replikacja wraca do streaming i dogania bazę główną (LSN $lsn2, ${dt} s)" \
            || bad "G6 doganianie" "LSN $lsn2"
    else
        bad "G6 powrót replikacji" "brak stanu streaming po 60 s"
    fi
    sql db-primary "DROP TABLE IF EXISTS feniks_check_wal" >/dev/null
    docker logs --since "$since" "$(cn db-replica)" 2>&1 | save db-replica-przerwa-lacza.log
fi

# ------------------------------------------------------------------------------------------------
section "S. Sekrety w logach (docs/05, rozdział 6)"
logs=$(for c in db-primary db-replica backup-scheduler; do
           docker logs "$(cn "$c")" 2>&1
           docker exec "$(cn "$c")" sh -c 'cat /var/log/pgbackrest/*.log 2>/dev/null'
       done)
if [ -d "$SECRETS" ]; then
    leak=""; nsec=0
    while IFS= read -r f; do
        # każdy wiersz osobno (api_key_hashes ma wiersz na klienta); puste wiersze i komentarze pomijamy,
        # bo pusty wzorzec grep -F pasuje do wszystkiego (fałszywy wyciek)
        while IFS= read -r v || [ -n "$v" ]; do
            v=${v%$'\r'}
            case $v in '' | '#'*) continue ;; esac
            [ ${#v} -ge 16 ] || continue
            nsec=$((nsec + 1))
            if grep -qF -- "$v" <<<"$logs"; then leak+=" $(basename "$f")"; break; fi
        done < "$f"
    done < <(find "$SECRETS" -maxdepth 1 -type f ! -name '*.json' ! -name '.*')
    [ -z "$leak" ] && ok "S1 żadna z $nsec wartości sekretów nie występuje w logach db-primary, db-replica, backup-scheduler ani w plikach logów pgBackRest ($(wc -l <<<"$logs" | tr -d ' ') linii)" \
        || bad "S1 wyciek sekretu w logach" "$leak"
else
    skp "S1 sekrety w logach" "brak katalogu sekretów $SECRETS"
fi
n=$(grep -c -e 'repo1-cipher-pass=<redacted>' <<<"$logs")
k=$(grep -c -e 'repo1-s3-key=<redacted>' <<<"$logs")
[ "$n" -gt 0 ] && [ "$k" -gt 0 ] \
    && ok "S2 kontrola: logi zawierają opcje pgBackRest, a hasło szyfrowania i klucz S3 są w nich jako <redacted> ($n i $k linii)" \
    || bad "S2 kontrola" "cipher-pass: $n, s3-key: $k"

if [ -n "$OUT" ]; then
    pgbr backup-scheduler info > "$OUT/pgbackrest-info.txt" 2>&1
    pgbr backup-scheduler --output=json info 2>/dev/null | jq . > "$OUT/pgbackrest-info.json"
    for c in backup-scheduler db-primary db-replica; do docker logs "$(cn "$c")" > "$OUT/$c.log" 2>&1; done
fi

printf '\nWYNIK kontroli kopii i archive-get: %d PASS, %d FAIL, %d SKIP\n' "$pass" "$fail" "$skip"
[ "$fail" -eq 0 ]
