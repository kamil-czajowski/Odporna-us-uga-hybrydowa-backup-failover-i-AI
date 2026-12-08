-- Fizyczny slot replikacji dla db-replica (US-20, dokument 06, rozdział 4).
-- Tworzony raz, przy inicjalizacji pustego wolumenu bazy głównej. Drugi argument (true) rezerwuje
-- WAL od razu — zanim replika połączy się pierwszy raz (pg_basebackup --slot=dr_slot w
-- db/scripts/replica-start.sh), nic nie przepadnie. Górną granicę zatrzymanego WAL wyznacza
-- max_slot_wal_keep_size w db/config/postgresql.conf; po jej przekroczeniu replika nadrabia
-- z archiwum pgBackRest (restore_command).
SELECT pg_create_physical_replication_slot('dr_slot', true)
WHERE NOT EXISTS (SELECT 1 FROM pg_replication_slots WHERE slot_name = 'dr_slot');
