# 13. Dowód wykonalności (PoC) przed M2

> **Projekt:** FENIKS — temat 07 · **Wersja:** 0.2 · **Data:** 23.11.2026 · **Właściciel:** Lider/architekt · **Status:** PoC-1, PoC-2 i PoC-3 wykonane i zaliczone 23.11.2026

Plan przedmiotu (pkt 7) wymaga, by przed spotkaniem 2 zespół pokazał, oprócz diagramu, modelu zagrożeń i backlogu, **dowód wykonalności newralgicznego elementu**. Za newralgiczne uznajemy trzy elementy — te, których niepowodzenie podważyłoby całą architekturę.

| PoC | Element | Dlaczego newralgiczny | Ryzyka, które redukuje | Właściciel |
|---|---|---|---|---|
| PoC-1 | Replikacja przez tunel z pełnym TLS i promocja repliki | rdzeń przełączenia awaryjnego; konfiguracja TLS przez proxy i aliasy jest nietrywialna | P-02, T-02, T-04, T-08 | Cloud/DevOps (Kamil Czajowski) |
| PoC-2 | pgBackRest → SeaweedFS: szyfrowanie, wersjonowanie, Object Lock, odtworzenie | najbardziej niepewny element po wycofaniu MinIO; od niego zależy niezmienność kopii | P-04, T-03, T-06, T-10, T-13 | Security (Krzysztof Sypniewski) z Cloud/DevOps |
| PoC-3 | AI na danych syntetycznych: metoda progowa kontra model | sprawdza, czy wczesne ostrzeganie w ogóle daje wyprzedzenie | P-05 | AI/Monitoring (Mateusz Niejadlik) |

## 1. Wyniki w skrócie

| PoC | Wynik | Najważniejsze liczby | Dowód |
|---|---|---|---|
| PoC-1 | **zaliczony** — 3/3 przebiegi | promocja repliki 0,17 s (po stronie serwera 0,014 s); awaria → pierwszy zapis na nowej bazie głównej 0,32 s (mediana); **0 utraconych potwierdzonych zapisów** w 3 przebiegach; replikacja przez tunel z TLS 1.3 i `verify-full`; 9/9 testów TLS, segmentacji i uprawnień | [`evidence/poc/PoC-1/2026-11-23T11-38-59Z/`](../evidence/poc/PoC-1/2026-11-23T11-38-59Z/podsumowanie.md) |
| PoC-2 | **zaliczony** — 17/17 testów | kopia pełna przez tunel 1,5 s; **odtworzenie PITR do chwili sprzed ataku: 1,1 s**, suma MD5 tabeli po odtworzeniu = przed incydentem; klucz zapisu nie usuwa zablokowanych wersji (także z nagłówkiem bypass); wszystkie obiekty w magazynie zaszyfrowane; `pgbackrest verify` i `pg_amcheck` bez błędów | [`evidence/poc/PoC-2/2026-11-23T11-45-44Z/`](../evidence/poc/PoC-2/2026-11-23T11-45-44Z/podsumowanie.md) |
| PoC-3 | **zaliczony** — kryterium spełnione (dane syntetyczne) | mediana wyprzedzenia ostrzeżenia: **M1 7,8 min, B0 1,6 min**; obie metody wykryły 18/18 awarii testowych; 0 fałszywych alarmów w 14,8 h ruchu testowego (za mało, by potwierdzić limit ≤ 2 na 24 h); dowód wykonalności, nie jakości | [`evidence/poc/PoC-3/`](../evidence/poc/PoC-3/wyniki.md) |

