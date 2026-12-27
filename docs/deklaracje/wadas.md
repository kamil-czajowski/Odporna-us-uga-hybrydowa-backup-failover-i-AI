# Deklaracja indywidualnego wkładu — Bartek Wadas

> Tabele wypełniliśmy tym, co da się sprawdzić w Git i na GitHubie (stan z 27.12.2026). Pola w podwójnych klamrach uzupełnia osoba podpisująca. Bez nich deklaracja nie jest gotowa. Termin: 29.01.2027, 08:00.

| Pole | Wartość |
|---|---|
| Imię i nazwisko | Bartek Wadas |
| Rola w zespole | Lider / architekt |
| Zespół / temat | temat_7 5CiAIN / 07 — Odporna usługa hybrydowa: backup, failover i AI |
| Rola zastępowana | Cloud / DevOps |
| Konto GitHub | [`Aftwave`](https://github.com/Aftwave); podpisy w Git: `Bartłomiej Wadas` |

## 1. Zakres odpowiedzialności

Według [karty projektu](../01-karta-projektu.md): backlog i harmonogram, architektura i diagramy, integracja, usługa zamówień, brama HAProxy, dokumentacja, prezentacja.

## 2. Zadania

Zadania przypisane w GitHub Issues. Kolumna „Zmiany w Git” pokazuje, kto podpisał commity, więc nie zawsze jest to osoba przypisana. Własną część pracy opisuje ostatnia kolumna.

| Zadanie | Tytuł | Stan | Zmiany w Git | Mój wkład |
|---|---|---|---|---|
| [US-06](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/6) | Asynchroniczny raport postępu (październik–listopad) | zrobione | — | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-07](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/7) | Dziennik decyzji (ADR) aktualizowany co sprint | zrobione | Kamil: [`c69d2cd`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/c69d2cd) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-08](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/8) | Dokumentacja końcowa i deklaracje wkładu | gotowe do odbioru M7 | Kamil: [`c09c69e`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/c09c69e), [`59f7d85`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/59f7d85), [`f83f26d`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/f83f26d) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-09](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/9) | Prezentacja (22 min), scenariusz demonstracji, nagranie zapasowe | gotowe do odbioru M7 | Kamil: [`a2de274`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/a2de274), [`f83f26d`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/f83f26d) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-10](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/10) | API zamówień (bez usuwania, statusy, walidacja, OpenAPI) | zrobione | Bartek: [PR #59](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/59); Kamil: [`314919f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/314919f), [`af4e5ad`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/af4e5ad) | {{potwierdź albo popraw zakres}} |
| [US-11](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/11) | `/health/live`, `/health/ready` (kontrola zapisywalności bazy), `/metrics` | zrobione | Bartek: [PR #59](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/59); Kamil: [`efd8ed9`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/efd8ed9), [`314919f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/314919f), [`af4e5ad`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/af4e5ad) | {{potwierdź albo popraw zakres}} |
| [US-13](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/13) | Generator danych syntetycznych i złota suma kontrolna | zrobione | Kamil: [`6763356`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/6763356), [`af65c69`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/af65c69), [`acc074f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/acc074f) i 2 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-17](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/17) | Brama HAProxy: TLS, health-check, serwer zapasowy, runtime API, plik stanu, metryki | zrobione | Kamil: [`0791f01`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/0791f01), [`1b79500`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/1b79500), [`e037721`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/e037721) i 2 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-19](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/19) | Makefile: init, up, down, seed, status, backup, failover, restore, chaos, test | zrobione | Kamil: [`66a3195`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/66a3195), [`e037721`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/e037721), [`563678c`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/563678c) i 3 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-47](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/47) | Lista usterek i działania korygujące | zrobione | Kamil: [`32060cf`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/32060cf), [`fbfe8c1`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fbfe8c1), [`f7be882`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/f7be882) i 3 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |

Zadania spoza listy, przy których pracowałam lub pracowałem: {{zadanie, zakres, dowód}}

## 3. Udział w testach i materiałach dowodowych

| Test | Rola (wykonanie, obserwacja, analiza) | Dowód (`evidence/…`) |
|---|---|---|
| {{np. DR-01}} | {{rola}} | {{katalog}} |

## 4. Udział w dokumentacji

{{dokumenty i rozdziały, z odnośnikami do commitów}}

## 5. Commity i pull requesty

- Commity w `main` i na gałęzi końcowej, bez scaleń: **1** (stan przed dodaniem tego pliku).
- Autorstwo: [PR #59](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/59) — API zamówień i endpointy zdrowia (1056 dodanych wierszy, scalony).
- Formalne recenzje (GitHub Reviews): w repozytorium nie ma żadnej.

## 6. Korzystanie z asystenta AI

{{do czego użyto asystenta, co sprawdzono lub zmieniono samodzielnie}}

## 7. Współpraca i udział

- Wspólna praca, zastępstwa, przekazanie wiedzy: {{opis}}
- Szacunkowy udział uzgodniony w zespole: {{…}} %

## 8. Oświadczenie

Oświadczam, że powyższe informacje są zgodne z prawdą i znajdują potwierdzenie w historii repozytorium lub we wskazanych materiałach.

Data: {{data}} · Podpis: {{podpis}}

Potwierdzenie pozostałych członków zespołu:

| Imię i nazwisko | Podpis |
|---|---|
| Kamil Czajowski | {{podpis}} |
| Mateusz Niejadlik | {{podpis}} |
| Krzysztof Sypniewski | {{podpis}} |
