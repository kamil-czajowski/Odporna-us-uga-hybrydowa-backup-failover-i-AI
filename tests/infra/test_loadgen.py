"""Generator ruchu (scripts/loadgen.py): powtarzalny plan żądań, podsumowanie, limit zgodny z bramą."""
from __future__ import annotations

import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import loadgen as lg  # noqa: E402

SKUS = ["A-1", "B-2", "C-3"]


def test_plan_is_deterministic_with_four_reads_per_write():
    a, b = (([lg.zadanie(rng, i, SKUS) for i in range(500)]) for rng in (random.Random(1), random.Random(1)))
    assert a == b
    zapisy = [t for m, _, t in a if m == "POST"]
    assert len(zapisy) == 100
    for t in zapisy:
        kody = [p["sku"] for p in t["items"]]
        assert 1 <= t["customer_id"] <= lg.KLIENCI and len(kody) == len(set(kody)) and set(kody) <= set(SKUS)


def test_summary_reports_errors_and_longest_gap():
    w = [(1.0, 200, 10.0), (2.0, 201, 20.0), (3.0, 503, 5.0), (4.0, 0, 10000.0), (9.5, 200, 30.0)]
    s = lg.podsumowanie(w)
    assert s["kody"] == {"0": 1, "200": 2, "201": 1, "503": 1} and s["dostepnosc"] == 0.6
    assert s["p50_ms"] == 20.0 and s["max_ms"] == 30.0       # czasy tylko z udanych odpowiedzi
    assert s["najdluzsza_przerwa_s"] == 7.5
    assert "brak odpowiedzi: 1" in lg.linia(s)


def test_outage_lasting_until_the_end_is_the_longest_gap():
    do_konca = [(1.0, 200, 10.0), (2.0, 200, 10.0), (12.0, 0, 9000.0), (62.0, 503, 5.0)]
    assert lg.podsumowanie(do_konca)["najdluzsza_przerwa_s"] == 60.0
    assert lg.podsumowanie([(5.0, 0, 5000.0), (30.0, 503, 5.0)])["najdluzsza_przerwa_s"] == 30.0


def test_rate_stays_below_gateway_limit():
    cfg = (ROOT / "gateway" / "haproxy.cfg").read_text()
    limit = int(re.search(r"sc_http_req_rate\(0\) gt (\d+)", cfg)[1])
    okno = int(re.search(r"store http_req_rate\((\d+)s\)", cfg)[1])
    assert lg.MAX_RPS * okno < limit
