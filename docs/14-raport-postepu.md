# 14. Raport postępu — przerwa październik–listopad 2026 (Sprint 0)

> Plan przedmiotu (pkt 6): po długiej przerwie październik–listopad wymagany jest krótki asynchroniczny raport postępu. Termin udostępnienia artefaktów M2: **25.11.2026, 18:30**.

| Pole | Wartość |
|---|---|
| Zespół | temat_7 5CiAIN |
| Skład | Bartek Wadas — Lider/architekt · Kamil Czajowski — Cloud/DevOps · Krzysztof Sypniewski — Security Engineer · Mateusz Niejadlik — AI/Monitoring |
| Temat | 07 — Odporna usługa hybrydowa: backup, failover i AI (system FENIKS) |
| Okres | 16.10–25.11.2026 (Sprint 0) |
| Data raportu | 23.11.2026 (aktualizacja 28.11.2026) |
| Repozytorium | [kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI) (prywatne) |

## 1. Stan w skrócie

Komplet artefaktów M2 jest w repozytorium. Trzy newralgiczne elementy architektury mają **działający i zmierzony dowód wykonalności**: replikacja z promocją repliki (PoC-1), niezmienne szyfrowane kopie z odtworzeniem do punktu w czasie (PoC-2) i wczesne ostrzeganie AI na danych syntetycznych (PoC-3). PoC-2 ujawnił zagrożenie, którego nie było w pierwszej wersji modelu (T-22) — poprawka jest już w konfiguracji.

## 2. Co zostało zrobione