> **Ustalenie bezpieczeństwa z PoC-2 — nowe zagrożenie T-22.** SeaweedFS uruchomiony w typowej konfiguracji (`weed server -s3`) wystawia na adresie kontenera także wewnętrzne API: filer (8888), master (9333) i volume (8080) — **bez uwierzytelniania**. Eksperyment pokazał, że przez HTTP filera każdy kontener z tej samej sieci usuwa wersję kopii chronioną Object Lock, choć brama S3 tej samej operacji odmawia (`AccessDenied` przez S3 → `HTTP 204` przez filer → `NoSuchVersion`). Object Lock w SeaweedFS chroni więc tylko ścieżkę S3. Działanie korygujące (już w PoC-2): wewnętrzne API wyłącznie na 127.0.0.1, na zewnątrz tylko brama S3 przez HTTPS — test S3-SEG-01 zaliczony. Szczegóły: [dokument 04, T-22](04-model-zagrozen.md), [ADR-011](11-dziennik-decyzji.md), skrypt [`poc/poc2-kopie-s3/eksperyment-filer.sh`](../poc/poc2-kopie-s3/eksperyment-filer.sh), wynik [`evidence/poc/PoC-2/2026-11-23-ustalenie-filer/`](../evidence/poc/PoC-2/2026-11-23-ustalenie-filer/wynik-eksperymentu.txt).

## 2. Jak powtórzyć

Wymagania: Docker z Compose v2, Python 3.9+ (PoC-1 i PoC-2 używają tylko biblioteki standardowej; PoC-3 — wirtualne środowisko z `poc/poc3-ai/requirements.txt`), ok. 2 GB wolnej pamięci dla Dockera. Polecenia uruchamiamy z katalogu głównego repozytorium. Sekrety i certyfikaty generują się lokalnie (`poc/*/.secrets`, `poc/*/.pki` — w `.gitignore`). Szczegóły: [`poc/README.md`](../poc/README.md).

```bash
python3 poc/poc1-replikacja/run_poc1.py
```

```bash
python3 poc/poc2-kopie-s3/run_poc2.py
```

```bash
bash poc/poc2-kopie-s3/eksperyment-filer.sh
```

PoC-3 (z katalogu `poc/poc3-ai/`, instrukcja w [`poc/poc3-ai/README.md`](../poc/poc3-ai/README.md)):

```bash
cd poc/poc3-ai && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python run_poc3.py
```

PoC-1 i PoC-2 przy każdym uruchomieniu tworzą nowy katalog dowodów z `podsumowanie.md`, `wyniki.json`, logami i `SHA256SUMS`; PoC-3 nadpisuje `evidence/poc/PoC-3/` (wynik jest deterministyczny). PoC-1 trwa ok. 2 min (3 przebiegi), PoC-2 ok. 1 min — pierwszy raz dłużej, bo budowany jest obraz PostgreSQL 18 + pgBackRest; PoC-3 ok. 4–5 min. Powtarzalność PoC-1 i PoC-2 sprawdziliśmy na świeżym klonie repozytorium z przebudową obrazu (oba zaliczone).

## 3. PoC-1: replikacja przez tunel i promocja repliki

**Zakres wykonany.** `db-primary` (PostgreSQL 18.7) → `vpn-link` (Toxiproxy 2.13, proxy `edge-pg`, opóźnienie WAN 20 ms ± 5 ms) → `db-replica`; certyfikat `db-primary` z aliasem `edge-db.vpn` w SAN, lokalne CA (ECDSA P-256); `pg_hba` tylko `hostssl`, replikacja wyłącznie z podsieci tunelu; rola `replicator` (tylko REPLICATION), fizyczny slot `dr_slot`; rola `dr_operator` z jedynym uprawnieniem `EXECUTE` na `pg_promote()`; sonda RPO zapisująca co 100 ms jako `app_rw`. Kod: [`poc/poc1-replikacja/`](../poc/poc1-replikacja/).

**Kroki:** klon repliki `pg_basebackup` przez proxy z `verify-full` → testy negatywne → 20 s zapisów i próbkowanie opóźnienia → `docker kill db-primary` → zapis stanu repliki (RB-01 krok 3) → `SELECT pg_promote(true, 60)` jako `dr_operator` (RB-01 krok 4) → zapis na nowej bazie głównej (test dymny) → porównanie zapisów potwierdzonych przez sondę z zapisami na nowej bazie.

