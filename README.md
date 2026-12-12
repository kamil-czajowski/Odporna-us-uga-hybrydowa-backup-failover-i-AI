# Odporna usługa hybrydowa: backup, failover i AI

**Projekt Zespołowy: Bezpieczna Infrastruktura Hybrydowa z AI (PZBI)** · WSTI w Katowicach · Informatyka, specjalność Cyberbezpieczeństwo i AI · semestr 5 · rok akademicki 2026/2027

| | |
|---|---|
| **Temat** | 07 — Odporna usługa hybrydowa: backup, failover i AI |
| **Nazwa robocza systemu** | FENIKS — odporna usługa zamówień dla małej firmy |
| **Zespół** | temat_7 5CiAIN |
| **Repozytorium** | [github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI) |
| **Etap** | Sprint 1 — przygotowanie odbioru **M3 (11.12.2026)**: działające środowisko i pierwszy przepływ end-to-end |

> **Status (09.12.2026):** obok dokumentacji i dowodu wykonalności (`poc/`, wyniki w `evidence/poc/`) repozytorium zawiera **działające środowisko laboratoryjne**: ośrodek Edge, zapasowy Cloud/DR i magazyn kopii w Docker Compose — brama HAProxy z TLS, usługa zamówień z kluczami API, replikacja przez tunel `vpn-link`, kopie pgBackRest w S3 z Object Lock, sekrety i lokalne PKI z `make init`, role PostgreSQL, dane syntetyczne i scenariusze awarii. Pierwszy przepływ end-to-end (test INT-01: zamówienie przez bramę → replika → WAL w S3 → kopia) przechodzi automatycznie. Zakres prac po M2 dzieli się na Must, Should i Won't według [ADR-012](docs/11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2) (zaakceptowana przez zespół 07.12.2026). Polecenia i katalogi oznaczone jako *planowane* opisują stan docelowy.

## Przegląd M2 — gdzie co jest

Plan przedmiotu (pkt 4 i 7): przed spotkaniem 2 oczekiwane są diagram, przepływ danych, model zagrożeń, backlog i dowód wykonalności newralgicznego elementu, a po przerwie październik–listopad — raport postępu.

