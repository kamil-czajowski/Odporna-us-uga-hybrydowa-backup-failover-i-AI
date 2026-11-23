#!/usr/bin/env bash
# Laboratoryjne PKI dla PoC: lokalne CA i certyfikaty serwerów (ECDSA P-256, ważność 30 dni).
# Uruchamiane w kontenerze przez poc/common/lib.py, więc nie wymaga openssl na hoście.
#
# Użycie: pki.sh <katalog> <nazwa>=<SAN1>,<SAN2>,... [<nazwa>=<SAN>...]
#   pierwszy SAN trafia też do CN; wszystkie SAN to nazwy DNS (aliasy sieci Dockera)
set -euo pipefail

out=$1
shift
umask 077
mkdir -p "$out"

if [ ! -f "$out/ca.key" ]; then
    openssl ecparam -name prime256v1 -genkey -noout -out "$out/ca.key"
    openssl req -x509 -new -key "$out/ca.key" -sha256 -days 30 \
        -subj "/O=FENIKS lab/CN=FENIKS Lab CA (PoC)" \
        -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -out "$out/ca.crt"
fi

for spec in "$@"; do
    name=${spec%%=*}
    sans=${spec#*=}
    san_ext=$(printf '%s' "$sans" | sed -e 's/^/DNS:/' -e 's/,/,DNS:/g')
    openssl ecparam -name prime256v1 -genkey -noout -out "$out/$name.key"
    openssl req -new -key "$out/$name.key" -subj "/O=FENIKS lab/CN=${sans%%,*}" -out "$out/$name.csr"
    printf 'subjectAltName=%s\nbasicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n' \
        "$san_ext" > "$out/$name.ext"
    openssl x509 -req -in "$out/$name.csr" -CA "$out/ca.crt" -CAkey "$out/ca.key" -CAcreateserial \
        -days 30 -sha256 -extfile "$out/$name.ext" -out "$out/$name.crt" 2>/dev/null
    rm -f "$out/$name.csr" "$out/$name.ext"
    echo "certyfikat $name: $san_ext"
done

chmod 0644 "$out"/*.crt
