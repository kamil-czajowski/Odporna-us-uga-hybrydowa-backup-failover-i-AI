#!/usr/bin/env python3
"""Ruch syntetyczny przez bramę (C22, ADR-012): klienci ACME przeglądają i składają zamówienia.

Użycie: make load [RPS=5] [CZAS=60]   albo   python3 scripts/loadgen.py --rps 5 --czas-s 60 [--json plik]

Żądania wychodzą o stałych porach (model otwarty), więc zator po stronie usługi widać w czasach odpowiedzi,
a nie w mniejszej liczbie żądań. Na 5 żądań: 4 odczyty (lista albo jedno zamówienie) i 1 nowe zamówienie.
Co 10 s wypisuje podsumowanie, na końcu — dostępność, czasy odpowiedzi i najdłuższą przerwę widzianą przez
klienta. Klucz: `api_key_loadgen`. Brama przyjmuje 200 żądań na 10 s z jednego klucza, stąd limit --rps.

Zamówienia zostają w bazie (API nie usuwa zamówień); złota suma danych startowych się nie zmienia.
Nie uruchamiać w przebiegach uczących i testowych AI — model uczono bez ruchu użytkowników (dokument 08, §10).
"""
from __future__ import annotations

import argparse
import http.client
import json
import math
import random
import ssl
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from opslib import SECRETS, https, iso, secret

HOST, PORT, MAX_RPS = "localhost", 8443, 15
KLIENCI = 2000                                   # scripts/seed.py: 2000 klientów
_watek = threading.local()


def zadanie(rng: random.Random, i: int, skus: list[str]) -> tuple[str, str, dict | None]:
    """i-te żądanie: co piąte to nowe zamówienie, pozostałe to odczyty."""
    if i % 5 == 4:
        wybrane = rng.sample(skus, rng.randint(1, min(4, len(skus))))
        pozycje = [{"sku": s, "quantity": rng.randint(1, 20)} for s in wybrane]
        return "POST", "/api/v1/orders", {"customer_id": rng.randint(1, KLIENCI), "items": pozycje}
    if rng.random() < 0.5:
        return "GET", f"/api/v1/orders?limit=20&customer_id={rng.randint(1, KLIENCI)}", None
    return "GET", f"/api/v1/orders/{rng.randint(1, 5000)}", None


def percentyl(x: list[float], p: float) -> float:
    """Percentyl metodą najbliższej rangi (jak w scripts/dr_report.py)."""
    return sorted(x)[max(0, math.ceil(p / 100 * len(x)) - 1)] if x else float("nan")


def podsumowanie(w: list[tuple[float, int, float]]) -> dict:
    """w: (chwila zakończenia od startu [s], kod HTTP albo 0 = brak odpowiedzi, czas odpowiedzi [ms])."""
    kody: dict[str, int] = {}
    for _, k, _ in w:
        kody[str(k)] = kody.get(str(k), 0) + 1
    ok = sorted(t for t, k, _ in w if 200 <= k < 300)
    ms = [m for _, k, m in w if 200 <= k < 300]
    # początek i koniec pomiaru też są granicami: awaria trwająca do końca to najdłuższa przerwa, nie jej brak
    granice = [0.0, *ok, max((t for t, _, _ in w), default=0.0)]
    return {"zadania": len(w), "kody": dict(sorted(kody.items())),
            "dostepnosc": len(ok) / len(w) if w else float("nan"),
            "p50_ms": percentyl(ms, 50), "p95_ms": percentyl(ms, 95), "max_ms": max(ms, default=float("nan")),
            "najdluzsza_przerwa_s": max(b - a for a, b in zip(granice, granice[1:], strict=False))}


