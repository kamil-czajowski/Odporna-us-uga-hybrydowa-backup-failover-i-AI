# Obraz PoC: PostgreSQL 18 + pgBackRest z repozytorium PGDG.
# W Sprincie 1 obraz przechodzi do db/ i zostaje przypięty do digestu (dokument 12).
FROM postgres:18

# pgBackRest z repozytorium PGDG (już skonfigurowanego w obrazie postgres).
# Wymaganie projektu: wersja >= 2.60 (dokumenty 05 i 12) — sprawdzane przy budowaniu.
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
      org.opencontainers.image.title="feniks/postgres-pgbackrest (PoC)"

ENTRYPOINT ["feniks-entrypoint.sh"]
CMD ["postgres"]