| Miara (3 przebiegi) | min | mediana | max |
|---|---|---|---|
| Promocja `pg_promote(true, 60)` — po stronie klienta, z połączeniem TLS [s] | 0,170 | 0,171 | 0,177 |
| Promocja — po stronie serwera, z logu (żądanie → gotowość do zapisu) [s] | 0,013 | 0,014 | 0,014 |
| Awaria → pierwszy udany zapis na nowej bazie głównej [s] | 0,315 | 0,322 | 0,338 |
| Utracone zapisy potwierdzone klientowi | 0 | 0 | 0 |
| Opóźnienie replikacji pod obciążeniem (replay lag) [s] | 0,016 | 0,020 | 0,029 |

| Test | Sprawdza | Wynik |
|---|---|---|
| TLS-01 | replikacja przez tunel z `verify-full` (kontrola pozytywna) | zaliczony |
| TLS-02 | połączenie replikacyjne bez TLS → `no pg_hba.conf entry … no encryption` | zaliczony |
| TLS-03 | połączenie po adresie IP → `does not match host name` | zaliczony |
| TLS-04 | zaufanie do publicznych CA zamiast CA projektu → `certificate verify failed` | zaliczony |
| SEG-01 | replikacja spoza tunelu (z `net-edge-data`) → odrzucona przez `pg_hba` | zaliczony |
| SEG-02 | z warstwy danych DR nie ma ścieżki do tunelu ani Edge | zaliczony |
| PRIV-01…03 | `dr_operator`: promocja — tak; baza `orders` — nie; `pg_authid` — nie | zaliczone |

Replikacja: stan `streaming`, tryb `async`, TLS 1.3 (`TLS_AES_256_GCM_SHA384`), klient widziany przez bazę główną jako adres proxy `vpn-link` w N05. **Kryteria sukcesu z planu spełnione:** replikacja przez proxy z `sslmode=verify-full`; promocja ≤ 10 s (0,18 s); zapis po promocji działa; czas i liczba utraconych wierszy zapisane.

**Odstępstwa od planu i wnioski dla Sprintu 1:**

- `dr_operator` łączy się przez `hostssl` z kontenera operatora w `net-dr-data` (z `verify-full`), a nie przez gniazdo lokalne, jak w szkicu z dokumentu 05 — hasło nie opuszcza kontenera operatora; szkic zaktualizowany.
- Ograniczenie `pg_hba` do adresów tunelu wymaga stałych podsieci sieci Compose (`ipam`) — przenosimy do `docker-compose.yml` w M3.
- Zero utraconych zapisów przy 10 zapisach/s i opóźnieniu 20 ms **nie oznacza RPO = 0**: replikacja jest asynchroniczna (ADR-004), więc przy większym ruchu lub degradacji łącza ostatnie transakcje mogą przepaść. To mierzy test DR-01 (5 powtórzeń, ruch z `loadgen`).
- Czas „awaria → zapis” nie obejmuje wykrycia awarii ani decyzji operatora, nie obejmuje też bramy i aplikacji (powstają w M3) — to część RTO całkowitego z DR-01.
- Nie testowano powrotu starego primary (split-brain, T-11) ani failbacku — Sprint 2 (SEC-09, RB-04).

## 4. PoC-2: pgBackRest → SeaweedFS z niezmiennymi kopiami i odtworzeniem PITR

**Zakres wykonany.** SeaweedFS 4.54 z bramą S3 wyłącznie przez HTTPS (certyfikat z aliasami `object-storage`, `dr-s3.vpn`); bucket `feniks-pgbackrest` z wersjonowaniem i Object Lock (domyślna retencja GOVERNANCE 1 dzień — w PoC zamiast docelowych 7 dni); tożsamości `breakglass` (Admin), `pgbr-writer-edge` (Read/Write/List), `pgbr-reader` (Read/List); pgBackRest 2.60.1 w `db-primary` z szyfrowaniem `aes-256-cbc` i kompresją zstd, archiwizacja WAL i kopia **przez tunel** (`vpn-link` → `dr-s3.vpn:18333`); odtwarzanie w `backup-verifier` w strefie kopii kluczem tylko do odczytu. Kod: [`poc/poc2-kopie-s3/`](../poc/poc2-kopie-s3/).

