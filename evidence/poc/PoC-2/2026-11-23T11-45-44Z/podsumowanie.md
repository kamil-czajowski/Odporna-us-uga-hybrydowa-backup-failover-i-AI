# PoC-2 — pgBackRest → SeaweedFS: kopie szyfrowane, niezmienne, odtworzenie PITR

**Wynik: SUKCES** · data: 2026-11-23T11:45:13.526Z · testy: 17/17

Plik wygenerowany automatycznie przez `poc/poc2-kopie-s3/run_poc2.py`. Surowe dane: `wyniki.json`, logi pgBackRest i PostgreSQL: `logi/`, sumy kontrolne: `SHA256SUMS`.

## Kryteria sukcesu (dokument 13 + PITR z runbooka RB-02)

| Kryterium | Spełnione |
|---|---|
| kopia i odtworzenie działają z SeaweedFS | tak |
| PITR przywraca stan sprzed incydentu (suma kontrolna = stan przed, ≠ stan po incydencie) | tak |
| bucket z wersjonowaniem i Object Lock (GOVERNANCE) | tak |
| zablokowanej wersji nie da się trwale usunąć kluczem zapisu | tak |
| dane w magazynie są zaszyfrowane | tak |
| rozdział uprawnień kluczy (zapis / odczyt / break-glass) | tak |
| pgbackrest verify bez błędów | tak |
| pg_amcheck bez błędów na odtworzonej bazie | tak |

## Pomiary

| Miara | Wartość |
|---|---|
| Rozmiar bazy `orders` (51 000 wierszy przed incydentem) | 12 MB |
| Kopia pełna: dane w klastrze → w repozytorium (zstd + AES-256-CBC) | 34.6 MiB → 4.7 MiB |
| `stanza-create` przez tunel [s] | 0.3 |
| `check` (test archiwizacji WAL) [s] | 0.2 |
| Kopia pełna [s] | 1.48 |
| PITR: `pgbackrest restore` kluczem odczytu [s] | 0.85 |
| PITR: odtworzenie WAL do T_target i promocja [s] | 0.27 |
| **PITR razem (od startu odtwarzania do bazy gotowej do zapisu)** [s] | **1.12** |

Czasy dotyczą małej bazy laboratoryjnej i nie obejmują wykrycia incydentu ani wyznaczenia T_target z logów — to mierzy test DR-02 (dokument 06).

## Dane: sumy kontrolne

| Stan | Wiersze | MD5 całej tabeli |
|---|---|---|
| po załadowaniu (przed kopią pełną) | 50000 | `b67326ab9e84035d934b714d59eb47cf` |
| przed incydentem (zmiany po kopii — tylko w WAL) | 51000 | `20c478f1fc86d748914c4f9c7f3ede5a` |
| po incydencie S6 (UPDATE co 3., DELETE co 5. zamówienia) | 40800 | `e0c70cdab471943cef2cf39f90a8d27d` |
| **po odtworzeniu do T_target = 2026-11-23 11:45:32.674621+00** | **51000** | `20c478f1fc86d748914c4f9c7f3ede5a` |

## Testy niezmienności, uprawnień i szyfrowania

| Test | Opis | Oczekiwane | Zaliczony |
|---|---|---|---|
| S3-TLS-01 | brama S3 nie obsługuje zwykłego HTTP (tylko HTTPS) | odmowa | tak |
| S3-SEG-01 | wewnętrzne API SeaweedFS (filer, master, volume, gRPC) niedostępne z sieci — tylko brama S3 | odmowa połączenia (kod curl 7) | tak |
| IAM-01 | klucz zapisu nie zakłada bucketów | odmowa | tak |
| IAM-02 | klucz zapisu nie zmienia konfiguracji Object Lock | odmowa | tak |
| IMM-01 | klucz zapisu: trwałe usunięcie zablokowanej wersji pliku kopii | odmowa | tak |
| IMM-02 | klucz zapisu: usunięcie wersji z obejściem GOVERNANCE (bypass) | odmowa | tak |
| IMM-03 | klucz zapisu: skrócenie retencji zablokowanej wersji | odmowa | tak |
| IMM-04 | klucz zapisu: nadpisanie obiektu tworzy nową wersję (dozwolone) | sukces | tak |
| IMM-05 | klucz zapisu: usunięcie bez wersji tworzy tylko znacznik usunięcia (dozwolone) | sukces | tak |
| IMM-06 | po nadpisaniu i usunięciu pierwotna wersja nadal jest do odczytu | treść „kanarek-v1” | tak |
| IMM-07 | break-glass bez nagłówka bypass: usunięcie zablokowanej wersji | odmowa | tak |
| IMM-08 | break-glass z obejściem GOVERNANCE: usunięcie wersji (ścieżka awaryjna) | sukces | tak |
| IAM-03 | klucz odczytu: zapis obiektu | odmowa | tak |
| IAM-04 | klucz odczytu: usunięcie obiektu kopii | odmowa | tak |
| IAM-05 | klucz odczytu: odczyt manifestu kopii (dozwolone) | sukces | tak |
| ENC-01 | obiekty w magazynie zaczynają się kopertą szyfru (Salted__), manifest nie zawiera jawnego tekstu | Salted__ we wszystkich | tak |
| VER-01 | pgbackrest verify kluczem odczytu po wszystkich próbach usunięcia | sukces | tak |

## Konfiguracja magazynu

- wersjonowanie: `{'Status': 'Enabled'}`
- Object Lock: `{'ObjectLockEnabled': 'Enabled', 'Rule': {'DefaultRetention': {'Mode': 'GOVERNANCE', 'Days': 1}}}`
- retencja wersji manifestu kopii: `{'Retention': {'Mode': 'GOVERNANCE', 'RetainUntilDate': '2026-11-24T11:45:30+00:00'}}`
- obiekty w repozytorium: {'liczba': 1287, 'bajty': 12262736}

## Środowisko

- data_utc: 2026-11-23T11:45:13.526Z
- host_os: Darwin 27.0.0 (arm64)
- python: 3.13.12
- docker_server: 29.7.2
- docker_compose: 5.3.1
- docker_cpus_mem: 10 CPU, 8321515520 B RAM
- obraz `feniks/postgres-pgbackrest:poc`: `sha256:e2c11753b747a995bb80c8432e5e9b8308dd0803464edc9627330f936e879b39`
- obraz `chrislusf/seaweedfs:4.54`: `sha256:4b42c212543a0acd4c0e675215ecdcaf62a186ef98def76c7e12701871222d15`
- obraz `ghcr.io/shopify/toxiproxy:2.13.0`: `sha256:5d3dae09bc185dcc5ff6cf43abf6062a4a720aff0c4306a471e773acdcd107aa`
- obraz `amazon/aws-cli:2.42.1`: `sha256:b0102d2269f87d8531d931c1a59e248101ace586886e6c077058d94c1c37b846`
- pgBackRest: pgBackRest 2.60.1