- **Organizacja:** wybór tematu 07, podział ról, repozytorium GitHub, backlog w GitHub Issues (55 zadań w 10 epikach, kamienie milowe M2–M7 z terminami spotkań, etykiety ról i priorytetów MoSCoW) i [tablica GitHub Projects](https://github.com/users/kamil-czajowski/projects/1) z kolumnami Backlog → Sprint → W toku → Przegląd → Gotowe.
- **Dokumentacja projektowa** (`docs/01–14`): karta projektu, wymagania z macierzą zgodności, architektura (diagram logiczny, 24 komponenty, 13 sieci, przepływy F01–F17, granice zaufania TB1–TB7), model zagrożeń STRIDE (22 zagrożenia, macierz ryzyka), mechanizmy bezpieczeństwa, strategia kopii i runbooki DR z metodyką pomiaru RTO/RPO, monitoring, część AI, plan testów, backlog z RACI i harmonogramem, dziennik decyzji (ADR-001…011), środowisko i powtarzalność.
- **Artefakty M2:** diagram i przepływ danych — [dokument 03](03-architektura.md); model zagrożeń — [dokument 04](04-model-zagrozen.md); backlog — [dokument 10](10-backlog-i-harmonogram.md) i [Issues](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues); dowód wykonalności — [dokument 13](13-dowod-wykonalnosci.md), kod `poc/`, dowody `evidence/poc/`.
- **Dowód wykonalności (23.11.2026):**

| PoC | Wynik | Najważniejsze |
|---|---|---|
| PoC-1 replikacja i promocja | zaliczony, 3/3 przebiegi | promocja repliki 0,17 s; pierwszy zapis 0,32 s po awarii; 0 utraconych potwierdzonych zapisów; replikacja tylko przez tunel z TLS 1.3 i `verify-full` (9/9 testów negatywnych) |
| PoC-2 kopie w S3 | zaliczony, 17/17 testów | odtworzenie do chwili sprzed symulowanego ataku w 1,1 s z identyczną sumą kontrolną; klucz zapisu nie usuwa zablokowanych kopii; wszystkie obiekty zaszyfrowane |
| PoC-3 AI | zaliczony (dane syntetyczne) | mediana wyprzedzenia ostrzeżenia: model M1 7,8 min, metoda progowa B0 1,6 min; 18/18 awarii testowych wykrytych przez obie metody; 0 fałszywych alarmów w 14,8 h (za mało, by potwierdzić limit ≤ 2 na 24 h); dowód wykonalności, nie jakości |

- **Ustalenie bezpieczeństwa T-22:** w typowej konfiguracji SeaweedFS jego wewnętrzne API (filer) bez uwierzytelniania usuwa kopię chronioną Object Lock — wykazane eksperymentem, poprawione (API tylko na loopback), zapisane jako ADR-011, usterka D-01 (zamknięta) i zadanie US-54 na M3.
- **Kluczowe decyzje:** lokalna symulacja chmury w Docker Compose (ADR-001); replikacja asynchroniczna + pgBackRest do S3 (ADR-004); SeaweedFS zamiast zarchiwizowanego MinIO — potwierdzone w PoC-2 (ADR-005); Grafana Alloy zamiast wycofanego Promtail (ADR-007); izolacja API wewnętrznych magazynu (ADR-011).

## 3. Co pozostało przed M2 (27.11.2026)

Zrobione od 23.11.2026: nazwa zespołu uzupełniona, cały zespół ma dostęp do repozytorium, [tablica GitHub Projects](https://github.com/users/kamil-czajowski/projects/1) z całym backlogiem (US-01).

- Przegląd dokumentacji przez właścicieli obszarów i decyzja zespołu o ADR ze statusem „Proponowana”.
- Potwierdzenie przez każdą osobę jej wiersza w rozdziale 6.
- Dostęp do prywatnego repozytorium dla prowadzącego; przypisanie zadań w Issues.
- Powtórzenie PoC-1 i PoC-2 na drugim komputerze zespołu (sprawdzenie powtarzalności, ryzyko P-03).
- Udostępnienie artefaktów do 25.11.2026, 18:30; 5-minutowa prezentacja według [dokumentu 13, rozdział 7](13-dowod-wykonalnosci.md).

## 4. Plan na Sprint 1 i 2 (do M3 11.12 i M4 12.12.2026)

- **Środowisko hybrydowe (M3):** Compose ze strefami i stałymi podsieciami, PKI, brama HAProxy, łącza WAN, replikacja i pgBackRest z SeaweedFS — z konfiguracją sprawdzoną w PoC, w tym izolacją API magazynu (US-54) i testami SEC w CI.
- **Usługa zamówień (M3):** API z kluczami o zakresach, generator danych, pierwszy przepływ end-to-end przez bramę.
- **Monitoring i AI (M4, tor równoległy):** Prometheus, Loki, Grafana, alerty; zbiór danych laboratoryjnych, metody bazowe, model i alert predykcyjny — na bazie potoku z PoC-3.

## 5. Ryzyka i pytania do prowadzącego

- Ryzyko P-02 (złożoność replikacji i kopii) spadło po PoC z 12 do 8. Najwyższe pozostaje P-01: M3 i M4 dzień po dniu — tor AI prowadzimy równolegle od Sprintu 0.
- Czy na M4 wystarczy wstępna ewaluacja modelu (dane laboratoryjne i syntetyczne), a pełna kampania pomiarów będzie na M5?
- Czy lokalny magazyn S3 (SeaweedFS) i odseparowana strefa Cloud/DR spełniają wymóg „chmury lub jej laboratoryjnej symulacji”?
- Czy dokumentacja w Markdown w repozytorium (z możliwością eksportu do PDF) jest akceptowalną formą?
- Audyt M6 (sala PN 4p): czy na sali jest projektor i sieć? Demonstrację przygotowujemy tak, by działała bez Internetu.

## 6. Obszary odpowiedzialności w Sprincie 0

Tabela pokazuje podział odpowiedzialności według ról (RACI z [dokumentu 10](10-backlog-i-harmonogram.md)) i artefakty M2, za które każda osoba odpowiada — **nie jest rozliczeniem, kto co napisał**. Każda osoba potwierdza swój wiersz przed wysłaniem raportu; faktyczny wkład dokumentują historia commitów i recenzji, przypisania w Issues oraz [deklaracje wkładu](szablony/deklaracja-wkladu.md).

| Osoba | Rola | Obszar | Artefakty M2, za które odpowiada | Potwierdzenie |
|---|---|---|---|---|
| Bartek Wadas | Lider / architekt | plan, backlog, architektura i diagramy, integracja | karta projektu (01), wymagania (02), architektura (03), backlog i harmonogram (10), dziennik decyzji (11), prezentacja M2 i raport postępu (13 rozdz. 7, 14) | |
| Kamil Czajowski | Cloud / DevOps | kontenery, infrastruktura, replikacja, kopie, CI/CD i odtwarzalność | kopie i DR — wykonanie (06), środowisko i powtarzalność (12), PoC-1, wspólny kod PoC (obraz PostgreSQL + pgBackRest, PKI, skrypty), repozytorium i backlog w Issues | |
| Krzysztof Sypniewski | Security Engineer | ryzyko, IAM, segmentacja, kopie niezmienne, testy bezpieczeństwa | model zagrożeń (04), mechanizmy bezpieczeństwa (05), testy SEC w planie testów (09), PoC-2, ustalenie T-22 i ADR-011 | |
| Mateusz Niejadlik | AI / Monitoring | telemetria, analiza danych, ewaluacja modelu, alerty | monitoring (07), AI/ML (08), PoC-3 | |
