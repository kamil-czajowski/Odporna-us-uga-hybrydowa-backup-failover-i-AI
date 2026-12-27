#!/usr/bin/env bash
# Sekrety i lokalne PKI środowiska FENIKS (US-16, US-30) — to polecenie wywołuje `make init`.
#
# Tworzy w katalogu sekretów wszystkie pliki z sekcji `secrets:` w docker-compose.yml, a także:
#   ca-private/ca.key  — klucz prywatny lokalnego CA, potrzebny tylko do wystawiania certyfikatów;
#                        Compose go nie montuje (dokument 05, rozdział 6);
#   breakglass_key, breakglass_secret — tożsamość S3 break-glass (Admin); z kontenerów zna ją tylko
#                        magazyn (s3_identities.json), a używa jej storage/create-bucket.sh przy
#                        zakładaniu bucketu (dokument 05, rozdział 2);
#   pgbr_writer_dr_key, pgbr_writer_dr_secret — klucz zapisu pgBackRest w DR po promocji repliki
#                        (dokument 06); do db-replica wpisuje go skrypt failover (US-26);
#   api_key_loadgen, api_key_rpo_probe — klucze API klientów: 64 małe znaki szesnastkowe (32 losowe
#                        bajty), bez znaku nowej linii; api_key_hashes — dla usługi zamówień: wiersz
#                        `<klient> <sha256 klucza> <zakresy po przecinku>` na klienta, `#` — komentarz (US-12).
# Hasła: 64 znaki szesnastkowe (dokument 05, rozdział 6: ≥ 32 znaki; hasło szyfrowania kopii ≥ 40).
# Certyfikaty: ECDSA P-256; usługi 90 dni (dokument 05, rozdział 7), CA 365 dni (CA zmieniamy raz na
# projekt — dokument 05, rozdział 6). Tożsamości S3 i ich uprawnienia: storage/s3-identities.json.
#
# Użycie: scripts/init-secrets.sh [KATALOG]
#   Bez argumentu: $FENIKS_SECRETS_DIR (ścieżkę względną liczymy od katalogu repozytorium, tak jak
#   Compose), a bez zmiennej — <repozytorium>/secrets. Katalog w repozytorium musi być ignorowany przez
#   Git. Wymaga bash (także 3.2 z macOS), openssl (sprawdzone: OpenSSL 3.5 i 3.6, LibreSSL 3.3.6 z macOS)
#   i git (kontrola katalogu w repozytorium).
#
# Skrypt można uruchamiać wielokrotnie. Zasady:
#   1. Istniejącego pliku nigdy nie nadpisuje — tworzy tylko brakujące.
#   2. Pliki pochodne — s3_identities.json (szablon storage/s3-identities.json + klucze S3) i
#      api_key_hashes (klucze API) — powstają tylko razem z brakującymi kluczami. Istniejący plik
#      pochodny musi odpowiadać plikom kluczy, inaczej błąd. Wymiana klucza: usuń plik klucza i plik
#      pochodny, uruchom skrypt ponownie i zrestartuj usługi, które czytają klucz i plik pochodny.
#   3. Brak certyfikatu przy istniejącym kluczu — nowy certyfikat dla tego klucza (odnowienie: usuń
#      pki/<usługa>.crt). Istniejący certyfikat musi pasować do klucza, mieć podpis lokalnego CA
#      i wszystkie nazwy SAN z listy CERTS; na 14 dni przed wygaśnięciem — ostrzeżenie (próg AL-14).
#   4. Nowe CA powstaje tylko wtedy, gdy nie ma ani CA, ani żadnego certyfikatu usługi. Klucz
#      ca-private/ca.key jest potrzebny tylko do wystawienia certyfikatu — może leżeć poza katalogiem.
#   5. Uprawnienia ustawia przy każdym uruchomieniu: katalogi 0700, pliki 0600, wyjątki 0644 — PUBLIC.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd -P)
TEMPLATE=$REPO/storage/s3-identities.json

CA_DAYS=365
CERT_DAYS=90
WARN_DAYS=14

