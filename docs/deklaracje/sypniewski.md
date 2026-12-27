# Deklaracja indywidualnego wkładu — Krzysztof Sypniewski

> Tabele wypełniliśmy tym, co da się sprawdzić w Git i na GitHubie (stan z 27.12.2026). Pola w podwójnych klamrach uzupełnia osoba podpisująca. Bez nich deklaracja nie jest gotowa. Termin: 29.01.2027, 08:00.

| Pole | Wartość |
|---|---|
| Imię i nazwisko | Krzysztof Sypniewski |
| Rola w zespole | Security Engineer |
| Zespół / temat | temat_7 5CiAIN / 07 — Odporna usługa hybrydowa: backup, failover i AI |
| Rola zastępowana | AI / Monitoring |
| Konto GitHub | [`Kris1473`](https://github.com/Kris1473) |

## 1. Zakres odpowiedzialności

Według [karty projektu](../01-karta-projektu.md): model zagrożeń, PKI/TLS, role i uprawnienia, sekrety, magazyn kopii, test integralności, odtwarzanie PITR, testy bezpieczeństwa, reguły alertów.

## 2. Zadania

Zadania przypisane w GitHub Issues. Kolumna „Zmiany w Git” pokazuje, kto podpisał commity, więc nie zawsze jest to osoba przypisana. Własną część pracy opisuje ostatnia kolumna.

| Zadanie | Tytuł | Stan | Zmiany w Git | Mój wkład |
|---|---|---|---|---|
| [US-12](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/12) | Klucze API: uwierzytelnianie kluczem (skróty w bazie) | zrobione | Kamil: [`ab44d4c`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/ab44d4c), [`db07216`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/db07216), [`eca36a3`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/eca36a3) i 2 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-16](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/16) | Lokalne CA i certyfikaty z aliasami WAN (skrypt) | zrobione | Kamil: [`931470f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/931470f), [`fa3273f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fa3273f), [`940a791`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/940a791) i 2 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-21](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/21) | SeaweedFS: TLS, bucket z wersjonowaniem i Object Lock, tożsamości i klucze | zrobione | Kamil: [`e4d0683`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/e4d0683), [`fa3273f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fa3273f), [`940a791`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/940a791) i 2 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-23](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/23) | Skrypt i runbook odtworzenia PITR (RB-02) | zrobione | Mateusz: [`ac6370b`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/ac6370b); Kamil: [`629268c`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/629268c) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-24](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/24) | Test integralności kopii na żądanie (RB-05): verify, test odtworzenia, walidacja danych | zrobione | Mateusz: [`e994e43`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/e994e43) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-29](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/29) | Role PostgreSQL i `pg_hba` tylko `hostssl` | zrobione | Kamil: [`beccb70`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/beccb70), [`fa3273f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fa3273f), [`db99b90`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/db99b90) i 2 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-30](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/30) | Sekrety: Docker secrets, generator, `.gitignore`, gitleaks w pre-commit | zrobione | Kamil: [`931470f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/931470f), [`44cc231`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/44cc231), [`fa3273f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fa3273f) i 2 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-32](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/32) | Testy SEC-01, SEC-02, SEC-04, SEC-06, SEC-09, SEC-10, SEC-12 z dowodami | zrobione | Mateusz: [`ac6370b`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/ac6370b); Kamil: [`16adb1c`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/16adb1c), [`1006b52`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/1006b52), [`731429f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/731429f) i 1 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-33](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/33) | Checklista przeglądu konfiguracji przed audytem | zrobione | Kamil: [`110b759`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/110b759), [`6adf00d`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/6adf00d), [`62f1a20`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/62f1a20) i 4 kolejne | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-37](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/37) | Reguły alertów AL-01, AL-02, AL-04, AL-07, AL-11…AL-13 widoczne w Grafanie | zrobione | konto „Claude”: [`fde6193`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fde6193) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-54](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/54) | Izolacja API wewnętrznych SeaweedFS (loopback) i test regresji SEC-12 — ustalenie T-22 z PoC-2, ADR-011 | zrobione | Kamil: [`5d9e5ed`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/5d9e5ed), [`fa3273f`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/fa3273f) | {{co konkretnie, kiedy i gdzie to widać}} |
| [US-64](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/issues/64) | Testy SEC-03, SEC-05, SEC-07, SEC-08, SEC-11 z dowodami | Should, częściowo | Kamil: [`88f050d`](https://github.com/kamil-czajowski/Odporna-us-uga-hybrydowa-backup-failover-i-AI/commit/88f050d) | {{co konkretnie, kiedy i gdzie to widać}} |

Zadania spoza listy, przy których pracowałam lub pracowałem: {{zadanie, zakres, dowód}}

## 3. Udział w testach i materiałach dowodowych

| Test | Rola (wykonanie, obserwacja, analiza) | Dowód (`evidence/…`) |
|---|---|---|
| {{np. DR-01}} | {{rola}} | {{katalog}} |

## 4. Udział w dokumentacji

{{dokumenty i rozdziały, z odnośnikami do commitów}}

## 5. Commity i pull requesty

- {{commity, pull requesty, przeglądy, próby na żywo i inne prace — każda z odnośnikiem albo datą}}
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
| Mateusz Niejadlik | {{podpis}} |
