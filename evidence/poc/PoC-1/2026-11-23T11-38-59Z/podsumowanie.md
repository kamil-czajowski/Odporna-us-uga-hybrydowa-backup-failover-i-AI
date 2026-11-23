# PoC-1 — replikacja przez tunel z pełnym TLS i promocja repliki

**Wynik: SUKCES** · data: 2026-11-23T11:38:59.084Z · przebiegi: 3/3 · opóźnienie WAN (Toxiproxy): 20 ms ± 5 ms · obciążenie: zapis co 100 ms przez 20 s

Plik wygenerowany automatycznie przez `poc/poc1-replikacja/run_poc1.py`. Surowe dane: `wyniki.json`, logi: `przebieg-N/`, sumy kontrolne: `SHA256SUMS`.

## Kryteria sukcesu (dokument 13)

| Kryterium | Spełnione |
|---|---|
| replikacja przez proxy z sslmode=verify-full | tak |
| promocja ≤ 10 s | tak |
| zapis po promocji działa | tak |
| czas i liczba utraconych wierszy zapisane | tak |
| testy TLS, segmentacji i uprawnień zaliczone | tak |
| wszystkie przebiegi ukończone | tak |

## Pomiary

| Miara | min | mediana | max |
|---|---|---|---|
| Promocja `pg_promote(true, 60)` — po stronie klienta, z połączeniem TLS [s] | 0.17 | 0.171 | 0.177 |
| Promocja — po stronie serwera, z logu (żądanie → gotowość) [s] | 0.013 | 0.014 | 0.014 |
| Awaria (`docker kill`) → pierwszy udany zapis na nowej bazie głównej [s] | 0.315 | 0.322 | 0.338 |
| Utracone zapisy potwierdzone klientowi [szt.] | 0 | 0 | 0 |
| Okno utraty danych [ms] | 0 | 0 | 0 |
| Opóźnienie replikacji pod obciążeniem — replay lag [s] | 0.016 | 0.02 | 0.029 |
| Opóźnienie replikacji pod obciążeniem [bajty WAL] | 0 | 0 | 184 |

Czas „awaria → pierwszy zapis” obejmuje zapis stanu repliki, promocję i test dymny wykonane natychmiast po awarii przez skrypt. **Nie obejmuje** wykrycia awarii (alert) ani decyzji operatora — te wchodzą do RTO całkowitego mierzonego w teście DR-01 (dokument 06). Czasy zawierają narzut `docker exec` (ok. 0,1 s na wywołanie).

## Testy bezpieczeństwa

| Test | Opis | Oczekiwane | Zaliczony |
|---|---|---|---|
| TLS-01 | replikacja przez tunel z verify-full (kontrola pozytywna) | sukces | tak |
| TLS-02 | replikacja bez TLS — pg_hba dopuszcza tylko hostssl | odmowa: „no encryption” | tak |
| TLS-03 | połączenie po adresie IP — nazwa spoza SAN certyfikatu | odmowa: „does not match host name” | tak |
| TLS-04 | zaufanie do publicznych CA zamiast lokalnego CA projektu | odmowa: „certificate verify failed” | tak |
| SEG-01 | replikacja spoza tunelu (z net-edge-data) — odrzucona przez pg_hba | odmowa: „no pg_hba.conf entry for replication connection” | tak |
| SEG-02 | z warstwy danych DR nie ma ścieżki do tunelu ani do Edge | odmowa: „could not translate host name” | tak |
| PRIV-01 | dr_operator: promocja repliki (pg_promote) — dozwolona | sukces | tak |
| PRIV-02 | dr_operator: dostęp do bazy danych biznesowych orders — zabroniony | odmowa: „no pg_hba.conf entry” | tak |
| PRIV-03 | dr_operator: odczyt katalogu haseł pg_authid — zabroniony | odmowa: „permission denied” | tak |

Tabela z przebiegu 1 (wyniki wszystkich przebiegów: `wyniki.json`; zaliczone łącznie: 27/27).

## Stan replikacji przed awarią (przebieg 1)

- `pg_stat_replication` (Edge): stan `streaming`, tryb `async`, klient `10.207.5.20` (adres proxy `vpn-link` w N05), TLS: `True`, `TLSv1.3`, `TLS_AES_256_GCM_SHA384`.
- `pg_stat_wal_receiver` (DR): stan `streaming`, nadawca `edge-db.vpn:15432`, slot `dr_slot`.
- Połączenie repliki: `user=replicator passfile=/run/feniks/replicator.pgpass channel_binding=prefer dbname=replication host=edge-db.vpn port=15432 application_name=db-replica fallback_application_name=walreceiver sslmode=verify-full sslnegotiation=postgres sslcompression=0 sslcertmode=allow sslrootcert=/run/feniks/ca.crt sslsni=1 ssl_min_protocol_version=TLSv1.2 gssencmode=prefer krbsrvname=postgres gssdelegation=0 target_session_attrs=any load_balance_hosts=disable`

## Przebiegi

| # | Status | Promocja [s] | Awaria → zapis [s] | Potwierdzone | Utracone | Oś czasu po promocji |
|---|---|---|---|---|---|---|
| 1 | ukończony | 0.171 | 0.338 | 207 | 0 | 00000002 |
| 2 | ukończony | 0.177 | 0.322 | 207 | 0 | 00000002 |
| 3 | ukończony | 0.17 | 0.315 | 207 | 0 | 00000002 |

## Środowisko

- data_utc: 2026-11-23T11:38:59.084Z
- host_os: Darwin 27.0.0 (arm64)
- python: 3.13.12
- docker_server: 29.7.2
- docker_compose: 5.3.1
- docker_cpus_mem: 10 CPU, 8321515520 B RAM
- obraz `feniks/postgres-pgbackrest:poc`: `sha256:e2c11753b747a995bb80c8432e5e9b8308dd0803464edc9627330f936e879b39`
- obraz `ghcr.io/shopify/toxiproxy:2.13.0`: `sha256:5d3dae09bc185dcc5ff6cf43abf6062a4a720aff0c4306a471e773acdcd107aa`
- obraz `postgres:18`: `sha256:eb63372c1e05c755f55fa30cbd07aecc443676fc6c0fa90b9002d01537841e1a`
- pgBackRest w obrazie: pgBackRest 2.60.1