| Artefakt | Gdzie |
|---|---|
| Diagram logiczny i wykaz komponentów | [03. Architektura](docs/03-architektura.md) — rozdziały 2–4 |
| Przepływ danych i granice zaufania | [03. Architektura](docs/03-architektura.md) — rozdziały 5–6 (przepływy F01–F17, granice TB1–TB7) |
| Model zagrożeń i analiza ryzyka | [04. Model zagrożeń](docs/04-model-zagrozen.md) — STRIDE, rejestr T-01…T-22, macierz ryzyka, weryfikacja w PoC |
| Backlog z odpowiedzialnościami i harmonogramem | [10. Backlog i harmonogram](docs/10-backlog-i-harmonogram.md) oraz [GitHub Issues](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues) z [kamieniami milowymi M2–M7](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/milestones) i [tablicą GitHub Projects](https://github.com/users/kamil-czajowski/projects/1) |
| Dowód wykonalności newralgicznego elementu | [13. Dowód wykonalności](docs/13-dowod-wykonalnosci.md), kod w [`poc/`](poc/), dowody w [`evidence/poc/`](evidence/poc/) |
| Raport postępu (przerwa październik–listopad) | [14. Raport postępu](docs/14-raport-postepu.md) |

## Przegląd M3 — gdzie co jest

Kryterium M3: działające środowisko i pierwszy przepływ end-to-end (infrastruktura i zabezpieczenia).

| Element | Gdzie |
|---|---|
| Środowisko jako kod: strefy, sieci, profile, limity, sekrety | [`docker-compose.yml`](docker-compose.yml), [`Makefile`](Makefile), [12. Środowisko i powtarzalność](docs/12-srodowisko-i-powtarzalnosc.md) — rozdział 5 |
| Brama: TLS, health-check, serwer zapasowy, runtime API, plik stanu, metryki | [`gateway/haproxy.cfg`](gateway/haproxy.cfg), [`scripts/gateway.sh`](scripts/gateway.sh) |
| Usługa zamówień i dane syntetyczne ze złotą sumą kontrolną | [`app/`](app/), [`scripts/seed.py`](scripts/seed.py) |
| Replikacja Edge → DR przez tunel i kopie pgBackRest w S3 | [`db/`](db/), [`wan/vpn-link.json`](wan/vpn-link.json), [06. Backup i DR](docs/06-backup-i-dr.md) |
| Zabezpieczenia: sekrety i lokalne PKI, role PostgreSQL, bucket z Object Lock, klucze API, blokada sekretów w Git | [`scripts/init-secrets.sh`](scripts/init-secrets.sh), [`db/init/`](db/init/), [`storage/create-bucket.sh`](storage/create-bucket.sh), [`app/feniks_app/security.py`](app/feniks_app/security.py), [`.pre-commit-config.yaml`](.pre-commit-config.yaml), [05. Bezpieczeństwo](docs/05-bezpieczenstwo.md) |
| Scenariusze awarii z logiem wstrzyknięć | [`chaos/`](chaos/) |
| Testy na działającym środowisku | [`tests/infra/check-env.sh`](tests/infra/check-env.sh), [`tests/infra/check-backup.sh`](tests/infra/check-backup.sh), [`tests/infra/check-e2e.sh`](tests/infra/check-e2e.sh) (INT-01); dowody w [`evidence/`](evidence/) |
| CI: ruff, pytest, walidacja Compose, gitleaks | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |

## Przegląd M5 — gdzie co jest

Kryterium M5: testy odbiorcze DR-01 (failover) i DR-02 (PITR) z pomiarem RTO/RPO, testy bezpieczeństwa Must, lista usterek.

| Element | Gdzie |
|---|---|
| Przełączenie półautomatyczne Edge → DR (ADR-006): `make failover REASON="…"` | [`scripts/failover.py`](scripts/failover.py), [06 §6 RB-01](docs/06-backup-i-dr.md#6-procedury-runbooki) |
| Odtworzenie PITR z walidacją i podmianą bazy: `make restore XID=…` | [`scripts/restore.py`](scripts/restore.py), `backup-verifier` w [`docker-compose.yml`](docker-compose.yml) |
| Weryfikacja kopii: `make verify` | [`scripts/verify_backup.py`](scripts/verify_backup.py) |
| Zapisy kontrolne do RTO/RPO: `POST /api/v1/heartbeat`, sonda `rpo-probe` (profil `test`) | [`app/feniks_app/heartbeat.py`](app/feniks_app/heartbeat.py), [`probe/rpo_probe.py`](probe/rpo_probe.py), D1 — wiersz „Przełączenie i zapisy kontrolne” |
| Testy DR-01/DR-02 i statystyki: `make test-dr`, `make dr-report` | [`scripts/dr_test.py`](scripts/dr_test.py), [`scripts/dr_report.py`](scripts/dr_report.py), wyniki: [06 §10](docs/06-backup-i-dr.md#10-wyniki-pomiarów), [`evidence/DR-01`](evidence/DR-01), [`evidence/DR-02`](evidence/DR-02), [`evidence/DR-analiza`](evidence/DR-analiza) |
| Testy SEC na żywo: `make test-sec` | [`tests/security/check-sec.sh`](tests/security/check-sec.sh), [`evidence/SEC`](evidence/SEC) |
| Lista usterek | [09 §9](docs/09-plan-testow.md#9-lista-usterek-i-działań-korygujących) |
| Pokaz: sam M5 (`make demo-m5`) / całość M3+M4+M5 (`make demo`) | [M5-demo.md](docs/M5-demo.md), [M3-M4-M5-demo.md](docs/M3-M4-M5-demo.md) |

## Dowód wykonalności — wyniki z 23.11.2026

| PoC | Element | Wynik |
|---|---|---|
| PoC-1 | replikacja PostgreSQL przez tunel WAN z TLS `verify-full`, awaria bazy głównej i promocja repliki | **zaliczony** (3/3 przebiegi): promocja 0,17 s, pierwszy zapis 0,32 s po awarii, 0 utraconych potwierdzonych zapisów, 9/9 testów TLS i segmentacji |
| PoC-2 | pgBackRest → SeaweedFS: szyfrowanie, Object Lock, rozdział kluczy, odtworzenie PITR po ataku | **zaliczony** (17/17 testów): PITR do chwili sprzed incydentu w 1,1 s z identyczną sumą kontrolną; klucz zapisu nie usuwa zablokowanych kopii |
| PoC-3 | wczesne ostrzeganie AI na danych syntetycznych | **zaliczony** (dane syntetyczne): mediana wyprzedzenia ostrzeżenia — model M1 7,8 min, metoda progowa B0 1,6 min; obie wykryły 18/18 awarii testowych bez fałszywych alarmów; to dowód wykonalności, nie jakości |

PoC-2 ujawnił nowe zagrożenie **T-22**: przy domyślnej konfiguracji SeaweedFS jego nieuwierzytelnione API wewnętrzne pozwala usunąć kopię chronioną Object Lock z pominięciem S3. Poprawka jest w PoC, decyzja w ADR-011. Powtórzenie PoC: [`poc/README.md`](poc/README.md).

## O projekcie

Fikcyjna firma **ACME Hurtownia** prowadzi system zamówień na jednym serwerze w biurze. Awaria tego serwera, łącza internetowego albo błąd człowieka zatrzymuje sprzedaż, a jedyna kopia zapasowa (nocny zrzut na dysk USB) nigdy nie była testowana.

FENIKS pokazuje, jak taka usługa może działać dalej:

- baza w ośrodku lokalnym (**Edge**) jest na bieżąco replikowana do środowiska zapasowego w „chmurze” (**Cloud/DR**);
- kopie zapasowe i archiwum WAL trafiają do **szyfrowanego, niezmiennego magazynu S3** z oddzielnymi poświadczeniami;
- ruch można **przełączyć na środowisko zapasowe** w kilkadziesiąt sekund, a dane **odtworzyć do punktu w czasie** po ataku ransomware lub błędzie operatora;
- **model AI ostrzega o narastającej awarii**, zanim usługa przestanie odpowiadać;
- czasy odtworzenia (**RTO**) i utratę danych (**RPO**) **mierzymy**, a nie deklarujemy.

Całość działa lokalnie w Docker Compose. „Chmura” jest laboratoryjną symulacją dopuszczoną przez wspólny standard techniczny przedmiotu, więc projekt nie wymaga płatnych usług ani sprzętu. Wszystkie dane są syntetyczne.

## Architektura w skrócie

```mermaid
flowchart TB
    K["Klienci (ruch syntetyczny)"] -->|HTTPS| GW["Brama HAProxy"]
    subgraph EDGE["Ośrodek lokalny Edge"]
        A1["Usługa zamówień"] --> D1[("PostgreSQL<br/>główna")]
    end
    subgraph DR["Ośrodek zapasowy Cloud/DR"]
        A2["Usługa zamówień<br/>(zapas)"] --> D2[("PostgreSQL<br/>replika")]
        S3[("Magazyn S3<br/>kopie niezmienne")]
    end
    subgraph MON["Monitoring i AI"]
        P["Prometheus, Loki, Grafana"]
        AI["Predykcja awarii"]
    end
    GW -->|aktywny| A1
    GW -.->|po przełączeniu| A2
    D1 -->|"replikacja TLS (tunel WAN)"| D2
    D1 -->|"WAL i kopie (szyfrowane)"| S3
    D1 -.->|telemetria| P
    D2 -.->|telemetria| P
    P <--> AI
```

Pełny opis komponentów, sieci, przepływów i granic zaufania: [03. Architektura](docs/03-architektura.md).

## Zespół

| Rola | Osoba | Główne obszary |
|---|---|---|
| Lider / architekt | Bartek Wadas | backlog, architektura, integracja, usługa zamówień, brama, dokumentacja, prezentacja |
| Cloud / DevOps | Kamil Czajowski | Docker Compose, sieci, symulacja WAN, replikacja, kopie, failover/failback, CI, scenariusze awarii |
| Security Engineer | Krzysztof Sypniewski | model zagrożeń, TLS/PKI, IAM, sekrety, magazyn kopii, integralność i odtwarzanie, testy bezpieczeństwa, reguły alertów |
| AI / Monitoring | Mateusz Niejadlik | telemetria, dashboardy, dane i model AI, alert predykcyjny, pomiary RTO/RPO |

## Dokumentacja

| Dokument | Zawartość | Pakiet dokumentacji (pkt 9 planu przedmiotu) |
|---|---|---|
| [01. Karta projektu](docs/01-karta-projektu.md) | problem, cel, odbiorca, MVP, technologie, ryzyka, skład, przepływ danych | karta projektu |
| [02. Wymagania i zgodność](docs/02-wymagania.md) | wymagania FR/SR/NFR, macierz śledzenia, zgodność z tematem 07, standardem i kryteriami oceny | uzupełnienie karty |
| [03. Architektura](docs/03-architektura.md) | diagram logiczny, komponenty, sieci, przepływy, granice zaufania, sekwencje przełączenia | diagram logiczny, przepływ danych, granice zaufania, wykaz komponentów |
| [04. Model zagrożeń](docs/04-model-zagrozen.md) | STRIDE, macierz ryzyka, działania redukujące, ryzyka projektowe | model zagrożeń / analiza ryzyka |
| [05. Bezpieczeństwo](docs/05-bezpieczenstwo.md) | tożsamości i uprawnienia, sekrety, TLS, ochrona kopii, segmentacja, hardening, logowanie | mechanizmy bezpieczeństwa, zarządzanie tożsamością, logowanie |
| [06. Kopie i odtwarzanie (DR)](docs/06-backup-i-dr.md) | strategia kopii, replikacja, runbooki, cele i metodyka pomiaru RTO/RPO | dokumentacja RTO/RPO (MVP tematu 07) |
| [07. Monitoring](docs/07-monitoring.md) | źródła telemetrii, metryki, dashboardy, alerty | telemetria (standard techniczny) |
| [08. AI/ML](docs/08-ai-ml.md) | dane, etykiety, cechy, algorytm, metryki, ograniczenia, karta modelu | opis danych, algorytmu AI/ML, metryk i ograniczeń |
| [09. Plan testów](docs/09-plan-testow.md) | katalog testów, zasady dowodów, lista usterek | plan i wyniki testów, dowody, usterki i działania korygujące |
| [10. Backlog i harmonogram](docs/10-backlog-i-harmonogram.md) | role, RACI, sprinty, kamienie milowe, backlog, DoD | backlog z odpowiedzialnościami i harmonogramem |
| [11. Dziennik decyzji (ADR)](docs/11-dziennik-decyzji.md) | decyzje architektoniczne z uzasadnieniem i alternatywami | dziennik decyzji (pkt 6 planu) |
| [12. Środowisko i powtarzalność](docs/12-srodowisko-i-powtarzalnosc.md) | wymagania, zależności, struktura repo, CI, ograniczenia | instrukcja odtworzenia, lista zależności, opis ograniczeń |
| [13. Dowód wykonalności (PoC)](docs/13-dowod-wykonalnosci.md) | PoC-1…3: zakres, wyniki, testy, ustalenia, ograniczenia | wymóg przed spotkaniem 2 (pkt 7 planu) |
| [14. Raport postępu](docs/14-raport-postepu.md) | asynchroniczny raport po przerwie październik–listopad | raport postępu (pkt 6 planu) |
| [Szablony](docs/szablony/) | raport testu DR, deklaracja wkładu | deklaracja indywidualnego wkładu |

## Mierniki sukcesu

| Miernik | Cel | Jak mierzymy |
|---|---|---|
| RTO — awaria ośrodka Edge (failover) | ≤ 5 min całkowite, ≤ 60 s technicznie | test DR-01, co najmniej 3 powtórzenia (docelowo 5) |
| RPO — awaria ośrodka Edge | ≤ 30 s | zapisy kontrolne `rpo-probe` |
| RTO — uszkodzenie logiczne danych (PITR) | ≤ 30 min | test DR-02, co najmniej 3 powtórzenia (docelowo 5) |
| RPO — uszkodzenie logiczne danych | ≤ 5 min (dane sprzed incydentu) | test DR-02 |
| Wyprzedzenie alertu predykcyjnego | mediana ≥ 5 min, o ≥ 2 min lepiej niż metoda progowa | testy AI-01, AI-02 |
| Fałszywe alarmy AI | ≤ 2 na 24 h ruchu normalnego | test AI-03 (Should) |
| Integralność kopii | 100% testów odtworzenia zakończonych sukcesem | runbook RB-05 na żądanie; codziennie — test DR-06 (Should) |

## Uruchomienie

```bash
make init
```

```bash
make up
```

```bash
make seed
```

```bash
make status
```

`make init` generuje sekrety i lokalne CA (nic nie trafia do Git) i buduje obrazy, `make up` uruchamia Edge, Cloud/DR i monitoring i czeka na gotowość usług, `make seed` ładuje dane syntetyczne (ziarno 42) ze złotą sumą kontrolną, a `make status` pokazuje stan bramy, replikacji i kopii. Brama działa pod `https://localhost:8443` (certyfikat lokalnego CA: `secrets/pki/ca.crt`). Kontrole na działającym środowisku: `tests/infra/check-env.sh` i `tests/infra/check-e2e.sh` (INT-01). Pełna lista poleceń: `make help` i [12. Środowisko i powtarzalność](docs/12-srodowisko-i-powtarzalnosc.md).

## Ciągła integracja (CI)

Każdy pull request (także do gałęzi innego PR) i każdy push do `main` uruchamia [GitHub Actions](.github/workflows/ci.yml). Zielone CI jest częścią Definition of Done ([dokument 10](docs/10-backlog-i-harmonogram.md), rozdział 5).

| Kontrola | Co sprawdza |
|---|---|
| Lint (ruff) | błędy i styl kodu Pythona według [`ruff.toml`](ruff.toml) |
| Testy i walidacja Compose | `docker compose config` dla wszystkich profili i testy z `tests/`; w CI żaden test nie może zostać pominięty |
| Testy aplikacji | testy usługi zamówień na tymczasowym PostgreSQL — od dołączenia `app/` (US-10, US-11) |
| Sekrety (gitleaks) | pełna historia gita; każde znalezisko oznacza czerwone CI |

Te same kontrole lokalnie (Python 3.12+, Docker z Compose v2):

```bash
python -m pip install --require-hashes -r ci/requirements.txt
```

```bash
ruff check . && docker compose --profile '*' config --quiet && python -m pytest tests -ra
```

Wersje narzędzi, zasady i skan gitleaks: [12. Środowisko i powtarzalność, rozdział 6](docs/12-srodowisko-i-powtarzalnosc.md#6-cicd).

## Planowana struktura repozytorium

```text
.
├── README.md
├── Makefile               # init, up, down, seed, status, backup, failover, restore, chaos, test
├── docker-compose.yml     # strefy, sieci, profile (core, monitoring, ai, backup-ops, test)
├── ruff.toml              # konfiguracja lintera Pythona (ruff) — lokalnie i w CI
├── app/                   # usługa zamówień (FastAPI)
├── db/                    # obraz PostgreSQL + pgBackRest, konfiguracja obu ośrodków, inicjalizacja
├── gateway/               # konfiguracja HAProxy
├── wan/                   # Toxiproxy: proxy łącza vpn-link (replikacja, kopie)
├── storage/               # SeaweedFS: szablon tożsamości S3, bucket z wersjonowaniem i Object Lock (create-bucket.sh)
├── monitoring/            # Prometheus, reguły, Alertmanager, Grafana (dashboardy jako kod), Loki, Alloy
├── ai/                    # zbieranie danych, trening, ewaluacja, ai-predictor, karta modelu
├── chaos/                 # scenariusze awarii S1, S5, S6, S7
├── scripts/               # sekrety i PKI (init-secrets.sh), dane (seed.py), brama (gateway.sh), stan (status.sh); planowane: failover, failback, restore, pomiary RTO/RPO
├── tests/                 # pytest: Compose, sekrety i SEC-12 (infra), SEC-06 (security), chaos, dane; kontrole działającego środowiska (infra/check-*.sh)
├── poc/                   # dowód wykonalności PoC-1…3 (istnieje od Sprintu 0)
├── evidence/              # dowody z testów (raporty JSON, zrzuty, logi, sumy SHA-256); evidence/poc/ — dowody PoC
├── secrets/               # lokalne sekrety — w .gitignore, nigdy w Git
├── ci/                    # narzędzia CI: wersje z sumami SHA-256, kontrola pominiętych testów
├── .github/workflows/     # CI: ruff, pytest, walidacja Compose, gitleaks; skan obrazów — Should (US-69)
└── docs/                  # ta dokumentacja
```

## Zasady bezpiecznych testów

- Testy wyłącznie na własnej, izolowanej infrastrukturze laboratoryjnej (Docker na komputerach zespołu).
- Żadnych ataków na systemy publiczne, żadnych danych osobowych, żadnych sekretów w repozytorium.
- Dane wyłącznie syntetyczne, z generatora o ustalonym ziarnie.
- Skrypty awarii działają tylko na kontenerach projektu oznaczonych etykietą `feniks.lab=true`.

## Do uzupełnienia przez zespół

- potwierdzenie przez każdą osobę jej wiersza w rozdziale 6 [raportu postępu](docs/14-raport-postepu.md) przed wysłaniem (25.11.2026, 18:30);
- przypisanie zadań w Issues (repozytorium jest publiczne);
- wyniki pomiarów RTO/RPO (M5) w dokumencie 06 oraz wyniki ewaluacji AI (M4/M5) w dokumencie 08.
