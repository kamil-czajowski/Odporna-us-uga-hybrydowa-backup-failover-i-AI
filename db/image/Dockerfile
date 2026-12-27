# PostgreSQL 18 + pgBackRest z repozytorium PGDG oraz supercronic — obraz usług db-primary,
# db-replica i backup-scheduler (C04, C07, C05). Przeniesiony z poc/images/postgres-pgbackrest/
# (PoC zostaje bez zmian, żeby dało się go powtórzyć).
# Obraz bazowy przypięty do wersji i digestu indeksu wieloarchitekturowego (amd64, arm64) — docs/12.
FROM postgres:18.7@sha256:64c8b0d31e4ab6ea665e8426ea406a94bf52de3c05b3a4a8bf713704eefa9328

# supercronic — harmonogram kopii w backup-scheduler (US-22). Wydanie przypięte do wersji i sumy
# SHA-256 pliku dla każdej architektury (skróty z metadanych wydania w GitHub, zgodne z sumami SHA-1
# z opisu wydania). TARGETARCH ustawia BuildKit; bez niego architektura z dpkg.
ARG SUPERCRONIC_VERSION=v0.2.52
ARG SUPERCRONIC_SHA256_AMD64=e618162b8c48b42027460defcfebf68349011c99c65e263a9965623a035be48f
ARG SUPERCRONIC_SHA256_ARM64=24b5a952bd025cb4d49f900b9c68e3d7c525e155296b08457cb9bc6514be2a1d
ARG TARGETARCH

# Wymaganie projektu: pgBackRest >= 2.60 (dokumenty 05 i 12) — sprawdzane przy budowaniu.
# curl jest potrzebny tylko do pobrania supercronic i nie zostaje w obrazie.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends pgbackrest ca-certificates curl; \
    v="$(pgbackrest version | awk '{print $2}')"; \
    dpkg --compare-versions "$v" ge 2.60 || { echo "pgBackRest $v < 2.60"; exit 1; }; \
    arch="${TARGETARCH:-$(dpkg --print-architecture)}"; \
    case "$arch" in \
        amd64) sha="$SUPERCRONIC_SHA256_AMD64" ;; \
        arm64) sha="$SUPERCRONIC_SHA256_ARM64" ;; \
        *) echo "supercronic: nieobsługiwana architektura $arch"; exit 1 ;; \
    esac; \
    curl -fsSL -o /usr/local/bin/supercronic \
        "https://github.com/aptible/supercronic/releases/download/${SUPERCRONIC_VERSION}/supercronic-linux-${arch}"; \
    echo "${sha}  /usr/local/bin/supercronic" | sha256sum -c -; \
    chmod 0755 /usr/local/bin/supercronic; \
    apt-get purge -y --auto-remove curl; \
    rm -rf /var/lib/apt/lists/*; \
    install -d -m 0750 -o postgres -g postgres \
        /var/log/pgbackrest /var/lib/pgbackrest /var/spool/pgbackrest /etc/pgbackrest/conf.d; \
    install -d -m 0755 -o postgres -g postgres /var/lib/feniks-metrics

COPY feniks-entrypoint.sh /usr/local/bin/feniks-entrypoint.sh
RUN chmod 0755 /usr/local/bin/feniks-entrypoint.sh

LABEL feniks.lab="true" \
      org.opencontainers.image.title="feniks/postgres-pgbackrest"

ENTRYPOINT ["feniks-entrypoint.sh"]
CMD ["postgres"]
