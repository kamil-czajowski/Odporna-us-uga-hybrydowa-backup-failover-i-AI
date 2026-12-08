"""Plany scenariuszy: determinizm względem ziarna, zakresy losowania, brak nakładania zdarzeń S7."""
from __future__ import annotations

import json

import pytest
from feniks_chaos.plan import (
    S7_GAP_S,
    S7_KINDS,
    Rng,
    multiplier_at,
    plan_s1,
    plan_s6,
    plan_s7,
    s1_base_rate,
)

# ------------------------------------------------------------------ generator liczb losowych


def test_rng_is_deterministic_and_separated_by_label():
    a, b, c = Rng(42, "test"), Rng(42, "test"), Rng(42, "inny")
    seq_a = [a.random() for _ in range(5)]
    assert seq_a == [b.random() for _ in range(5)]
    assert seq_a != [c.random() for _ in range(5)]


def test_rng_regression_sequence():
    # random.Random.random() ma gwarantowaną sekwencję między wersjami Pythona — ten test pilnuje,
    # że plany z ziarnem zapisanym w logu da się odtworzyć także po aktualizacji interpretera
    r = Rng(42, "test")
    assert [round(r.random(), 12) for _ in range(3)] == [0.092339944129, 0.675462745998, 0.061565964817]


def test_rng_integer_and_choice_bounds():
    r = Rng(1, "zakres")
    values = {r.integer(3, 5) for _ in range(500)}
    assert values == {3, 4, 5}
    assert {r.choice(("a", "b")) for _ in range(100)} == {"a", "b"}


def test_rng_weighted_and_poisson():
    r = Rng(2, "rozklady")
    picks = [r.weighted([("x", 0.9), ("y", 0.1)]) for _ in range(2000)]
    assert 0.85 < picks.count("x") / len(picks) < 0.95
    assert Rng(3, "p").poisson(0) == 0
    counts = [r.poisson(4.0) for _ in range(3000)]
    assert sum(counts) / len(counts) == pytest.approx(4.0, abs=0.2)


# ------------------------------------------------------------------ S1


def test_plan_s1_deterministic_and_seed_dependent():
    assert plan_s1(7) == plan_s1(7)
    assert plan_s1(7) != plan_s1(8)


def test_plan_s1_regression_seed_7():
    p = plan_s1(7)
    assert p["wariant"] == "do_awarii"
    assert p["degradacja_s"] == 438.307
    assert p["limit_s"] == 1236.613           # przed (60) + 2 × degradacja + 300
    assert p["ruch"][:3] == [{"od_s": 0.0, "mnoznik": 1.361}, {"od_s": 46.475, "mnoznik": 0.922},
                             {"od_s": 89.944, "mnoznik": 0.99}]


@pytest.mark.parametrize("seed", range(25))
def test_plan_s1_ranges_and_traffic_schedule(seed):
    p = plan_s1(seed, degradacja_s=(300, 1200), przed_s=60, po_awarii_s=180)
    assert 300 <= p["degradacja_s"] <= 1200
    assert p["limit_s"] == pytest.approx(60 + 2 * p["degradacja_s"] + 300, abs=0.002)
    starts = [s["od_s"] for s in p["ruch"]]
    assert starts[0] == 0.0 and starts == sorted(starts)
    assert all(30 - 0.002 <= b - a <= 90 + 0.002 for a, b in zip(starts, starts[1:], strict=False))
    assert starts[-1] + 90 >= p["limit_s"] + 180          # harmonogram pokrywa cały przebieg
    assert all(0.6 <= s["mnoznik"] <= 1.4 for s in p["ruch"])


def test_plan_s1_dr04_variant():
    p = plan_s1(3, przerwa_s=90, przed_s=20)
    assert p["wariant"] == "dr04_przerwa" and p["przerwa_s"] == 90 and p["limit_s"] == 110
    assert plan_s1(3)["degradacja_s"] == p["degradacja_s"]  # ten sam strumień losowania


@pytest.mark.parametrize("kwargs", [
    {"degradacja_s": (30, 60)},           # minimum 60 s
    {"degradacja_s": (600, 300)},
    {"mnoznik": (0.5, 6.0)},
    {"przerwa_s": 0},
    {"przed_s": -1},
])
def test_plan_s1_rejects_bad_options(kwargs):
    with pytest.raises(ValueError):
        plan_s1(1, **kwargs)


