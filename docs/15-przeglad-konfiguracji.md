# 15. Przegląd konfiguracji przed audytem

> **Projekt:** FENIKS — temat 07 · **Wersja:** 1.0 · **Data:** 27.12.2026 · **Właściciel:** Security Engineer · **Status:** przegląd wykonany; potwierdzenie osoby odpowiedzialnej — rozdział 7

Dokument jest checklistą na odbiór M6 (US-33): co sprawdziliśmy w działającym środowisku, z jakim wynikiem i które odstępstwa przyjmujemy świadomie.

## 1. Wynik

**42 kontrole zgodne, 5 znanych odstępstw, 0 niezgodnych** — przegląd z 27.12.2026 na stosie pokazowym (`make demo`, 18 kontenerów). Pełne wyniki ze szczegółami każdej kontroli: [`przeglad.md`](../evidence/US-33/2026-12-27T15-49-36Z/przeglad.md).

Pierwszy przegląd tego samego dnia dał 40 zgodnych i 6 odstępstw ([wynik](../evidence/US-33/2026-12-27T12-00-48Z/przeglad.md)). Szóste odstępstwo, metryki sond widoczne z sieci klienta, usunęliśmy (D-11, [drugi przegląd](../evidence/US-33/2026-12-27T12-40-04Z/przeglad.md)). Potem przegląd kodu wykazał, że kilka kontroli przemilczało błędy (D-14), dlatego poprawiliśmy je i dodaliśmy K-47.

| Obszar | Zgodne | Odstępstwa | Niezgodne |
|---|---|---|---|
| Obrazy i wersje | 3 | — | — |
| Kontenery i porty | 7 | 2 | — |
| Sekrety i poświadczenia | 7 | — | — |
| Baza danych | 10 | — | — |
| Magazyn kopii | 4 | 1 | — |
| Certyfikaty i TLS | 2 | — | — |
| Brama i monitoring | 5 | 2 | — |
| Ślad audytu i dane | 3 | — | — |
| Kompletność środowiska | 1 | — | — |

## 2. Jak powtórzyć przegląd

```bash
make demo      # stos pokazowy, na nim powstał ten wynik; UWAGA: usuwa wolumeny środowiska
make verify    # test odtworzenia — bez niego kontrola K-41 zgłosi brak wyniku na D1
make audit     # 47 kontroli, ok. 15 s; dowody w evidence/US-33/<czas>/
```

Przegląd działa też na zwykłym środowisku (`make up`). Nie ma tam modelu AI, więc odstępstw jest o jedno więcej: K-41 zgłasza brak ryzyka AI na dashboardzie.

Przegląd czyta **działające** kontenery, bazę, magazyn i sieci, a nie pliki konfiguracyjne — plik może być poprawny, a środowisko i tak uruchomione inaczej. Skrypt: [`scripts/config_review.py`](../scripts/config_review.py). Kończy się kodem 0 tylko wtedy, gdy nie ma ani jednej niezgodności, więc na audycie można go uruchomić na żywo. Część reguł (macierz sekretów, porty, sieci, alerty) sprawdza też CI na samych plikach: [`tests/infra/test_config_review.py`](../tests/infra/test_config_review.py).

Trzy możliwe wyniki:

- **zgodne** — stan środowiska odpowiada dokumentacji i wymaganiu;
- **odstępstwo** — wymaganie nie jest spełnione, ale wiemy o tym i opisujemy to w rozdziale 4;
- **NIEZGODNE** — stan inny niż opisany; trzeba go poprawić przed odbiorem.

## 3. Checklista

### Obrazy i wersje

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-01 | obrazy zewnętrzne przypięte do wersji i digestu | SR-12, NFR-07 | zgodne |
| K-02 | działające kontenery pochodzą z przypiętych obrazów | SR-12 | zgodne |
| K-03 | obrazy bazowe w Dockerfile przypięte do digestu | SR-12 | zgodne |

