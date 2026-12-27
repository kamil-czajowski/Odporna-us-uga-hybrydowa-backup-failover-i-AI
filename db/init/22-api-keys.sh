#!/usr/bin/env bash
# Klucze API klientów (US-12; dokument 05, rozdział 3): wczytuje skróty SHA-256 kluczy z sekretu
# api_key_hashes do tabeli api_keys (21-api-keys.sql). Same klucze (pliki api_key_loadgen,
# api_key_rpo_probe) dostają wyłącznie klienci — baza i aplikacja znają tylko skróty.
#
# Uruchamia go obraz postgres jeden raz, przy inicjalizacji pustego wolumenu db-primary, jako
# użytkownik postgres. Sekret leży w /run/feniks (kopia z /run/secrets z właścicielem postgres —
# db/image/feniks-entrypoint.sh). Inny plik wskazuje zmienna FENIKS_API_KEY_HASHES_FILE (testy).
#
# Format pliku — wspólny z generatorem sekretów; jedna linia na klienta, pola rozdzielone spacjami:
#   <klient> <SHA-256 klucza: 64 małe znaki szesnastkowe> <zakresy rozdzielone przecinkami>
# np. „loadgen <skrót> orders:read,orders:write” i „rpo-probe <skrót> probe:write”.
# Linie zaczynające się od # to komentarze; puste linie i białe znaki na brzegach (także CR) pomijamy.
#
#   - brak pliku → ostrzeżenie i kod 0: baza powstaje bez kluczy, API odpowiada 401 każdemu klientowi;
#   - linia w złym formacie → ostrzeżenie z numerem linii i pominięcie linii. Treści linii nie
#     wypisujemy (pomyłkowo mógłby to być sam klucz). Nie przerywamy też inicjalizacji: po
#     przerwanej inicjalizacji obraz postgres nie uruchamia skryptów ponownie, a dalsze (np. slot
#     replikacji z 30-replication.sql) by się nie wykonały;
#   - klient lub skrót, które już są w tabeli, zostają bez zmian (ON CONFLICT DO NOTHING).

# Całość w podpowłoce: obraz postgres plik *.sh bez prawa wykonania wczytuje poleceniem `.`,
# a wtedy `exit` albo `set -u` działałyby w samym docker-entrypoint.sh.
(
    set -euo pipefail
    FILE=${FENIKS_API_KEY_HASHES_FILE:-/run/feniks/api_key_hashes}
    log() { printf '[22-api-keys] %s\n' "$*"; }
    warn() { printf '[22-api-keys] OSTRZEŻENIE: %s\n' "$*" >&2; }

    if [ ! -f "$FILE" ]; then
        warn "brak pliku $FILE (sekret api_key_hashes) — baza bez kluczy API, API odpowie 401 każdemu klientowi"
        exit 0
    fi

    n=0 added=0 unchanged=0 bad=0
    while IFS= read -r line || [ -n "$line" ]; do
        n=$((n + 1))
        line=${line//$'\r'/}  # pliki z Windows (CRLF)
        read -r client sha scopes extra <<<"$line" || true
        case $client in
            '' | '#'*) continue ;;  # pusta linia albo komentarz
        esac
        if [ -n "$extra" ] \
            || ! [[ $client =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ ]] \
            || ! [[ $sha =~ ^[0-9a-f]{64}$ ]] \
            || ! [[ $scopes =~ ^[A-Za-z0-9:._*,-]+$ ]]; then
            warn "linia $n: zły format (oczekiwano: <klient> <sha256 hex> <zakresy>) — pominięta"
            bad=$((bad + 1))
            continue
        fi
        # Wartości trafiają do SQL jako zmienne psql (:'…'), czyli zawsze jako cytowane literały.
        res=$(psql -X -q -tA -v ON_ERROR_STOP=1 --no-password \
            --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
            -v client="$client" -v sha="$sha" -v scopes="$scopes" <<'SQL'
-- skróty kluczy nie trafiają do logu serwera (log_statement = 'mod' w postgresql.conf)
SET log_statement = 'none';
SET log_min_error_statement = 'panic';
SET log_min_duration_statement = -1;
INSERT INTO api_keys (client, key_sha256, scopes)
VALUES (:'client', :'sha', string_to_array(:'scopes', ','))
ON CONFLICT DO NOTHING
RETURNING client;
SQL
        )
        if [ -n "$res" ]; then
            log "klucz klienta $client dodany (zakresy: $scopes)"
            added=$((added + 1))
        else
            log "klient $client albo ten skrót już jest w api_keys — bez zmian"
            unchanged=$((unchanged + 1))
        fi
    done <"$FILE"

    log "gotowe: dodane $added, bez zmian $unchanged, pominięte linie $bad"
    if [ $((added + unchanged)) -eq 0 ]; then
        warn "$FILE nie zawiera poprawnych wpisów — API odpowie 401 każdemu klientowi"
    fi
)
