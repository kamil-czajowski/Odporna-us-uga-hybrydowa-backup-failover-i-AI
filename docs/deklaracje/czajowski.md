# Deklaracja indywidualnego wkładu — Kamil Czajowski

> Tabele wypełniliśmy tym, co da się sprawdzić w Git i na GitHubie (stan z 27.12.2026). Pola w podwójnych klamrach uzupełnia osoba podpisująca. Bez nich deklaracja nie jest gotowa. Termin: 29.01.2027, 08:00.

| Pole | Wartość |
|---|---|
| Imię i nazwisko | Kamil Czajowski |
| Rola w zespole | Cloud / DevOps |
| Zespół / temat | temat_7 5CiAIN / 07 — Odporna usługa hybrydowa: backup, failover i AI |
| Rola zastępowana | Lider / architekt |
| Konto GitHub | [`kamil-czajowski`](https://github.com/kamil-czajowski); podpisy w Git: `Kamil Czajowski`, `kamil_czajowski` |

## 1. Zakres odpowiedzialności

Według [karty projektu](../01-karta-projektu.md): Docker Compose i sieci, symulacja WAN, replikacja PostgreSQL, pgBackRest, failover, CI, scenariusze awarii.

## 2. Zadania

Zadania przypisane w GitHub Issues. Kolumna „Zmiany w Git” pokazuje, kto podpisał commity, więc nie zawsze jest to osoba przypisana. Własną część pracy opisuje ostatnia kolumna.

| Zadanie | Tytuł | Stan | Zmiany w Git | Mój wkład |
|---|---|---|---|---|
| [US-05](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/5) | Dowód wykonalności: replikacja z promocją, kopia do S3 z odtworzeniem i blokadą usuwania | zrobione | — | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-15](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/15) | Compose: strefy, sieci według dokumentu 03 (bez `inet-link`), profile, limity zasobów, etykiety | zrobione | Kamil: [`d50d3d7`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/d50d3d7), [`d8e45ba`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/d8e45ba), [`50b1866`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/50b1866) i 2 kolejne | {{potwierdź albo popraw zakres}} |
| [US-18](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/18) | Łącze WAN `vpn-link` (Toxiproxy) | zrobione | Kamil: [`d50d3d7`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/d50d3d7), [`50b1866`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/50b1866) | {{potwierdź albo popraw zakres}} |
| [US-20](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/20) | Replikacja strumieniowa Edge → DR (TLS, slot, hot standby, archive-get) | zrobione | Kamil: [`9516289`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/9516289), [`8585046`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/8585046), [`2c9e5bf`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/2c9e5bf) i 3 kolejne | {{potwierdź albo popraw zakres}} |
| [US-22](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/22) | pgBackRest: archiwizacja WAL, kopie pełne i różnicowe, szyfrowanie, harmonogram, retencja | zrobione | Kamil: [`5344010`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/5344010), [`8585046`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/8585046), [`2c9e5bf`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/2c9e5bf) i 2 kolejne | {{potwierdź albo popraw zakres}} |
| [US-26](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/26) | Skrypt failover (odgrodzenie, promocja, weryfikacja, log czasów) | zrobione | Mateusz: [`ac6370b`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/ac6370b) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-38](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/38) | Scenariusze awarii S1, S5, S6, S7 (chaos) z logiem wstrzyknięć | zrobione | Kamil: [`bdba6d7`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/bdba6d7), [`25f0b9b`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/25f0b9b), [`b8e216c`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/b8e216c) i 10 kolejne | {{potwierdź albo popraw zakres}} |
| [US-45](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/45) | DR-01 i DR-02 po co najmniej 3 przebiegi z dowodami | zrobione | Mateusz: [`ac6370b`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/ac6370b), [`a51f821`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/a51f821); Kamil: [`a2a56a1`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/a2a56a1), [`be5f453`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/be5f453) | {{potwierdź albo popraw zakres}} |
| [US-48](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/48) | CI: ruff, pytest, walidacja Compose, gitleaks | zrobione | Kamil: [`bbfefc0`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/bbfefc0), [`92aa596`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/92aa596), [`df88cfc`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/df88cfc) i 1 kolejne | {{potwierdź albo popraw zakres}} |
| [US-68](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/68) | DR-01 i DR-02: uzupełnienie do 5 przebiegów | zrobione | Kamil: [`a2a56a1`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/a2a56a1) | {{potwierdź albo popraw zakres}} |

Zadania spoza listy, przy których pracowałam lub pracowałem: {{zadanie, zakres, dowód}}

## 3. Udział w testach i materiałach dowodowych

| Test | Rola (wykonanie, obserwacja, analiza) | Dowód (`evidence/…`) |
|---|---|---|
| {{np. DR-01}} | {{rola}} | {{katalog}} |

## 4. Udział w dokumentacji

{{dokumenty i rozdziały, z odnośnikami do commitów}}

## 5. Commity i pull requesty

- Commity w `main` i na gałęzi końcowej, bez scaleń: **107**, z tego 107 z dopiskiem współautora „Claude” (stan przed dodaniem tego pliku).
- Autorstwo: [PR #57](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/57), [#58](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/58), [#72](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/72), [#77](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/77) (scalone) oraz [#73](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/73)–[#76](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/76), których zmiany weszły do `main` w PR #78. Scalenia wykonane: #57, #58.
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
| Bartek Wadas | {{podpis}} |
| Krzysztof Sypniewski | {{podpis}} |
| Mateusz Niejadlik | {{podpis}} |