### Kontenery i porty

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-04 | żaden kontener nie jest uprzywilejowany i nie widzi docker.sock ani przestrzeni hosta | SR-03, T-20 | zgodne |
| K-05 | porty na hoście: tylko brama, Grafana i API łącza, tylko na 127.0.0.1 | SR-12, T-14 | zgodne |
| K-06 | porty niedostępne z sieci lokalnej (SEC-08, część hosta) | SR-09, SR-12 | zgodne |
| K-07 | limit pamięci i CPU na każdym kontenerze | SR-12 | zgodne |
| K-08 | zużycie pamięci mieści się w 6 GB (PERF-02) | NFR-08 | zgodne |
| K-09 | procesy główne bez uprawnień roota | SR-03 (Should, US-31) | **odstępstwo** |
| K-10 | cap_drop: ALL i no-new-privileges | SR-12 (Should, US-31) | **odstępstwo** |
| K-11 | sieci bez wyjścia do Internetu poza trzema z portami na hoście | SR-09, NFR-09 | zgodne |
| K-12 | z sieci klienta dostępna jest tylko brama, a sondy i Alloy tylko z sieci monitoringu (SEC-08, część sieciowa) | SR-09, SR-12 | zgodne |

### Sekrety i poświadczenia

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-13 | każdy kontener dostaje tylko swoje sekrety (macierz z dokumentu 05) | SR-03, SR-04 | zgodne |
| K-14 | pliki z kluczem CA, break-glass, kluczem zapisu DR i kluczem klienta nie są zamontowane w żadnym kontenerze (magazyn zna break-glass z własnej listy tożsamości) | SR-04, SR-08 | zgodne |
| K-15 | aplikacje, brama i monitoring bez kluczy do magazynu kopii | SR-04, T-03 | zgodne |
| K-16 | wartości sekretów nie widać w docker inspect | SR-08 | zgodne |
| K-17 | wartości sekretów i skrótów kluczy nie ma w logach kontenerów | SR-08 | zgodne |
| K-18 | wartości sekretów nie ma w plikach repozytorium | SR-08, T-05 | zgodne |
| K-19 | katalog sekretów 0700, pliki 0600 lub 0644 | SR-08 | zgodne |

### Baza danych

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-20 | role mają tylko potrzebne atrybuty; superużytkownikiem jest wyłącznie postgres | SR-03 | zgodne |
| K-21 | app_rw: SELECT, INSERT, UPDATE i nic więcej | SR-03 | zgodne |
| K-22 | app_rw nie usunie danych ani nie zmieni schematu; DELETE w API → 405 (FUN-03) | FR-01, SR-03, T-10 | zgodne |
| K-23 | monitoring, dr_operator i replicator nie czytają zamówień | SR-03 | zgodne |
| K-24 | promocję repliki może wykonać tylko dr_operator | SR-03, SR-11 | zgodne |
| K-25 | db-primary: pg_hba wpuszcza z sieci wyłącznie przez TLS i SCRAM | SR-01, SR-02 | zgodne |
| K-26 | db-replica: pg_hba wpuszcza z sieci wyłącznie przez TLS i SCRAM | SR-01, SR-02 | zgodne |
| K-27 | TLS, sumy kontrolne stron, archiwizacja i log zmian ustawione jak w dokumentach 05 i 06 | SR-01, SR-07, SR-10 | zgodne |
| K-28 | hasła ról przechowywane jako SCRAM-SHA-256 | SR-02 | zgodne |
| K-29 | zmiana danych zostawia ślad w logu bazy | SR-10, T-10, T-12 | zgodne |

