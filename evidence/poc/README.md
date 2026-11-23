# Dowody — dowód wykonalności (PoC)

Materiał dowodowy do [dokumentu 13](../../docs/13-dowod-wykonalnosci.md). Każdy katalog z znacznikiem czasu to jedno uruchomienie skryptu PoC — pliki są generowane automatycznie, a sekrety wycinane z nich przed zapisem (`<REDACTED>`). Kod PoC i instrukcja powtórzenia: [`poc/README.md`](../../poc/README.md).

| PoC | Katalog | Wynik | Najważniejsze pliki |
|---|---|---|---|
| PoC-1 — replikacja przez tunel i promocja repliki | [`PoC-1/2026-11-23T11-38-59Z/`](PoC-1/2026-11-23T11-38-59Z/) | **SUKCES** — 3/3 przebiegi, 9/9 testów TLS, segmentacji i uprawnień w każdym | [`podsumowanie.md`](PoC-1/2026-11-23T11-38-59Z/podsumowanie.md), `wyniki.json`, `przebieg-N/` (logi `db-primary`, `db-replica`, `vpn-link`, sondy RPO) |
| PoC-2 — kopie pgBackRest w SeaweedFS, Object Lock, PITR | [`PoC-2/2026-11-23T11-45-44Z/`](PoC-2/2026-11-23T11-45-44Z/) | **SUKCES** — 17/17 testów | [`podsumowanie.md`](PoC-2/2026-11-23T11-45-44Z/podsumowanie.md), `wyniki.json`, `logi/` (pgBackRest: kopia, odtworzenie, verify; PostgreSQL po odtworzeniu; SeaweedFS) |
| PoC-3 — wczesne ostrzeganie na danych syntetycznych | [`PoC-3/`](PoC-3/) | **SUKCES** — kryterium spełnione: mediana wyprzedzenia M1 7,8 min, B0 1,6 min | [`wyniki.md`](PoC-3/wyniki.md), `metrics.json`, `wykres-s1.png` (wykres na slajd), `run.log` |
| Ustalenie T-22 — API filera SeaweedFS omija Object Lock | [`PoC-2/2026-11-23-ustalenie-filer/`](PoC-2/2026-11-23-ustalenie-filer/) | podatność potwierdzona przy domyślnej konfiguracji; poprawka w PoC-2 (S3-SEG-01) | [`wynik-eksperymentu.txt`](PoC-2/2026-11-23-ustalenie-filer/wynik-eksperymentu.txt) |

PoC-3 zapisuje wynik wprost do `PoC-3/` (bez katalogu ze znacznikiem czasu) — potok jest deterministyczny (ziarno 42), więc ponowne uruchomienie odtwarza te same liczby i ten sam wykres.

## Weryfikacja integralności dowodów

Każdy katalog zawiera `SHA256SUMS`. Sprawdzenie (macOS: `shasum -a 256`, Linux: `sha256sum`):

```bash
cd evidence/poc/PoC-1/2026-11-23T11-38-59Z && shasum -a 256 -c SHA256SUMS
```

## Środowisko wykonania

Wszystkie przebiegi z 23.11.2026 wykonano na stacji Cloud/DevOps: macOS (arm64), Docker 29.7.2, Compose 5.3.1, 10 CPU i 7,7 GiB RAM dla Dockera. Obrazy: `postgres:18` (18.7) z pgBackRest 2.60.1 z PGDG, `chrislusf/seaweedfs:4.54`, `ghcr.io/shopify/toxiproxy:2.13.0`, `amazon/aws-cli:2.42.1` — identyfikatory obrazów są w `wyniki.json` każdego przebiegu. PoC-3: Python 3.13 w wirtualnym środowisku, scikit-learn 1.9.1, numpy 2.5.5 — pełna lista w `poc/poc3-ai/requirements.txt`.
