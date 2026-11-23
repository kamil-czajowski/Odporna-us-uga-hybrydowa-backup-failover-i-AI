# Dowód wykonalności (PoC) — kod

Kod trzech dowodów wykonalności opisanych w [dokumencie 13](../docs/13-dowod-wykonalnosci.md). Każdy PoC jest samodzielny: sam generuje sekrety i certyfikaty, uruchamia środowisko w Dockerze, prowadzi scenariusz, zapisuje dowody do [`evidence/poc/`](../evidence/poc/) i sprząta po sobie.

| Katalog | PoC | Co sprawdza | Czas |
|---|---|---|---|
| [`poc1-replikacja/`](poc1-replikacja/) | PoC-1 | replikacja PostgreSQL przez tunel (Toxiproxy) z TLS `verify-full`, awaria bazy głównej, promocja repliki rolą `dr_operator`, utracone zapisy | ok. 2 min (3 przebiegi) |
| [`poc2-kopie-s3/`](poc2-kopie-s3/) | PoC-2 | pgBackRest → SeaweedFS (S3 przez HTTPS): szyfrowanie, wersjonowanie, Object Lock, rozdział kluczy, odtworzenie PITR po incydencie | ok. 1 min |
| [`poc3-ai/`](poc3-ai/) | PoC-3 | wczesne ostrzeganie na danych syntetycznych: metoda progowa B0 kontra model M1 | ok. 4–5 min (`--quick`: 25 s) |

## Wymagania

- Docker z Compose v2 (sprawdzone: Docker 29.7, Compose 5.3, macOS arm64) i ok. 2 GB pamięci dla Dockera;
- Python 3.9+ — PoC-1 i PoC-2 używają **tylko biblioteki standardowej**; PoC-3 instaluje swoje zależności do `poc/poc3-ai/.venv`;
- dostęp do Internetu przy pierwszym uruchomieniu (obrazy: `postgres:18`, `chrislusf/seaweedfs:4.54`, `ghcr.io/shopify/toxiproxy:2.13.0`, `amazon/aws-cli:2.42.1` i pakiet `pgbackrest` z repozytorium PGDG).

## Uruchomienie

Z katalogu głównego repozytorium:

```bash
python3 poc/poc1-replikacja/run_poc1.py
```

```bash
python3 poc/poc2-kopie-s3/run_poc2.py
```

Opcje: `--keep` zostawia środowisko do oględzin, `--rebuild` przebudowuje obraz PostgreSQL + pgBackRest; PoC-1 ma też `--runs`, `--load`, `--latency`, `--jitter` (`--help` pokazuje wszystkie). Kod wyjścia 0 oznacza spełnienie wszystkich kryteriów.

Eksperyment z ustaleniem bezpieczeństwa T-22 (API filera SeaweedFS omija Object Lock przy domyślnej konfiguracji):

```bash
bash poc/poc2-kopie-s3/eksperyment-filer.sh
```

PoC-3: instrukcja w [`poc3-ai/README.md`](poc3-ai/README.md).

## Co powstaje lokalnie (i nie trafia do Git)

| Ścieżka | Zawartość |
|---|---|
| `poc/*/.secrets/` | losowe hasła ról PostgreSQL, klucze S3 tożsamości, hasło szyfrowania repozytorium pgBackRest (pliki 0600, katalog 0700) |
| `poc/*/.pki/` | lokalne CA i certyfikaty serwerów (ECDSA P-256, 30 dni) — generowane w kontenerze, bez openssl na hoście |
| `evidence/poc/PoC-n/<znacznik czasu>/` | dowody PoC-1 i PoC-2: `podsumowanie.md`, `wyniki.json`, logi, `SHA256SUMS` — **to trafia do Git**; sekrety są z nich automatycznie wycinane (`<REDACTED>`). PoC-3 zapisuje do `evidence/poc/PoC-3/` |
| `poc/poc3-ai/.venv/` | wirtualne środowisko Pythona dla PoC-3 |

Sekrety nie trafiają do zmiennych środowiskowych kontenerów: nakładka [`images/postgres-pgbackrest/feniks-entrypoint.sh`](images/postgres-pgbackrest/feniks-entrypoint.sh) kopiuje je z `/run/secrets` do `/run/feniks` (właściciel `postgres`, 0600), a poświadczenia pgBackRest zapisuje do pliku `conf.d` z prawami 0600.

## Struktura

```text
poc/
├── common/
│   ├── lib.py                   # wspólne funkcje: docker compose, sekrety, PKI, dowody z SHA-256
│   └── pki.sh                   # lokalne CA i certyfikaty z aliasami SAN (uruchamiane w kontenerze)
├── images/postgres-pgbackrest/  # obraz PostgreSQL 18 + pgBackRest (PGDG), nakładka na entrypoint
├── poc1-replikacja/
│   ├── compose.yaml             # db-primary, vpn-link, db-replica, rpo-probe, dr-ops; sieci N04–N08
│   ├── config/                  # postgresql.conf, pg_hba (Edge i DR), proxy Toxiproxy
│   ├── scripts/                 # inicjalizacja ról, start repliki (pg_basebackup), sonda RPO
│   └── run_poc1.py              # scenariusz: testy TLS, awaria, promocja, pomiary
├── poc2-kopie-s3/
│   ├── compose.yaml             # object-storage, vpn-link, db-primary, backup-verifier, s3-tools
│   ├── config/                  # postgresql.conf, pg_hba, pgBackRest (Edge i weryfikator), proxy
│   ├── run_poc2.py              # scenariusz: bucket z Object Lock, kopia, incydent, PITR, testy
│   └── eksperyment-filer.sh     # ustalenie T-22
└── poc3-ai/                     # potok danych syntetycznych i modeli (PoC-3)
```

Nazwy usług, sieci i przepływów odpowiadają [dokumentowi 03](../docs/03-architektura.md), żeby kod PoC dało się przenieść do docelowego `docker-compose.yml` w Sprincie 1.

## Sprzątanie i typowe problemy

- Środowisko zostawione opcją `--keep` usuwa `docker compose -p feniks-poc1 -f poc/poc1-replikacja/compose.yaml down -v` (dla PoC-2: `feniks-poc2` i `poc/poc2-kopie-s3/compose.yaml`).
- Wszystkie kontenery PoC mają etykietę `feniks.lab=true`; skrypty działają wyłącznie na nich.
- **Port 8475 zajęty** (API Toxiproxy w PoC-1, tylko 127.0.0.1) — zmień mapowanie w `poc1-replikacja/compose.yaml` i stałą `TOXI_API` w `run_poc1.py`.
- **Kolizja podsieci 10.207.4–8.0/24** z siecią lokalną lub VPN — zmień podsieci w `poc1-replikacja/compose.yaml` i odpowiadające adresy w `config/pg_hba-*.conf` (PoC-1 ogranicza replikację do adresów tunelu, więc podsieci są stałe).
- Testy tylko na własnym, izolowanym laboratorium; dane wyłącznie syntetyczne.