def wyslij(ctx: ssl.SSLContext, klucz: str, metoda: str, sciezka: str, tresc: dict | None) -> int:
    """Kod HTTP; 0 = brak odpowiedzi. Połączenie jest utrzymywane w wątku i odnawiane po błędzie."""
    c = getattr(_watek, "c", None) or http.client.HTTPSConnection(HOST, PORT, timeout=10, context=ctx)
    _watek.c = c
    try:
        c.request(metoda, sciezka, json.dumps(tresc) if tresc else None,
                  {"X-API-Key": klucz, "Content-Type": "application/json"})
        r = c.getresponse()
        r.read()
        return r.status
    except (OSError, http.client.HTTPException):
        c.close()
        _watek.c = None
        return 0


def linia(s: dict) -> str:
    kody = "  ".join(f"{'brak odpowiedzi' if k == '0' else k}: {n}" for k, n in s["kody"].items())
    return f"{s['zadania']:4d} żądań  {kody}  p95 {s['p95_ms']:.0f} ms"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rps", type=float, default=5)
    ap.add_argument("--czas-s", type=float, default=60, help="0 = do Ctrl+C")
    ap.add_argument("--ziarno", type=int, default=42)
    ap.add_argument("--json", help="zapisz podsumowanie do pliku")
    a = ap.parse_args()
    if not 0 < a.rps <= MAX_RPS:
        ap.error(f"--rps: od 0 do {MAX_RPS} (limit bramy: 200 żądań na 10 s z jednego klucza)")
    ctx = ssl.create_default_context(cafile=str(SECRETS / "pki" / "ca.crt"))
    klucz, rng = secret("api_key_loadgen"), random.Random(a.ziarno)
    # produkty z istniejących zamówień; wycofane (ok. 5%) API wymienia w odpowiedzi 422 i te odrzucamy
    zamowienia = [https("GET", f"/api/v1/orders/{n}", key=klucz) for n in range(1, 9)]
    skus = sorted({p["sku"] for kod, z in zamowienia if kod == 200 for p in z["items"]})
    if skus:
        kod, tresc = https("POST", "/api/v1/orders", key=klucz,
                           body={"customer_id": 1, "items": [{"sku": k, "quantity": 1} for k in skus]})
        skus = [k for k in skus if kod == 201 or (kod == 422 and k not in str(tresc))]
    if not skus:
        print(f"brak danych w usłudze (kod {zamowienia[0][0]}) — najpierw make up i make seed", file=sys.stderr)
        return 2
    wyniki: list[tuple[float, int, float]] = []
    start, i, wypisane, nastepny = time.monotonic(), 0, 0, 10.0
    czas_startu = iso()

    def jedno(m: str, s: str, t: dict | None, plan: float) -> None:
        kod = wyslij(ctx, klucz, m, s, t)
        teraz = time.monotonic() - start
        wyniki.append((teraz, kod, (teraz - plan) * 1000))        # od planowanej chwili, z czekaniem na wątek

    with ThreadPoolExecutor(32) as pula:
        try:
            while not a.czas_s or i / a.rps < a.czas_s:
                plan = i / a.rps
                time.sleep(max(0.0, plan - (time.monotonic() - start)))
                pula.submit(jedno, *zadanie(rng, i, skus), plan)
                i += 1
                if plan >= nastepny:
                    porcja, wypisane = wyniki[wypisane:], len(wyniki)
                    print(f"{iso()[11:19]}  {linia(podsumowanie(porcja))}", flush=True)
                    nastepny += 10
        except KeyboardInterrupt:
            pass
    s = podsumowanie(wyniki)
    print(f"RAZEM     {linia(s)}  p50 {s['p50_ms']:.0f} ms  maks. {s['max_ms']:.0f} ms\n"
          f"Dostępność widziana przez klienta: {100 * s['dostepnosc']:.2f}%, "
          f"najdłuższa przerwa bez udanej odpowiedzi: {s['najdluzsza_przerwa_s']:.1f} s")
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"narzedzie": "loadgen", "start": czas_startu, "rps": a.rps, "ziarno": a.ziarno, **s},
                      f, ensure_ascii=False, indent=2)
            f.write("\n")
    return 0 if s["zadania"] and s["dostepnosc"] == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