# <usługa>=<SAN>,… — pierwsza nazwa trafia też do CN; nazwy DNS to nazwy usług i aliasy tunelu
# vpn-link, przez które łączą się klienci z weryfikacją nazwy (dokument 03, rozdział 4); IP: — adres.
# Brama: nazwa w sieciach Compose (sondy, klienci), adres z hosta https://127.0.0.1:8443 (dokument 12,
# rozdział 5) oraz localhost i feniks.test (dokument 05, rozdział 7).
CERTS='gateway=gateway,localhost,feniks.test,IP:127.0.0.1
app-primary=app-primary
app-standby=app-standby
db-primary=db-primary,edge-db.vpn
db-replica=db-replica
object-storage=object-storage,dr-s3.vpn'

PASSWORDS='postgres_password app_rw_password replicator_password monitoring_password
dr_operator_password grafana_admin_password repo_cipher_pass'

# <klient>=<zakresy> (dokument 05, rozdział 3) → plik api_key_<klient, „-” zamienione na „_”>
API_CLIENTS='loadgen=orders:read,orders:write rpo-probe=probe:write'

# Pliki 0644 (pozostałe 0600). Compose montuje sekret z pliku jako bind mount z uprawnieniami z hosta,
# więc na Linuksie plik 0600 użytkownika hosta jest nieczytelny dla procesu w kontenerze działającego
# jako inny użytkownik niż root (aplikacja kończy się wtedy PermissionError; Docker Desktop na macOS tego
# nie egzekwuje). Przed innymi użytkownikami hosta chroni katalog 0700. Czytają je:
#   pki/*.crt (certyfikaty, publiczne) — wszyscy klienci TLS;
#   pki/gateway.key — HAProxy, użytkownik haproxy (uid 99);
#   pki/app-primary.key, pki/app-standby.key, app_rw_password, api_key_hashes — usługa zamówień,
#     uid 10001 (app/Dockerfile); app_rw_password czyta też baza (root);
#   monitoring_password — postgres_exporter, użytkownik nobody (65534);
#   grafana_admin_password — Grafana, uid 472;
#   api_key_loadgen, api_key_rpo_probe — scripts/loadgen.py na hoście i kontener rpo-probe; 0644,
#     żeby działały także jako użytkownik inny niż root, jak usługa zamówień.
# 0600 zostaje dla plików czytanych przez kontenery działające jako root — obraz bazy (db-primary,
# db-replica, backup-scheduler: feniks-entrypoint.sh kopiuje sekrety do /run/feniks jako postgres) i
# SeaweedFS — oraz dla plików używanych tylko na hoście (ca-private/, break-glass, pgbr-writer-dr).
PUBLIC='pki/gateway.key pki/app-primary.key pki/app-standby.key app_rw_password api_key_hashes
monitoring_password grafana_admin_password api_key_loadgen api_key_rpo_probe'

log()  { printf 'init-secrets: %s\n' "$*"; }
warn() { printf 'init-secrets: UWAGA: %s\n' "$*" >&2; }
die()  { printf 'init-secrets: BŁĄD: %s\n' "$*" >&2; exit 1; }
rnd()  { openssl rand -hex "$1"; }   # $1 losowych bajtów → 2·$1 znaków szesnastkowych

