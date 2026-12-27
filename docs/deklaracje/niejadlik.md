# Deklaracja indywidualnego wkładu — Mateusz Niejadlik

> Tabele wypełniliśmy tym, co da się sprawdzić w Git i na GitHubie (stan z 27.12.2026). Pola w podwójnych klamrach uzupełnia osoba podpisująca. Bez nich deklaracja nie jest gotowa. Termin: 29.01.2027, 08:00.

| Pole | Wartość |
|---|---|
| Imię i nazwisko | Mateusz Niejadlik |
| Rola w zespole | AI / Monitoring |
| Zespół / temat | temat_7 5CiAIN / 07 — Odporna usługa hybrydowa: backup, failover i AI |
| Rola zastępowana | Security Engineer |
| Konto GitHub | [`rvbv`](https://github.com/rvbv); podpisy w Git: `Matik_JR`, `rvbv` |

## 1. Zakres odpowiedzialności

Według [karty projektu](../01-karta-projektu.md): Prometheus, Grafana, dashboard D1, dane i model AI, alert predykcyjny, pomiary i analiza RTO/RPO.

## 2. Zadania

Zadania przypisane w GitHub Issues. Kolumna „Zmiany w Git” pokazuje, kto podpisał commity, więc nie zawsze jest to osoba przypisana. Własną część pracy opisuje ostatnia kolumna.

| Zadanie | Tytuł | Stan | Zmiany w Git | Mój wkład |
|---|---|---|---|---|
| [US-34](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/34) | Prometheus, exportery, sondy blackbox, odbiór remote-write | zrobione | konto „Claude”: [`fde6193`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fde6193) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-35](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/35) | Agent Alloy dla metryk (jeden dla obu ośrodków) | zrobione | konto „Claude”: [`fde6193`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fde6193) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-36](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/36) | Dashboard D1 „Ciągłość działania” jako kod | zrobione | Kamil: [`569f01f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/569f01f), [`817c075`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/817c075), [`175f9b7`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/175f9b7) i 2 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-39](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/39) | Zbiór danych: eksport z Prometheusa, generator syntetyczny, etykiety | zrobione | Mateusz: [`42bbf62`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/42bbf62), [`c3ba2b3`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/c3ba2b3) | {{potwierdź albo popraw zakres}} |
| [US-40](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/40) | Metoda bazowa B0 (progi) | zrobione | — | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-41](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/41) | Model M1, ewaluacja, karta modelu | zrobione | Mateusz: [`596f430`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/596f430), [`c3ba2b3`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/c3ba2b3), [`03fd06d`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/03fd06d) | {{potwierdź albo popraw zakres}} |
| [US-42](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/42) | Usługa `ai-predictor` i alert predykcyjny AL-11 | zrobione | Mateusz: [`42bbf62`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/42bbf62) | {{potwierdź albo popraw zakres}} |
| [US-44](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/44) | `rpo-probe`: zapisy kontrolne, sonda, raport RTO/RPO | zrobione | Mateusz: [`e994e43`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/e994e43) | {{potwierdź albo popraw zakres}} |
| [US-51](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/51) | Analiza pomiarów RTO/RPO: statystyki, wykresy, tabela w dokumencie 06 | zrobione | Mateusz: [`ac6370b`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/ac6370b), [`a51f821`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/a51f821); Kamil: [`a2a56a1`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/a2a56a1) | {{potwierdź albo popraw zakres}} |
| [US-52](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/52) | Raport ewaluacji AI (AI-01, AI-02) i ograniczenia | zrobione | Kamil: [`a911e68`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/a911e68), [`1baeef7`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/1baeef7), [`55e932a`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/55e932a) i 6 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-70](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/70) | Test fałszywych alarmów AI-03 i jego raport | zrobione | Kamil: [`bb794e1`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/bb794e1), [`1012ad8`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/1012ad8) | {{co konkretnie, kiedy i gdzie to widać}} |

Zadania spoza listy, przy których pracowałam lub pracowałem: {{zadanie, zakres, dowód}}

## 3. Udział w testach i materiałach dowodowych

| Test | Rola (wykonanie, obserwacja, analiza) | Dowód (`evidence/…`) |
|---|---|---|
| {{np. DR-01}} | {{rola}} | {{katalog}} |

## 4. Udział w dokumentacji

{{dokumenty i rozdziały, z odnośnikami do commitów}}

## 5. Commity i pull requesty

- Commity w `main` i na gałęzi końcowej, bez scaleń: **19**, z tego 19 z dopiskiem współautora „Claude” (stan przed dodaniem tego pliku).
- Autorstwo: [PR #78](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/78), [#79](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/pull/79) (scalone). Scalenia wykonane: #59, #72, #77, #78, #79.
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
| Kamil Czajowski | {{podpis}} |
| Krzysztof Sypniewski | {{podpis}} |