**Kroki:** bucket z Object Lock (break-glass) → `stanza-create`, `check` kluczem zapisu → 50 000 zamówień syntetycznych → kopia pełna → 1 000 zamówień po kopii (tylko w WAL) → znacznik `T_target` → **incydent S6** (nadpisanie co 3. i usunięcie co 5. zamówienia) → archiwizacja WAL z incydentem → **PITR do `T_target`** kluczem odczytu → `pg_amcheck` i porównanie sum → próby zniszczenia kopii różnymi kluczami → kontrola szyfrowania → `pgbackrest verify` na końcu.

| Stan danych | Wiersze | MD5 całej tabeli |
|---|---|---|
| przed incydentem | 51 000 | `20c478f1fc86d748914c4f9c7f3ede5a` |
| po incydencie S6 | 40 800 | `e0c70cdab471943cef2cf39f90a8d27d` |
| **po odtworzeniu PITR** | **51 000** | **`20c478f1fc86d748914c4f9c7f3ede5a`** |

PostgreSQL zatrzymał odtwarzanie tuż przed transakcją incydentu (`recovery stopping before commit of transaction 756`) i przeszedł na nową oś czasu (2).

| Miara | Wartość |
|---|---|
| Baza `orders` | 12 MB (klaster 34,6 MiB → repozytorium 4,7 MiB po zstd i AES-256) |
| Kopia pełna przez tunel | 1,48 s |
| PITR: `pgbackrest restore` + odtworzenie WAL i promocja | 0,85 s + 0,27 s = **1,12 s** |

| Test | Sprawdza | Wynik |
|---|---|---|
| S3-TLS-01 | brama S3 nie obsługuje zwykłego HTTP | zaliczony |
| S3-SEG-01 | wewnętrzne API SeaweedFS (8888, 9333, 8080, 18888, 19333) niedostępne z sieci | zaliczony (po poprawce, patrz T-22) |
| IAM-01, IAM-02 | klucz zapisu nie zakłada bucketów i nie zmienia konfiguracji Object Lock | zaliczone |
| IMM-01 | klucz zapisu: trwałe usunięcie zablokowanej wersji manifestu kopii → `AccessDenied` | zaliczony |
| IMM-02 | jak wyżej, z nagłówkiem `x-amz-bypass-governance-retention` → `AccessDenied` | zaliczony |
| IMM-03 | klucz zapisu: skrócenie retencji → `AccessDenied` | zaliczony |
| IMM-04…06 | nadpisanie tworzy nową wersję, usunięcie bez wersji — tylko znacznik; pierwotna wersja nadal czytelna | zaliczone |
| IMM-07, IMM-08 | break-glass bez nagłówka bypass — odmowa; z nagłówkiem — usunięcie (ścieżka awaryjna działa) | zaliczone |
| IAM-03…05 | klucz odczytu: zapis i usuwanie — odmowa; odczyt — tak | zaliczone |
| ENC-01 | manifest, pliki danych, WAL, `backup.info`, `archive.info` zaczynają się kopertą szyfru `Salted__`; brak jawnego tekstu manifestu | zaliczony |
| VER-01 | `pgbackrest verify` kluczem odczytu po wszystkich próbach usunięcia | zaliczony |

**Kryteria sukcesu z planu spełnione:** kopia i odtworzenie działają z SeaweedFS; zablokowanej wersji nie da się trwale usunąć kluczem zapisu; dane w magazynie są zaszyfrowane. Ponad plan: odtworzenie do punktu w czasie sprzed ataku, `pg_amcheck`, test break-glass, test „tylko HTTPS”. Plan B (RustFS) nie był potrzebny.

**Wnioski dla Sprintu 1:**

