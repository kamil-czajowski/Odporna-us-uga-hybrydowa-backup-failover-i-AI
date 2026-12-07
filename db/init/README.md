# Inicjalizacja bazy głównej (`db-primary`)

Katalog jest montowany do `/docker-entrypoint-initdb.d` usługi `db-primary`. Obraz `postgres` uruchamia pliki `*.sh` i `*.sql` **jeden raz**, przy pustym wolumenie danych, w kolejności nazw (ten plik pomija). Replika (`db-replica`) nie uruchamia skryptów — klonuje bazę główną razem z rolami i schematem.

| Plik | Zawartość | Zadanie (właściciel) |
|---|---|---|
| `10-roles.*` | role `app_rw`, `replicator`, `monitoring`, `dr_operator` z hasłami z `/run/feniks/*_password` (docs/05, rozdział 4) | US-29 (Security) |
| `20-schema.sql` | schemat usługi zamówień | US-10 (Lider) |
| `30-replication.sql` | fizyczny slot `dr_slot` dla repliki | US-20 (DevOps) |

Sekrety są w kontenerze w `/run/feniks/` (kopię z `/run/secrets` robi `db/image/feniks-entrypoint.sh`, właściciel `postgres`, prawa 0600). Zmiana skryptów wymaga nowego wolumenu: `docker compose down -v` usuwa dane.
