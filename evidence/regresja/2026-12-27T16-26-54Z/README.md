# Regresja DR-01 i DR-02 po poprawkach (27.12.2026)

> **Środowisko:** izolowane laboratorium (Docker w kontenerze, arm64), w każdym przebiegu świeże wolumeny i 200 000 zamówień ·
> **Commit:** `de7955e`

Po głównej kampanii (po 6 przebiegów) poprawiliśmy `scripts/restore.py` (D-13) i wspólną bibliotekę skryptów (D-18), dlatego
powtórzyliśmy oba testy na końcowej wersji kodu. Tych przebiegów nie doliczamy do statystyk z
[dokumentu 09](../../../docs/09-plan-testow.md#102-przełączenie-i-odtworzenie-dr-01-dr-02).

| Test | Wynik | Od awarii do działającej usługi | Praca skryptu | Utracone zapisy |
|---|---|---|---|---|
| [DR-01](DR-01/report.json) | zaliczony | 36,7 s | 4,6 s | 0 |
| [DR-02](DR-02/report.json) | zaliczony | 27,8 s | 16,6 s | 0 |

DR-02 wyszedł o 1,7 s wolniej niż najwolniejszy przebieg kampanii (26,1 s), dużo poniżej celu 30 min. Dłużej trwały archiwizacja
segmentu (1,4 s zamiast 0,3–0,4 s) i odtworzenie z S3 (6,1 s zamiast 2,4–4,9 s), a tych kroków poprawki nie zmieniały. Laptop był
wtedy obciążony: obok działały dwa laboratoria z przebiegami AI. Krok, który poprawka zmieniła (podmiana danych i start bazy),
trwał 7,1 s, czyli tyle co w kampanii (4,2–7,6 s).