- **T-22 (nowe):** wewnętrzne API SeaweedFS tylko na loopback (`-ip=127.0.0.1 -ip.bind=127.0.0.1 -s3.ip.bind=0.0.0.0`), Iceberg i Lance wyłączone; test S3-SEG-01 jako test regresji SEC-12. Rozważyć dodatkowo podpisy JWT filera i wolumenów (`security.toml`) — obrona warstwowa.
- Klucz zapisu może **nadpisać bieżącą wersję** obiektu i dodać znacznik usunięcia (IMM-04, IMM-05). Przejęty klucz z Edge nie zniszczy więc kopii, ale może „zepsuć widok” repozytorium (np. nadpisać `backup.info`). Odzyskanie wymaga przywrócenia poprzednich wersji kontem break-glass — dopisujemy krok do RB-03 i ćwiczymy w SEC-05.
- 9 nieudanych prób `archive-push` przed `stanza-create` (WAL z inicjalizacji) — archiwizacja sama nadrobiła zaległości; w M3 tworzymy stanzę przed włączeniem ruchu, a alert AL-06 ma ignorować okno startowe.
- 1 287 obiektów dla bazy 12 MB — rozważyć `repo1-bundle=y` (mniej obiektów i żądań S3).
- pgBackRest 2.60.1 współpracuje z Object Lock w SeaweedFS bez dodatkowych ustawień (domyślna retencja nakładana na każdy obiekt).

## 5. PoC-3: wczesne ostrzeganie na danych syntetycznych

**Zakres wykonany.** Generator 100 przebiegów: 30 × S1 (przerwa tunelu → narastanie WAL → zapełnienie wolumenu), 30 × S2 (wyciek pamięci w aplikacji), 40 przebiegów normalnych ze zdarzeniami S7 (krótkie piki ruchu, kopia pełna, chwilowe drgania łącza); metryki co 15 s z nazwami z katalogu [dokumentu 07](07-monitoring.md), etykiety z horyzontem H = 10 min, 95 cech okien. Metody: B0 (reguły progowe z dokumentu 08) i M1 (HistGradientBoosting z kalibracją izotoniczną). **Podział według przebiegów:** 30 przebiegów testowych (9 × S1, 9 × S2, 12 normalnych) odłożonych przed treningiem i użytych raz; na pozostałych 70 — GroupKFold (k = 5) według przebiegów do doboru hiperparametrów i progu θ = 0,49 (maks. F1 okien przy ≤ 2 fałszywych alarmach na 24 h). Ziarno 42, wynik deterministyczny; pełny przebieg 262 s na CPU laptopa. Kod: [`poc/poc3-ai/`](../poc/poc3-ai/).

| Metryka (zbiór testowy) | B0 — progi | M1 — HistGradientBoosting | Cel NFR-06 |
|---|---|---|---|
| Czułość zdarzeniowa (S1 + S2) | 18/18 (95% CI 0,81–1,00) | 18/18 (95% CI 0,81–1,00) | ≥ 0,8 |
| **Mediana wyprzedzenia** | 1,6 min | **7,8 min** — o 6,2 min więcej (95% CI 5,1–6,8) | ≥ 5 min i ≥ 2 min lepiej niż B0 |
| Fałszywe alarmy na 24 h | 0 w 14,8 h (95% CI 0–6,0) | 0 w 14,8 h (95% CI 0–6,0) | ≤ 2 |
| Precyzja okien | 1,00 | 0,90 | ≥ 0,7 |
| PR-AUC okien | n/d | 0,92 | — |
| Czas jednej oceny ryzyka | — | 3–6 ms | < 1 s |

Według scenariuszy: S1 — B0 1,6 min, M1 8,1 min; S2 — B0 1,7 min, M1 7,6 min. B0 reaguje dopiero na próg (10% wolnego miejsca WAL, limit pamięci), M1 — na trend sygnałów (wolne miejsce i rozmiar WAL, pamięć procesu).

![PoC-3: przebieg testowy S1-16 — wolne miejsce WAL, wiek archiwizacji i ryzyko M1 na tle alertów B0 i M1](../evidence/poc/PoC-3/wykres-s1.png)