### Magazyn kopii

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-30 | bucket: wersjonowanie i Object Lock GOVERNANCE 7 dni | SR-05, T-03 | zgodne |
| K-31 | osobne klucze zapisu, odczytu i break-glass | SR-04 | zgodne |
| K-32 | repozytorium kopii sprawne i szyfrowane | SR-06, SR-07, FR-04 | zgodne |
| K-33 | port gRPC bramy S3 odrzuca wywołania administracyjne z sieci | SR-05, T-22 | zgodne |
| K-34 | magazyn zapisuje w logu każdy dostęp do S3 | SR-10 | **odstępstwo** |

### Certyfikaty i TLS

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-35 | certyfikaty usług: lokalne CA, P-256, ważność do 90 dni | SR-01 | zgodne |
| K-36 | serwery przyjmują TLS 1.2 i nowszy, starszy odrzucają | SR-01, T-04 | zgodne |

### Brama i monitoring

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-37 | metryki bramy niedostępne z sieci klienta | SR-09, T-14 | zgodne |
| K-38 | Grafana: bez dostępu anonimowego i bez hasła domyślnego | SR-02, T-14 | zgodne |
| K-39 | reguły alertów Must wczytane i bez błędów | FR-09, NFR-05 | zgodne |
| K-40 | Prometheus zbiera metryki ze wszystkich działających usług | FR-08 | zgodne |
| K-41 | dashboard D1 ma dane dla pięciu elementów z FR-08 | FR-08 | zgodne |
| K-42 | telemetria przez TLS i z uwierzytelnieniem | SR-01 (Could) | **odstępstwo** |
| K-43 | logi w centralnym magazynie | SR-10 (Should, US-65) | **odstępstwo** |

### Ślad audytu i dane

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-44 | procedury DR zapisują kto, kiedy, co i z jakim wynikiem | SR-10, T-12 | zgodne |
| K-45 | dane w bazie pochodzą z generatora (złota suma kontrolna) | NFR-09 | zgodne |
| K-46 | schemat nie przechowuje danych osobowych | NFR-09 | zgodne |

### Kompletność środowiska

| ID | Kontrola | Wymaganie | Wynik |
|---|---|---|---|
| K-47 | działają wszystkie usługi włączonych profili | FR-08, NFR-07 | zgodne |

## 4. Odstępstwa

Wszystkie dotyczą elementów, które ADR-012 zalicza do Should albo Could, albo ograniczenia użytego produktu. Żadne nie dotyczy celów RTO/RPO ani ochrony kopii przed usunięciem.

| ID | Odstępstwo | Skutek | Dlaczego zostaje | W produkcji |
|---|---|---|---|---|
| K-09 | `alloy`, `blackbox`, `object-storage` i `vpn-link` działają jako root w kontenerze; na stosie pokazowym także skrypt startowy `db-primary` (sam serwer bazy działa jako uid 999) | przejęcie takiego procesu daje więcej możliwości wewnątrz kontenera | tak zbudowali obrazy ich producenci; hardening to US-31 (Should). Kontenery nie są uprzywilejowane, nie widzą `docker.sock` ani katalogów hosta z zapisem | własny użytkownik w obrazie i przestrzenie nazw użytkowników w Dockerze |
| K-10 | brak `cap_drop: ALL` i `no-new-privileges` | kontenery mają domyślny zestaw uprawnień Dockera | US-31 (Should). Zmiana tuż przed odbiorem wymagałaby powtórzenia wszystkich testów DR i SEC | ustawić dla każdej usługi i powtórzyć testy |
| K-34 | magazyn nie zapisuje w logu dostępu do S3 | próby naruszenia kopii nie zostawiają śladu po stronie magazynu — częściowe niespełnienie SR-10 | SeaweedFS 4.54 wysyła log dostępu tylko do zewnętrznego Fluentd. Operacje na kopiach zapisuje pgBackRest, a skuteczność blokady potwierdza SEC-02 | Fluentd lub magazyn z własnym logiem audytu |
| K-42 | telemetria (Alloy → Prometheus) zwykłym HTTP bez uwierzytelnienia | kontener w sieci `net-mgmt` mógłby podsłuchać lub podstawić metryki | sieć jest wewnętrzna i bez wyjścia; TLS dla telemetrii to Won't (ADR-012) | TLS i uwierzytelnianie remote-write |
| K-43 | brak centralnych logów | logi giną razem z kontenerem (`docker compose down`) | Loki to US-65 (Should). Testy DR i SEC eksportują potrzebne logi do `evidence/` | Loki lub inny magazyn logów z retencją |

