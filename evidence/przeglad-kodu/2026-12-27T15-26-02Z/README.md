# Przegląd kodu przed audytem: próba przed poprawkami i po nich

Przegląd kodu z 27.12.2026 wskazał miejsca, w których narzędzia kontrolne milczały zamiast zgłosić problem. Na dwóch świeżych środowiskach powtórzyliśmy te same sytuacje: przed poprawkami (commit `d3977cb`) i po nich (commit `1006b52`). Usterki D-14…D-18 opisuje `docs/09-plan-testow.md`, rozdział 9.

| Sytuacja | Przed | Po |
|---|---|---|
| Zatrzymana sonda `blackbox` (D-16) | po 100 s nie działa żaden alert: AL-01 i AL-02 milczą, AL-12 i AL-16 oczekują | po 45 s działają AL-01 i AL-02 |
| Zatrzymany eksporter metryk bazy w DR (D-14) | `make audit` go nie zauważa | trzy kontrole NIEZGODNE: K-40, K-41, K-47 |
| Szukanie sekretów w logach, K-17 (D-14) | 19 wartości, bez skrótów kluczy API i kluczy prywatnych | 40 wartości |
| Domyślna retencja kopii, K-30 (D-14) | przegląd wywoływał skrypt, który brak retencji sam naprawia | przegląd tylko porównuje (test regresji w `tests/infra/test_config_review.py`) |
| Zapytanie o klucz API dłuższe niż 500 ms (D-17) | pełny skrót klucza w logu bazy: 1 raz | 0 razy, w logu zostaje ucięty początek |

- `przed/`, `po/` — skrypty prób, zapis konsoli i wyniki przeglądu. Skrót klucza w zapisie konsoli zastąpiliśmy opisem.
- W środowisku „przed” usługa `ai-predictor` nie działała, dlatego AL-16 oczekuje, a K-41 jest odstępstwem.
- D-15 (INT-02 bez kontenera) i D-18 (przekroczony czas) mają testy regresji w `tests/infra/test_usterki.py`. Nie powtarzaliśmy ich na środowisku, bo pierwsza z nich usuwa dane.
- Próba negatywna po poprawkach: `evidence/US-33/2026-12-27T15-34-16Z-proba-negatywna/`.
