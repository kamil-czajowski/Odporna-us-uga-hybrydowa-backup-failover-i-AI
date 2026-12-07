# PostgreSQL 18 + pgBackRest z repozytorium PGDG — obraz usług db-primary i db-replica (C04, C07).
# Przeniesiony z poc/images/postgres-pgbackrest/ (PoC zostaje bez zmian, żeby dało się go powtórzyć).
# Obraz bazowy przypięty do wersji i digestu indeksu wieloarchitekturowego (amd64, arm64) — docs/12.
FROM postgres:18.7@sha256:64c8b0d31e4ab6ea665e8426ea406a94bf52de3c05b3a4a8bf713704eefa9328

# Wymaganie projektu: pgBackRest >= 2.60 (dokumenty 05 i 12) — sprawdzane przy budowaniu.
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends pgbackrest ca-certificates; \
    rm -rf /var/lib/apt/lists/*; \
    v="$(pgbackrest version | awk '{print $2}')"; \
    dpkg --compare-versions "$v" ge 2.60 || { echo "pgBackRest $v < 2.60"; exit 1; }; \
    install -d -m 0750 -o postgres -g postgres \
        /var/log/pgbackrest /var/lib/pgbackrest /var/spool/pgbackrest /etc/pgbackrest/conf.d

COPY feniks-entrypoint.sh /usr/local/bin/feniks-entrypoint.sh
RUN chmod 0755 /usr/local/bin/feniks-entrypoint.sh

LABEL feniks.lab="true" \
      org.opencontainers.image.title="feniks/postgres-pgbackrest"

ENTRYPOINT ["feniks-entrypoint.sh"]
CMD ["postgres"]