Ryzyka przyjęte bez wpływu na wynik kontroli (port gRPC magazynu, break-glass i klucz CA w katalogu sekretów, ważność CA) opisuje [ADR-013](11-dziennik-decyzji.md#adr-013-ryzyka-przyjęte-w-laboratorium).

## 5. Czy przegląd naprawdę coś wykrywa

Lista samych „zgodne” nic nie znaczy, jeśli kontrole nie potrafią zawieść. Próba negatywna [`tests/security/check-audit.sh`](../tests/security/check-audit.sh) wprowadza w laboratorium celowe błędy — m.in. `DELETE` dla roli aplikacji, uprzywilejowany kontener z kluczem break-glass, port na wszystkich interfejsach, wyłączony ślad zmian w bazie, zatrzymany eksporter metryk, dodatkowe konto w Grafanie, kolumnę z adresem e-mail — uruchamia przegląd, sprawdza wyniki i wszystko cofa.

Wynik z 27.12.2026: **wszystkie 23 kontrole, które miały zauważyć te błędy, dały wynik NIEZGODNE**, a po cofnięciu przegląd wrócił do 0 niezgodnych ([`przebieg.txt`](../evidence/US-33/2026-12-27T15-34-16Z-proba-negatywna/przebieg.txt), [`po-cofnieciu.txt`](../evidence/US-33/2026-12-27T15-34-16Z-proba-negatywna/po-cofnieciu.txt)). Pozostałe 24 kontrole (m.in. obrazy, certyfikaty, magazyn kopii) nie mają próby negatywnej na żywym środowisku.

## 6. Co przegląd znalazł i czego nie obejmuje

**Znalezione i poprawione** (szczegóły: [dokument 09, rozdział 9](09-plan-testow.md#9-lista-usterek-i-działań-korygujących)): brak śladu zmian danych w logu bazy (D-05), `make up` bez monitoringu na świeżej maszynie (D-06), brak wieku kopii i wyniku testu odtworzenia na D1 (D-07), rozbieżności dokumentacji z konfiguracją (D-08), sondy monitoringu osiągalne z sieci klienta (D-11).

**Usterki samego przeglądu.** Przed audytem sprawdziliśmy też kod kontroli. Kilka z nich potwierdzało coś, czego nie badało (D-14), a jeden pełny skrót klucza API mógł trafić do logu bazy (D-17). Obie usterki są poprawione i mają testy regresji.

**Poza przeglądem:**

- zachowanie w czasie awarii — sprawdzają je DR-01, DR-02 i SEC-09;
- próby zniszczenia kopii, obejścia uwierzytelniania i segmentacji aplikacji — SEC-01…SEC-04, SEC-10, SEC-12 (`make test-sec`);
- podatności w obrazach — skan obrazów nie powstał (US-69, Should);
- sekrety w historii Git — skan gitleaks w CI;
- konfiguracja systemu i Dockera na laptopie prezentującego;
- procesor x86_64 — przegląd uruchamialiśmy na arm64; obrazy amd64 przeszły tylko INT-02 w emulacji.

## 7. Potwierdzenie

Przegląd wykonał skrypt; wynik i listę odstępstw potwierdza osoba odpowiedzialna za bezpieczeństwo.

| Rola | Osoba | Data | Uwagi |
|---|---|---|---|
| Security Engineer | {{imię i nazwisko}} | {{data}} | {{potwierdzam wynik i odstępstwa z rozdziału 4 / uwagi}} |