def test_multiplier_at_and_base_rate():
    segments = [{"od_s": 0.0, "mnoznik": 1.2}, {"od_s": 40.0, "mnoznik": 0.7}]
    assert multiplier_at(segments, -5) == 1.2
    assert multiplier_at(segments, 39.999) == 1.2
    assert multiplier_at(segments, 40.0) == 0.7
    assert multiplier_at(segments, 1e6) == 0.7
    assert s1_base_rate(120.0, 60.0) == 2.0
    assert s1_base_rate(120.0, 10.0) == 2.0            # dolna granica pozostałego czasu: 60 s
    assert s1_base_rate(120.0, 10.0, min_remaining_s=10) == 12.0
    assert s1_base_rate(-5.0, 100.0) == 0.0


# ------------------------------------------------------------------ S6


def test_plan_s6_regression_and_thresholds():
    p = plan_s6(11)
    assert p == {"odsetek_nadpisanych": 0.1656, "odsetek_usunietych": 0.0368, "sol": 11,
                 "prog_nadpisania": 165600, "prog_usuniecia": 202400, "kubelki": 1_000_000}


@pytest.mark.parametrize("seed", range(20))
def test_plan_s6_ranges(seed):
    p = plan_s6(seed)
    assert 0.05 <= p["odsetek_nadpisanych"] <= 0.20
    assert 0.02 <= p["odsetek_usunietych"] <= 0.10
    assert 0 < p["prog_nadpisania"] < p["prog_usuniecia"] <= p["kubelki"]
    assert p["sol"] == seed


def test_plan_s6_rejects_too_much_damage():
    with pytest.raises(ValueError):
        plan_s6(1, nadpisanie=(0.6, 0.6), usuniecie=(0.4, 0.4))
    with pytest.raises(ValueError):
        plan_s6(1, nadpisanie=(0.2, 0.1))


# ------------------------------------------------------------------ S7


def test_plan_s7_regression_seed_27():
    p = plan_s7(27, czas_s=240, liczba=3)
    assert json.loads(json.dumps(p)) == {
        "czas_s": 240.0, "liczba": 3, "zdarzenia": [
            {"nr": 1, "rodzaj": "drgania_lacza", "start_s": 48.617, "czas_s": 13.884,
             "parametry": {"proxy": "oba", "opoznienie_ms": 110, "rozrzut_ms": 14}},
            {"nr": 2, "rodzaj": "pik_zapisu", "start_s": 80.0, "czas_s": 75.0, "parametry": {"tempo_kibs": 314.866}},
            {"nr": 3, "rodzaj": "kopia_pelna", "start_s": 160.0, "czas_s": 75.0, "parametry": {"typ": "full"}},
        ]}


@pytest.mark.parametrize("seed", range(40))
def test_plan_s7_events_never_overlap_and_stay_in_range(seed):
    p = plan_s7(seed, czas_s=1800, na_godzine=12)
    events = p["zdarzenia"]
    assert len(events) == p["liczba"]
    for ev in events:
        assert ev["start_s"] >= 0 and ev["start_s"] + ev["czas_s"] <= p["czas_s"] + 0.002
        params = ev["parametry"]
        if ev["rodzaj"] == "drgania_lacza":
            assert 10 - 0.002 <= ev["czas_s"] <= 60 + 0.002          # toksyny 10–60 s
            assert 20 <= params["opoznienie_ms"] <= 300
            assert 0 <= params["rozrzut_ms"] <= params["opoznienie_ms"] / 2 + 1
            assert params["proxy"] in ("edge-pg", "dr-s3", "oba")
        elif ev["rodzaj"] == "pik_zapisu":
            assert 100 <= params["tempo_kibs"] <= 600
    for a, b in zip(events, events[1:], strict=False):
        assert a["start_s"] + a["czas_s"] + S7_GAP_S <= b["start_s"] + 0.002


def test_plan_s7_count_is_poisson_from_seed_or_fixed():
    assert plan_s7(5, czas_s=3600)["liczba"] == 5
    assert plan_s7(6, czas_s=3600)["liczba"] == 6
    assert plan_s7(5, czas_s=600, liczba=0)["zdarzenia"] == []
    assert plan_s7(5, czas_s=600, liczba=2)["liczba"] == 2


def test_plan_s7_kind_filter():
    p = plan_s7(9, czas_s=900, liczba=6, rodzaje=["drgania_lacza"])
    assert {ev["rodzaj"] for ev in p["zdarzenia"]} == {"drgania_lacza"}
    assert set(S7_KINDS) == {"pik_zapisu", "drgania_lacza", "kopia_pelna"}


@pytest.mark.parametrize("kwargs", [
    {"czas_s": 0},
    {"czas_s": 60, "liczba": 10},          # slot krótszy niż 15 s
    {"rodzaje": ["burza"]},
    {"rodzaje": []},
    {"liczba": -1},
])
def test_plan_s7_rejects_bad_options(kwargs):
    with pytest.raises(ValueError):
        plan_s7(1, **kwargs)
