#!/usr/bin/env python3
"""D-03 — jak długo klient czeka na odpowiedź bramy po nagłej awarii ośrodka Edge (S5: docker kill).

Co 0,25 s wysyła GET /api/v1/orders/1 przez bramę (każde żądanie w osobnym wątku i połączeniu),
po 5 s zabija app-primary i db-primary, a po 30 s kończy. Zapisuje CSV: chwila wysłania względem awarii,
kod HTTP, czas odpowiedzi. Użycie: pomiar.py <plik.csv>
"""
import csv
import http.client
import pathlib
import ssl
import subprocess
import sys
import threading
import time

ctx = ssl.create_default_context(cafile="secrets/pki/ca.crt")
klucz = pathlib.Path("secrets/api_key_loadgen").read_text().strip()
wiersze, blokada = [], threading.Lock()


def zadanie(t0: float) -> None:
    start = time.monotonic()
    try:
        c = http.client.HTTPSConnection("localhost", 8443, context=ctx, timeout=60)
        c.request("GET", "/api/v1/orders/1", headers={"X-API-Key": klucz})
        r = c.getresponse()
        r.read()
        kod = r.status
    except Exception as e:  # noqa: BLE001
        kod = type(e).__name__
    with blokada:
        wiersze.append((round(start - t0, 3), kod, round(time.monotonic() - start, 3)))


awaria = time.monotonic() + 5
zabite = False
watki = []
while time.monotonic() < awaria + 30:
    if not zabite and time.monotonic() >= awaria:
        zabite = True
        polecenie = ["docker", "kill", "feniks-app-primary-1", "feniks-db-primary-1"]
        threading.Thread(target=subprocess.run, args=(polecenie,), kwargs={"stdout": subprocess.DEVNULL}).start()
    w = threading.Thread(target=zadanie, args=(awaria,))
    w.start()
    watki.append(w)
    time.sleep(0.25)
for w in watki:
    w.join()
wiersze.sort()
with open(sys.argv[1], "w", newline="") as f:
    csv.writer(f, lineterminator="\n").writerows([("t_od_awarii_s", "kod", "czas_odpowiedzi_s"), *wiersze])
po = [w for w in wiersze if w[0] >= 0]
print(f"{sys.argv[1]}: żądań po awarii {len(po)}, najdłuższe {max(w[2] for w in po):.2f} s, "
      f"dłużej niż 5 s: {sum(w[2] > 5 for w in po)}, kody: {sorted({str(w[1]) for w in po})}")
