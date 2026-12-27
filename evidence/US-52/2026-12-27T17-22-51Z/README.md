# US-52 — końcowa ocena modelu AI (27.12.2026)

> **Plan i zasady oceny:** [docs/08, rozdział 10.1](../../../docs/08-ai-ml.md#101-ocena-końcowa-na-nowych-przebiegach-us-52), zapisane
> przed przebiegami · **Środowisko:** dwa izolowane laboratoria (Docker w kontenerze, arm64) na jednym laptopie, każdy
> przebieg na świeżych wolumenach · **Na żywo działał** model z M4 (`lab-20261211.1558`)

| Katalog | Zawartość |
|---|---|
| `przebiegi/A`, `przebiegi/B`, `przebiegi/C` | dane wejściowe: `dane.json` (sygnały co 15 s, sonda Edge co 5 s, ryzyko podane na żywo) i `wstrzykniecia.jsonl` |
| `przebiegi/C-przerwany` | S7 przerwany ręcznie po 57 min; jest w nim fałszywy alarm (D-12), więc zostaje w ocenie |
| `model-m4/` | ocena modelu z M4; **ona rozstrzyga o NFR-06** (`serie-A-C/`), seria B osobno |
| `po-poprawce/` | ta sama ocena dla modelu bez sygnału „liczba połączeń z bazą” (`lab-20261227.1310`); `po-treningu/` obejmuje tylko przebiegi nowsze niż jego trening |
| `alerty-na-zywo.json` | wszystkie alerty, które w czasie przebiegów naprawdę odpaliły w Prometheusie (sekundy od startu). W pierwszych 40 s części przebiegów widać jeszcze alerty po przebudowie środowiska; do wyników ich nie liczymy |

W każdym katalogu oceny: `wyniki.md` (tabele), `metrics.json` (pełne liczby) i `ryzyko-<przebieg>.csv/.png` (ryzyko w czasie).

**Chwila awarii.** W ocenie to pierwsza nieudana sonda `/ready` (co 5 s), tak jak przy treningu. W tabeli alertów w dokumencie 08
to chwila zatrzymania bazy z dziennika scenariusza, wcześniejsza o 2–9 s. Stąd małe różnice między `wyniki.md` a tamtą tabelą.

**Epizody AL-11.** Ocena łączy odpalenia z przerwą krótszą niż 2 min w jeden epizod, dlatego jest ich mniej niż odpaleń
w `alerty-na-zywo.json`.

Pominięty jest jeden przebieg: S1 z ziarnem 2003 przerwany ręcznie o 13:22 UTC, zanim scenariusz odciął łącze. Powtórzyliśmy go
w całości (`przebiegi/A/2026-12-27T15-22-35Z-S1`).

## Dodatkowe sprawdzenie: czy wystarczyłby wyższy próg?

Nie było go w planie, policzyliśmy je po obejrzeniu wyników. Źródło: sygnał `wal_free` w `dane.json` (co 15 s) i ostatni pomiar
zapisany w `wstrzykniecia.jsonl`.

| Przebieg | Wolne w zwykłej pracy | Ostatni pomiar przed awarią | Próg 10% przed awarią | Próg 30% przed awarią |
|---|---|---|---|---|
| A, ziarno 2001 | 33–67% | 16 MiB (8%), 2,3 s przed awarią | 55 s | 2 min 55 s |
| A, ziarno 2002 | 33–92% | 48 MiB (25%), 1,8 s przed awarią | wcale | wcale |
| A, ziarno 2003 | 33–67% | 32 MiB (17%), 1,9 s przed awarią | wcale | 1 min 45 s |
| B, ziarno 3001 | 33–67% | 32 MiB (17%), 0,9 s przed awarią | wcale | 3 min 55 s |
| B, ziarno 3002 | 33–67% | 16 MiB (8%), 4,5 s przed awarią | 2 min 40 s | 2 min 40 s |

Baza zajmuje ostatnie segmenty WAL (po 16 MiB) niemal naraz, dlatego dysk potrafi zapełnić się z 17–25% wolnego w dwie sekundy.
W zwykłej pracy wolne spadało do 33%, więc próg powyżej 30% dawałby fałszywe alarmy, a próg 30% ominąłby jedną z trzech awarii
serii A.

## Jak powtórzyć ocenę

Poprawiony model jest w `ai/model`, więc wystarczy (w katalogu `ai/`, z zależnościami z `requirements.txt`):

```bash
python -m feniks_ai final --odtworzenie --model model --evidence /tmp/ocena ../evidence/US-52/2026-12-27T17-22-51Z/przebiegi/A ../evidence/US-52/2026-12-27T17-22-51Z/przebiegi/C ../evidence/US-52/2026-12-27T17-22-51Z/przebiegi/C-przerwany
```

Model z M4 trzeba najpierw przywrócić razem z jego listą sygnałów, a potem uruchomić to samo polecenie bez `--odtworzenie`:

```bash
git checkout 5121938 -- ai/feniks_ai/signals.py ai/model
```
