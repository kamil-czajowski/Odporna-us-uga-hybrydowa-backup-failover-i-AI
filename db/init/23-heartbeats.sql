-- Zapisy kontrolne rpo-probe (US-44; dokument 06, rozdział 8 — metodyka RTO/RPO).
-- Sonda wysyła przez bramę POST /api/v1/heartbeat z rosnącym numerem `seq` w ramach jednego
-- przebiegu (`run_id` — nowy przy każdym starcie sondy). Zapis jest potwierdzony, gdy sonda dostanie
-- 2xx, czyli po zatwierdzeniu transakcji. Po awarii porównujemy potwierdzone zapisy z log sondy
-- z wierszami tej tabeli w bazie, która przejęła ruch: brakujące wiersze to utracone zapisy (RPO).
-- Uprawnienia app_rw (SELECT, INSERT, UPDATE) nadaje ALTER DEFAULT PRIVILEGES z 10-roles.sh.
CREATE TABLE heartbeats (
    run_id       text        NOT NULL CHECK (run_id ~ '^[A-Za-z0-9._:-]{1,64}$'),
    seq          bigint      NOT NULL CHECK (seq > 0),
    sent_at      timestamptz NOT NULL,                      -- zegar sondy (kontener, zegar hosta)
    site         text        NOT NULL,                      -- ośrodek, który przyjął zapis
    committed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (run_id, seq)
);
