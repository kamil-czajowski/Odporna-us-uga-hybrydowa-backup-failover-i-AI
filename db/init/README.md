# Inicjalizacja bazy głównej (`db-primary`)

Katalog jest montowany do `/docker-entrypoint-initdb.d` usługi `db-primary`. Obraz `postgres` uruchamia pliki `*.sh` i `*.sql` **jeden raz**, przy pustym wolumenie danych, w kolejności nazw (ten plik pomija). Replika (`db-replica`) nie uruchamia skryptów — klonuje bazę główną razem z rolami i schematem.

| Plik | Zawartość | Zadanie (właściciel) |
|---|---|---|
| `10-roles.sh` | role `app_rw`, `replicator`, `monitoring`, `dr_operator` z hasłami z `/run/feniks/*_password` (SCRAM-SHA-256); uprawnienia `app_rw` do tabel z `20-schema.sql` przez `ALTER DEFAULT PRIVILEGES`, `pg_promote()` dla `dr_operator` w bazie `postgres` (docs/05, rozdział 4) | US-29 (Security) |
| `20-schema.sql` | schemat usługi zamówień | US-10 (Lider) |
| `21-api-keys.sql` | tabela `api_keys` (skróty SHA-256 kluczy API, zakresy, `revoked_at`); `app_rw` tylko `SELECT` — wymaga roli `app_rw` z `10-roles.*` | US-12 (Security) |
| `22-api-keys.sh` | wczytuje skróty kluczy z `/run/feniks/api_key_hashes` (sekret `api_key_hashes`, format w nagłówku skryptu); bez pliku — ostrzeżenie i dalsza inicjalizacja. Plik musi mieć prawo wykonania: na Docker Desktop (macOS) skrypt bez niego przerywa inicjalizację | US-12 (Security) |
| `23-heartbeats.sql` | tabela `heartbeats` — zapisy kontrolne `rpo-probe` (`run_id`, `seq`, czas wysłania, ośrodek, czas zatwierdzenia) do pomiaru RTO/RPO (dokument 06, rozdział 8) | US-44 (AI/Monitoring) |
| `30-replication.sql` | fizyczny slot `dr_slot` dla repliki, z rezerwacją WAL od chwili utworzenia (repliki jeszcze nie ma); limit zatrzymanego WAL — `max_slot_wal_keep_size` w `db/config/postgresql.conf` | US-20 (DevOps) |

Stan 09.12.2026: są wszystkie pliki — role (US-29), schemat (US-10), klucze API (US-12) i slot (US-20). Wolumen danych założony wcześniej (role z dawnego zastępstwa w `tests/infra/lab/bootstrap.sh`) wymaga `docker compose down -v`, żeby role powstały z `10-roles.sh`.

Sekrety są w kontenerze w `/run/feniks/` (kopię z `/run/secrets` robi `db/image/feniks-entrypoint.sh`, właściciel `postgres`, prawa 0600). Zmiana skryptów wymaga nowego wolumenu: `docker compose down -v` usuwa dane.
