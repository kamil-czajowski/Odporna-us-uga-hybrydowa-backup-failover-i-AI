#!/usr/bin/env bash
# Nakładka na docker-entrypoint.sh obrazu postgres (przeniesiona z PoC).
#
# 1. Pliki z /run/secrets (bind mount z hosta, zwykle root:root 0600) kopiuje do /run/feniks
#    z właścicielem postgres i prawami 0600 — serwer PostgreSQL i pgBackRest działają jako postgres,
#    a na Linuksie nie odczytałyby pliku należącego do innego użytkownika.
# 2. Poświadczenia S3 i hasło szyfrowania repozytorium pgBackRest zapisuje do pliku conf.d (0600),
#    a nie do zmiennych środowiskowych, które widać w `docker inspect`.
set -euo pipefail

if [ "$(id -u)" = 0 ] && [ -d /run/secrets ]; then
    install -d -m 0700 -o postgres -g postgres /run/feniks
    for f in /run/secrets/*; do
        [ -f "$f" ] || continue
        install -m 0600 -o postgres -g postgres "$f" "/run/feniks/$(basename "$f")"
    done

    if [ -f /run/feniks/s3_key ] && [ -f /run/feniks/s3_key_secret ] && [ -f /run/feniks/repo_cipher_pass ]; then
        install -d -m 0750 -o postgres -g postgres /etc/pgbackrest/conf.d
        (
            umask 077
            {
                echo "[global]"
                echo "repo1-s3-key=$(cat /run/feniks/s3_key)"
                echo "repo1-s3-key-secret=$(cat /run/feniks/s3_key_secret)"
                echo "repo1-cipher-pass=$(cat /run/feniks/repo_cipher_pass)"
            } > /etc/pgbackrest/conf.d/secrets.conf
        )
        chown postgres:postgres /etc/pgbackrest/conf.d/secrets.conf
    fi
fi

exec docker-entrypoint.sh "$@"
