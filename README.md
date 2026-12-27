# Odporna usługa hybrydowa: backup, failover i AI

**Projekt Zespołowy: Bezpieczna Infrastruktura Hybrydowa z AI (PZBI)** · WSTI w Katowicach · Informatyka, specjalność Cyberbezpieczeństwo i AI · semestr 5 · rok akademicki 2026/2027

| | |
|---|---|
| **Temat** | 07 — Odporna usługa hybrydowa: backup, failover i AI |
| **Nazwa robocza systemu** | FENIKS — odporna usługa zamówień dla małej firmy |
| **Zespół** | temat_7 5CiAIN |
| **Repozytorium** | [github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI) |
| **Etap** | wersja końcowa — audyt techniczny **M6 (16.01.2027)** i obrona **M7 (31.01.2027)** |

> **Stan (27.12.2026):** zadania techniczne Must z [ADR-012](docs/11-dziennik-decyzji.md#adr-012-zakres-prac-po-m2) są zrealizowane i sprawdzone na działającym środowisku. Zespół ma jeszcze: podpisać [deklaracje wkładu](docs/deklaracje/), potwierdzić [przegląd konfiguracji](docs/15-przeglad-konfiguracji.md#7-potwierdzenie), zatwierdzić decyzje oznaczone w [dzienniku](docs/11-dziennik-decyzji.md) jako proponowane, powtórzyć INT-02 na najsłabszym laptopie i przećwiczyć pokazy. Z zadań Should powstała część — pełna lista rzeczy niezrealizowanych jest w [raporcie końcowym](docs/16-raport-koncowy.md#7-ograniczenia-i-rzeczy-niezrealizowane).

## Najważniejsze wyniki

| Pytanie | Wynik | Cel | Dowód |
|---|---|---|---|
| Jak szybko usługa wraca po awarii ośrodka? | 38–44 s, mediana 41,5 s | ≤ 5 min | [DR-01](docs/09-plan-testow.md#10-wyniki-końcowe), 6 przebiegów |
| Ile danych ginie przy nagłej awarii? | 0 potwierdzonych zapisów | RPO ≤ 30 s | DR-01, sonda `rpo-probe` |
| Jak szybko cofamy uszkodzenie danych? | 19–26 s, mediana 23,1 s | ≤ 30 min | [DR-02](docs/09-plan-testow.md#10-wyniki-końcowe), 6 przebiegów |
| Czy przejęty klucz serwera skasuje kopie? | nie; może je ukryć, ale baza i tak się odtwarza | kopie przetrwają atak | [SEC-02](docs/09-plan-testow.md#10-wyniki-końcowe) |
| O ile wcześniej ostrzega AI? | mediana 4 min 45 s; prosty próg: 55 s, i to w jednej z 3 awarii | mediana ≥ 5 min | [AI-01, AI-02](docs/08-ai-ml.md#10-wyniki) |
| Ile trwa postawienie środowiska od zera? | 2 min 16 s na pustym Dockerze (arm64) | ≤ 15 min | [INT-02](evidence/INT-02/) |

## Gdzie co jest — pakiet na audyt i obronę

| Wymaganie (plan przedmiotu, pkt 9) | Gdzie |
|---|---|
| Karta projektu, backlog, harmonogram, odpowiedzialności | [01](docs/01-karta-projektu.md), [10](docs/10-backlog-i-harmonogram.md), [GitHub Issues](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues) |
| Diagram logiczny, przepływ danych, granice zaufania, wykaz komponentów | [03](docs/03-architektura.md) |
| Model zagrożeń i działania redukujące | [04](docs/04-model-zagrozen.md) |
| Kod, konfiguracje, instrukcja odtworzenia, zależności | to repozytorium, [12](docs/12-srodowisko-i-powtarzalnosc.md) |
| Mechanizmy bezpieczeństwa, tożsamość, logowanie | [05](docs/05-bezpieczenstwo.md), checklista przeglądu konfiguracji: [15](docs/15-przeglad-konfiguracji.md) |
| Dane, algorytm AI, metryki, ograniczenia | [08](docs/08-ai-ml.md), [karta modelu](ai/model/model-card.json) |
| Plan i wyniki testów, dowody, usterki i działania korygujące | [09](docs/09-plan-testow.md), [`evidence/`](evidence/) |
| Prezentacja i deklaracje wkładu | [`prezentacja/`](prezentacja/), [`docs/deklaracje/`](docs/deklaracje/) |
| Podsumowanie całości na kilku stronach | [16. Raport końcowy](docs/16-raport-koncowy.md) |
| Scenariusze pokazów | [M6 — audyt](docs/M6-audyt.md), [M7 — obrona](docs/M7-obrona.md) |

## O projekcie

Fikcyjna firma **ACME Hurtownia** prowadzi system zamówień na jednym serwerze w biurze. Awaria tego serwera, łącza internetowego albo błąd człowieka zatrzymuje sprzedaż, a jedyna kopia zapasowa (nocny zrzut na dysk USB) nigdy nie była testowana.

FENIKS pokazuje, jak taka usługa może działać dalej:

- baza w ośrodku lokalnym (**Edge**) jest na bieżąco replikowana do środowiska zapasowego w „chmurze” (**Cloud/DR**);
- kopie zapasowe i archiwum WAL trafiają do **szyfrowanego, niezmiennego magazynu S3** z oddzielnymi poświadczeniami;
- operator **przełącza ruch na środowisko zapasowe** jednym poleceniem (ok. 5 s od decyzji), a dane **można cofnąć do punktu w czasie** po ataku ransomware lub błędzie operatora;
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
        P["Prometheus, Grafana"]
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
| [15. Przegląd konfiguracji](docs/15-przeglad-konfiguracji.md) | checklista 47 kontroli działającego środowiska, odstępstwa, próba negatywna | przegląd konfiguracji (M6) |
| [16. Raport końcowy](docs/16-raport-koncowy.md) | cel, rozwiązanie, wyniki, ograniczenia i wnioski w jednym miejscu | podsumowanie |
| [M6 — audyt](docs/M6-audyt.md), [M7 — obrona](docs/M7-obrona.md) | przebieg pokazów krok po kroku, plan awaryjny, pytania i odpowiedzi | prezentacja i obrona |
| [Deklaracje wkładu](docs/deklaracje/) | jedna na osobę; szablony w [`docs/szablony/`](docs/szablony/) | deklaracja indywidualnego wkładu |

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

`make init` generuje sekrety i lokalne CA (nic nie trafia do Git) i buduje obrazy, `make up` uruchamia Edge, Cloud/DR i monitoring i czeka na gotowość usług, `make seed` ładuje dane syntetyczne ze złotą sumą kontrolną, a `make status` pokazuje stan bramy, replikacji i kopii. Brama działa pod `https://localhost:8443` (certyfikat lokalnego CA: `secrets/pki/ca.crt`), Grafana pod `http://127.0.0.1:3000` (login `admin`, hasło w `secrets/grafana_admin_password`).

Najczęściej używane polecenia (pełna lista: `make help`):

| Polecenie | Co robi |
|---|---|
| `make demo` | świeże środowisko do całego pokazu, z AI i sondą zapisów (**usuwa wolumeny laboratorium**) |
| `make load` | ruch syntetyczny klientów przez bramę |
| `make chaos S=S1\|S5\|S6\|S7` | kontrolowana awaria: łącze WAN, ośrodek, dane, zdarzenia niegroźne |
| `make failover REASON="…"` | przełączenie Edge → DR po decyzji operatora |
| `make restore XID=…` | odtworzenie danych sprzed szkodliwej transakcji |
| `make verify` | weryfikacja kopii i próbne odtworzenie |
| `make audit` | przegląd konfiguracji działającego środowiska |
| `make test-sec`, `make test-dr T=DR-01`, `make test-int02` | testy bezpieczeństwa, odporności i odtworzenia od zera |

## Ciągła integracja (CI)

Każdy pull request (także do gałęzi innego PR) i każdy push do `main` uruchamia [GitHub Actions](.github/workflows/ci.yml). Zielone CI jest częścią Definition of Done ([dokument 10](docs/10-backlog-i-harmonogram.md), rozdział 5).

| Kontrola | Co sprawdza |
|---|---|
| Lint (ruff) | błędy i styl kodu Pythona według [`ruff.toml`](ruff.toml) |
| Testy i walidacja Compose | `docker compose config` dla wszystkich profili i testy z `tests/`; w CI żaden test nie może zostać pominięty |
| Testy aplikacji | testy usługi zamówień na tymczasowym PostgreSQL |
| Testy części AI | cechy, etykiety, spójność modelu z kartą, ocena końcowa |
| Sekrety (gitleaks) | pełna historia gita; każde znalezisko oznacza czerwone CI |

Te same kontrole lokalnie (Python 3.12+, Docker z Compose v2):

```bash
python -m pip install --require-hashes -r ci/requirements.txt
```

```bash
ruff check . && docker compose --profile '*' config --quiet && python -m pytest tests -ra
```

Wersje narzędzi, zasady i skan gitleaks: [12. Środowisko i powtarzalność, rozdział 6](docs/12-srodowisko-i-powtarzalnosc.md#6-cicd).

## Struktura repozytorium

```text
.
├── README.md
├── Makefile               # wszystkie operacje; lista: make help
├── docker-compose.yml     # strefy, sieci, profile (core, monitoring, ai, backup-ops, test)
├── ruff.toml              # konfiguracja lintera Pythona (ruff) — lokalnie i w CI
├── app/                   # usługa zamówień (FastAPI)
├── db/                    # obraz PostgreSQL + pgBackRest, konfiguracja obu ośrodków, inicjalizacja
├── gateway/               # konfiguracja HAProxy
├── wan/                   # Toxiproxy: proxy łącza vpn-link (replikacja, kopie)
├── storage/               # SeaweedFS: szablon tożsamości S3, bucket z wersjonowaniem i Object Lock (create-bucket.sh)
├── monitoring/            # Prometheus i reguły alertów, Grafana (dashboard D1 jako kod), Alloy, blackbox
├── ai/                    # zbieranie danych, trening, ewaluacja, ai-predictor, karta modelu
├── chaos/                 # scenariusze awarii S1, S5, S6, S7
├── probe/                 # rpo-probe — zapisy kontrolne do pomiaru RTO i RPO
├── scripts/               # sekrety i PKI, dane, ruch, brama, przełączenie, odtworzenie, pomiary, przegląd konfiguracji
├── tests/                 # pytest (konfiguracja, sekrety, usterki, chaos, dane) i kontrole działającego środowiska (*.sh)
├── poc/                   # dowód wykonalności PoC-1…3 (M2)
├── evidence/              # dowody z testów: raporty JSON, zrzuty, logi, sumy SHA-256
├── prezentacja/           # slajdy na obronę (PPTX, PDF)
├── secrets/               # lokalne sekrety — w .gitignore, nigdy w Git
├── ci/                    # narzędzia CI: wersje z sumami SHA-256, kontrola pominiętych testów
├── .github/workflows/     # CI: ruff, pytest, walidacja Compose, gitleaks
└── docs/                  # dokumentacja, deklaracje wkładu, scenariusze pokazów
```

## Zasady bezpiecznych testów

- Testy wyłącznie na własnej, izolowanej infrastrukturze laboratoryjnej (Docker na komputerach zespołu).
- Żadnych ataków na systemy publiczne, żadnych danych osobowych, żadnych sekretów w repozytorium.
- Dane wyłącznie syntetyczne, z generatora o ustalonym ziarnie.
- Skrypty awarii działają tylko na kontenerach projektu oznaczonych etykietą `feniks.lab=true`.