case $# in
    0) DIR=${FENIKS_SECRETS_DIR:-secrets}
       case $DIR in /*) ;; *) DIR=$REPO/$DIR ;; esac ;;
    1) DIR=$1 ;;
    *) echo "użycie: $0 [KATALOG]" >&2; exit 2 ;;
esac
command -v openssl >/dev/null 2>&1 || die "brak openssl (dokument 12, rozdział 2)"
[ -f "$TEMPLATE" ] || die "brak szablonu tożsamości S3: $TEMPLATE"

# ------------------------------------------------------------------ katalog sekretów
abs_path() { # ścieżka bezwzględna bez dowiązań symbolicznych; katalog nie musi jeszcze istnieć
    local p=$1 rest=""
    case $p in /*) ;; *) p=$PWD/$p ;; esac
    while [ ! -d "$p" ]; do
        rest=/$(basename -- "$p")$rest
        p=$(dirname -- "$p")
    done
    printf '%s%s' "$(cd -- "$p" && pwd -P)" "$rest"
}
OUT=$(abs_path "$DIR")
# W repozytorium — tylko katalog ignorowany przez Git (sekrety nie mogą trafić do commita: SR-08, T-05).
if git -C "$REPO" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    case $OUT in
        "$REPO") die "katalogiem sekretów nie może być katalog repozytorium" ;;
        "$REPO"/*) git -C "$REPO" check-ignore -q -- "${OUT#"$REPO"/}/plik" \
                       || die "$OUT jest w repozytorium i nie jest ignorowany przez Git (.gitignore: secrets/)" ;;
    esac
fi
umask 077
mkdir -p "$OUT/pki" "$OUT/ca-private"
chmod 0700 "$OUT" "$OUT/pki" "$OUT/ca-private"
TMP=$(mktemp -d "$OUT/.init-secrets.XXXXXX")
trap 'rm -rf "$TMP"' EXIT
printf '%s\n' '[req]' 'distinguished_name = dn' '[dn]' '[feniks_ca]' \
    'basicConstraints = critical,CA:TRUE,pathlen:0' 'keyUsage = critical,keyCertSign,cRLSign' \
    'subjectKeyIdentifier = hash' > "$TMP/openssl.cnf"

created=""
put() { # $1 plik (względem katalogu), $2 treść bez znaku nowej linii; istniejący plik zostaje
    if [ ! -e "$OUT/$1" ]; then
        printf '%s' "$2" > "$TMP/put"
        mv "$TMP/put" "$OUT/$1"
        created="$created $1"
    fi
}

# ------------------------------------------------------------------ PKI: lokalne CA (US-16)
CA_CRT=$OUT/pki/ca.crt
CA_KEY=$OUT/ca-private/ca.key
same_key() { # $1 certyfikat, $2 klucz prywatny — ten sam klucz publiczny
    local a b
    a=$(openssl x509 -noout -pubkey -in "$1" 2>/dev/null) || return 1
    b=$(openssl pkey -pubout -in "$2" 2>/dev/null) || return 1
    [ -n "$a" ] && [ "$a" = "$b" ]
}
cert_sans() { # SAN certyfikatu: DNS:a,DNS:b,IP:127.0.0.1
    openssl x509 -noout -text -in "$1" | awk '/X509v3 Subject Alternative Name/ { getline; print; exit }' \
        | sed -e 's/IP Address:/IP:/g' -e 's/[[:space:]]//g'
}
want_sans() { # a,b,IP:x → DNS:a,DNS:b,IP:x
    printf '%s\n' "$1" | tr ',' '\n' | sed '/^IP:/!s/^/DNS:/' | paste -sd, -
}

svc_certs=""
for spec in $CERTS; do
    if [ -e "$OUT/pki/${spec%%=*}.crt" ]; then svc_certs="$svc_certs ${spec%%=*}"; fi
done
if [ -e "$CA_CRT" ]; then
    if [ -e "$CA_KEY" ] && ! same_key "$CA_CRT" "$CA_KEY"; then
        die "pki/ca.crt nie pasuje do ca-private/ca.key"
    fi
    openssl x509 -checkend 0 -noout -in "$CA_CRT" >/dev/null \
        || die "certyfikat CA wygasł — usuń pki/ i ca-private/, żeby wygenerować PKI od nowa"
elif [ -e "$CA_KEY" ]; then
    die "jest ca-private/ca.key, ale nie ma pki/ca.crt — przywróć certyfikat CA albo usuń pki/ i ca-private/"
elif [ -n "$svc_certs" ]; then
    die "brak CA, a są certyfikaty usług:$svc_certs — usuń pki/ i ca-private/, żeby wygenerować PKI od nowa"
else
    openssl ecparam -name prime256v1 -genkey -noout -out "$TMP/ca.key"
    openssl req -x509 -new -key "$TMP/ca.key" -sha256 -days "$CA_DAYS" -set_serial "0x$(rnd 16)" \
        -subj "/O=FENIKS lab/CN=FENIKS Lab CA" -config "$TMP/openssl.cnf" -extensions feniks_ca \
        -out "$TMP/ca.crt"
    mv "$TMP/ca.key" "$CA_KEY"
    mv "$TMP/ca.crt" "$CA_CRT"
    created="$created ca-private/ca.key pki/ca.crt"
fi

# ------------------------------------------------------------------ PKI: certyfikaty usług (US-16)
for spec in $CERTS; do
    name=${spec%%=*}
    sans=${spec#*=}
    key=$OUT/pki/$name.key
    crt=$OUT/pki/$name.crt
    want=$(want_sans "$sans")
    if [ -e "$crt" ]; then
        [ -e "$key" ] || die "pki/$name.crt bez klucza pki/$name.key — usuń certyfikat (powstanie nowa para)"
        same_key "$crt" "$key" || die "pki/$name.crt nie pasuje do pki/$name.key — usuń certyfikat i uruchom ponownie"
        openssl verify -CAfile "$CA_CRT" "$crt" >/dev/null 2>&1 \
            || die "pki/$name.crt nie ma podpisu pki/ca.crt albo wygasł — usuń certyfikat i uruchom ponownie"
        have=$(cert_sans "$crt")
        miss=""
        for s in $(printf '%s' "$want" | tr ',' ' '); do
            case ",$have," in *",$s,"*) ;; *) miss="$miss $s" ;; esac
        done
        [ -z "$miss" ] || die "pki/$name.crt nie ma nazw SAN:$miss — usuń certyfikat i uruchom ponownie"
        if ! openssl x509 -checkend $((WARN_DAYS * 86400)) -noout -in "$crt" >/dev/null; then
            warn "pki/$name.crt wygasa w ciągu $WARN_DAYS dni ($(openssl x509 -enddate -noout -in "$crt"))" \
                 "— odnowienie: usuń certyfikat i uruchom skrypt ponownie"
        fi
        continue
    fi
    [ -e "$CA_KEY" ] || die "do wystawienia pki/$name.crt potrzebny jest klucz CA: $CA_KEY"
    if [ ! -e "$key" ]; then
        openssl ecparam -name prime256v1 -genkey -noout -out "$TMP/$name.key"
        mv "$TMP/$name.key" "$key"
        created="$created pki/$name.key"
    fi
    printf '%s\n' 'basicConstraints = critical,CA:FALSE' 'keyUsage = critical,digitalSignature' \
        'extendedKeyUsage = serverAuth' 'subjectKeyIdentifier = hash' 'authorityKeyIdentifier = keyid' \
        "subjectAltName = $want" > "$TMP/$name.ext"
    openssl req -new -key "$key" -subj "/O=FENIKS lab/CN=${sans%%,*}" -config "$TMP/openssl.cnf" \
        -out "$TMP/$name.csr"
    if ! openssl x509 -req -in "$TMP/$name.csr" -CA "$CA_CRT" -CAkey "$CA_KEY" -set_serial "0x$(rnd 16)" \
            -days "$CERT_DAYS" -sha256 -extfile "$TMP/$name.ext" -out "$TMP/$name.crt" 2>"$TMP/err"; then
        cat "$TMP/err" >&2
        die "nie udało się wystawić pki/$name.crt"
    fi
    mv "$TMP/$name.crt" "$crt"
    created="$created pki/$name.crt"
done

# ------------------------------------------------------------------ hasła (US-30)
for f in $PASSWORDS; do
    put "$f" "$(rnd 32)"
done

# ------------------------------------------------------------------ tożsamości i klucze S3 (US-21)
# Znacznik @<plik>@ w szablonie to nazwa pliku klucza w katalogu sekretów: *_key — klucz dostępu
# (20 znaków), *_secret — klucz tajny (40 znaków), jak w PoC-2.
S3_FILES=$(grep -o '@[a-z0-9_]*@' "$TEMPLATE" | tr -d @ | sort -u)
[ -n "$S3_FILES" ] || die "szablon $TEMPLATE nie zawiera znaczników @<plik>@"
s3_build() { # → $TMP/s3.json
    local f v
    cp "$TEMPLATE" "$TMP/s3.json"
    for f in $S3_FILES; do
        v=$(cat "$OUT/$f")
        case $v in ''|*[!A-Za-z0-9]*) die "$f: klucz S3 może zawierać tylko litery i cyfry" ;; esac
        sed "s/@$f@/$v/g" "$TMP/s3.json" > "$TMP/s3.next"
        mv "$TMP/s3.next" "$TMP/s3.json"
    done
}
if [ -e "$OUT/s3_identities.json" ]; then
    for f in $S3_FILES; do
        [ -s "$OUT/$f" ] || die "brak $f przy istniejącym s3_identities.json — usuń s3_identities.json" \
            "i uruchom ponownie (powstanie z istniejących i nowych kluczy), potem zrestartuj object-storage"
    done
    s3_build
    cmp -s "$TMP/s3.json" "$OUT/s3_identities.json" \
        || die "s3_identities.json nie odpowiada kluczom S3 i szablonowi storage/s3-identities.json —" \
               "usuń go i uruchom ponownie, potem zrestartuj object-storage"
else
    for f in $S3_FILES; do
        case $f in
            *_key) put "$f" "$(rnd 10)" ;;
            *_secret) put "$f" "$(rnd 20)" ;;
            *) die "szablon tożsamości S3: znacznik @$f@ — dozwolone @<nazwa>_key@ i @<nazwa>_secret@" ;;
        esac
    done
    s3_build
    mv "$TMP/s3.json" "$OUT/s3_identities.json"
    created="$created s3_identities.json"
fi

# ------------------------------------------------------------------ klucze API klientów (US-12)
api_file() { printf 'api_key_%s' "$(printf '%s' "$1" | tr - _)"; }
hashes_build() { # → $TMP/hashes
    local spec f v
    printf '# FENIKS: skróty SHA-256 kluczy API — <klient> <sha256 klucza> <zakresy>;' > "$TMP/hashes"
    printf ' plik pochodny z scripts/init-secrets.sh\n' >> "$TMP/hashes"
    for spec in $API_CLIENTS; do
        f=$(api_file "${spec%%=*}")
        v=$(cat "$OUT/$f")
        case $v in *[!0-9a-f]*) die "$f: oczekiwano 64 małych znaków szesnastkowych" ;; esac
        [ ${#v} -eq 64 ] || die "$f: oczekiwano 64 małych znaków szesnastkowych"
        printf '%s %s %s\n' "${spec%%=*}" "$(printf '%s' "$v" | openssl dgst -sha256 | awk '{ print $NF }')" \
            "${spec#*=}" >> "$TMP/hashes"
    done
}
if [ -e "$OUT/api_key_hashes" ]; then
    for spec in $API_CLIENTS; do
        f=$(api_file "${spec%%=*}")
        [ -s "$OUT/$f" ] || die "brak $f przy istniejącym api_key_hashes — usuń api_key_hashes i uruchom ponownie"
    done
    hashes_build
    cmp -s "$TMP/hashes" "$OUT/api_key_hashes" \
        || die "api_key_hashes nie odpowiada kluczom API — usuń go i uruchom ponownie, potem zrestartuj usługę zamówień"
else
    for spec in $API_CLIENTS; do
        put "$(api_file "${spec%%=*}")" "$(rnd 32)"
    done
    hashes_build
    mv "$TMP/hashes" "$OUT/api_key_hashes"
    created="$created api_key_hashes"
fi

# ------------------------------------------------------------------ kontrola i uprawnienia
for f in $PASSWORDS $S3_FILES s3_identities.json api_key_hashes; do
    [ -s "$OUT/$f" ] || die "$f jest pusty — usuń go i uruchom skrypt ponownie"
done
find "$OUT" -type d -exec chmod 0700 {} +
find "$OUT" -type f -exec chmod 0600 {} +
chmod 0644 "$OUT"/pki/*.crt
for f in $PUBLIC; do
    chmod 0644 "$OUT/$f"
done

if [ -n "$created" ]; then
    log "utworzono:"
    for f in $created; do printf '  %s\n' "$f"; done
else
    log "wszystkie pliki już są — bez zmian"
fi
case " $created " in
    *" repo_cipher_pass "*) log "nowe hasło szyfrowania kopii (repo_cipher_pass) — depozyt: dokument 05, rozdział 5" ;;
esac
log "katalog sekretów: $OUT (katalogi 0700, pliki 0600, czytane w kontenerach bez roota — 0644)"