Przebieg na wykresie (S1-16) wybrano jako ten, którego wyprzedzenie M1 jest najbliższe medianie — nie najlepszy.

**Kryterium sukcesu z planu spełnione:** potok działa od danych do metryk, a M1 daje większe wyprzedzenie niż B0 przy porównywalnej liczbie fałszywych alarmów. Plan B nie był potrzebny.

**To dowód wykonalności, nie dowód jakości — ograniczenia i wnioski:**

- Generator sam zawiera prekursory (trendy WAL, archiwizacji i pamięci), których uczy się M1 — liczby M1 to górna granica. O jakości rozstrzygnie AI-01 na przebiegach laboratoryjnych (M4 wstępnie, M5 końcowo).
- Nie porównano z B1 (ekstrapolacja trendu): M1 opiera się głównie na trendach pamięci i WAL, czyli na sygnałach, które ekstrapolowałby B1, więc przewaga uczenia maszynowego nad B1 jest jeszcze niesprawdzona (B1 w US-40, porównanie w AI-01).
- Zero fałszywych alarmów w 14,8 h **nie potwierdza** limitu ≤ 2 na 24 h (95% CI do 6,0). Wniosek dla testu AI-03: 2 h ruchu bez alarmu dają przedział do ok. 44 alarmów na 24 h, więc potwierdzenie celu wymaga ok. 44 h ruchu normalnego (np. przebiegi nocne) albo raportowania wyniku z przedziałem ufności — decyzja AI/Monitoring.
- B0 nie miał fałszywych alarmów także dlatego, że syntetyczne piki ruchu rzadko utrzymują p95 > 0,8 s przez 2 min — porównanie fałszywych alarmów jest słabe; mała próba (18 awarii w teście).
- 14 odstępstw od dokumentu 08 (m.in. 100 przebiegów zamiast ≥ 500, tylko S1, S2 i S7, tylko B0 i M1, 95 cech zamiast ok. 70) jest opisanych z uzasadnieniem w [`evidence/poc/PoC-3/wyniki.md`](../evidence/poc/PoC-3/wyniki.md).

## 6. Ograniczenia PoC

- Jeden host (Docker Desktop, macOS arm64), mała baza (12 MB), łącze symulowane na poziomie TCP (L-05) — czasy są dolną granicą tego, co zmierzymy w testach DR na pełnym środowisku.
- PoC-2 wykonany w jednym przebiegu; PoC-1 w trzech. Pełne kampanie (5 powtórzeń DR-01 i DR-02, ruch z `loadgen`) — M5.
- Retencja Object Lock w PoC: 1 dzień (docelowo 7 dni); brak tożsamości `pgbr-maint` i `pgbr-writer-dr` — dochodzą w Sprincie 1.
- Object Lock w SeaweedFS jest egzekwowany przez bramę S3, nie przez warstwę dyskową: dostęp do hosta lub wolumenu danych magazynu pozwala usunąć kopie. W laboratorium wszystko działa na jednym hoście; w wariancie produkcyjnym magazyn kopii musi być osobną domeną zaufania (inne konto, inny host).
- Czasy zawierają narzut `docker exec` (ok. 0,1 s na wywołanie), nie obejmują wykrycia incydentu ani decyzji operatora.

## 7. Co pokazujemy na M2 (ok. 5 min)

1. Architektura i granice zaufania ([dokument 03](03-architektura.md)) — 1 min.
2. Najważniejsze zagrożenia i ich redukcja, w tym nowe T-22 z PoC ([dokument 04](04-model-zagrozen.md)) — 1 min.
3. Wyniki PoC-1 i PoC-2: promocja 0,17 s i zero utraconych potwierdzonych zapisów; PITR do chwili sprzed ataku z identyczną sumą kontrolną; odmowa usunięcia kopii kluczem zapisu — 2 min.
4. Wynik PoC-3 (wykres `evidence/poc/PoC-3/wykres-s1.png` na slajd), backlog w GitHub Issues i plan sprintów do M3/M4 — 1 min.
