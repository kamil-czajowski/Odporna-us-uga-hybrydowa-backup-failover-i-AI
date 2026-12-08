"""Plany scenariuszy losowane z zakresów — deterministyczne dla danego ziarna (dok. 08, §3.3).

Plan to wszystko, co scenariusz zrobi i kiedy: czasy względem startu przebiegu, rodzaje zdarzeń
i ich parametry. Zależy wyłącznie od ziarna i opcji — nigdy od stanu środowiska — więc ten sam
plan można odtworzyć (`chaos.py S7 --seed 7 --tylko-plan`), a log wstrzyknięć zapisuje go w
zdarzeniu `start`. To, co środowisko faktycznie zrobiło (np. rzeczywisty czas do awarii), trafia
do kolejnych zdarzeń logu i do obserwacji.

Losowanie korzysta wyłącznie z `random.Random.random()` — jedynej metody, której sekwencję dla
danego ziarna Python gwarantuje między wersjami; rozkłady (jednostajny, wybór ważony, Poisson)
są zbudowane na niej jawnie. Każdy scenariusz ma własny strumień (SHA-256 z ziarna i etykiety),
więc dodanie losowania w jednym scenariuszu nie zmienia planów pozostałych.
"""
from __future__ import annotations

import bisect
import hashlib
import math
import random
from collections.abc import Sequence

MIB = 1024 * 1024


def r3(x: float) -> float:
    return round(float(x), 3)


class Rng:
    """Deterministyczny strumień liczb losowych dla pary (ziarno, etykieta)."""

    def __init__(self, seed: int, label: str) -> None:
        digest = hashlib.sha256(f"feniks-chaos/{label}/{int(seed)}".encode()).digest()
        self._r = random.Random(int.from_bytes(digest[:8], "big"))

    def random(self) -> float:
        return self._r.random()

    def uniform(self, lo: float, hi: float) -> float:
        return lo + (hi - lo) * self._r.random()

    def integer(self, lo: int, hi: int) -> int:
        """Liczba całkowita z przedziału domkniętego [lo, hi]."""
        return lo + min(int(self._r.random() * (hi - lo + 1)), hi - lo)

    def choice(self, items: Sequence):
        return items[self.integer(0, len(items) - 1)]

    def weighted(self, items: Sequence[tuple[str, float]]) -> str:
        total = sum(w for _, w in items)
        x = self._r.random() * total
        for key, w in items:
            x -= w
            if x < 0:
                return key
        return items[-1][0]

    def poisson(self, lam: float) -> int:
        """Rozkład Poissona (metoda Knutha — wystarcza dla λ ≤ 50, tu: kilka zdarzeń)."""
        if lam <= 0:
            return 0
        limit, k, p = math.exp(-min(lam, 50.0)), 0, 1.0
        while True:
            p *= self._r.random()
            if p <= limit:
                return k
            k += 1


def check_range(name: str, rng: Sequence[float], *, minimum: float = 0.0, maximum: float | None = None) -> None:
    lo, hi = rng
    if not (minimum <= lo <= hi) or (maximum is not None and hi > maximum):
        top = f", ≤ {maximum}" if maximum is not None else ""
        raise ValueError(f"{name}: niepoprawny zakres {lo}…{hi} (wymagane {minimum} ≤ min ≤ maks{top})")


# ------------------------------------------------------------------------------------------ S1

S1_DEGRADATION_S = (300.0, 1200.0)   # dok. 08, §3.3: degradacja 5–20 min aż do awarii
S1_SEGMENT_S = (30.0, 90.0)          # odcinki ruchu o stałym natężeniu
S1_MULTIPLIER = (0.6, 1.4)           # wahania natężenia ruchu (średnio 1)
S1_POST_FAILURE_S = 180.0            # dok. 08, §3.3: 3 min po awarii


def plan_s1(seed: int, *, degradacja_s: Sequence[float] = S1_DEGRADATION_S, przed_s: float = 60.0,
            po_awarii_s: float = S1_POST_FAILURE_S, segment_s: Sequence[float] = S1_SEGMENT_S,
            mnoznik: Sequence[float] = S1_MULTIPLIER, przerwa_s: float | None = None) -> dict:
    """S1: odcięcie łącza WAN → narastanie WAL → zapełnienie wolumenu WAL → awaria bazy.

    Losowane: docelowy czas degradacji (od odcięcia łącza do awarii) i harmonogram natężenia
    ruchu zapisu (odcinki o losowej długości z mnożnikiem tempa). Tempo bazowe wynika z wolnego
    miejsca na wolumenie WAL w chwili odcięcia (wolne / czas degradacji) — patrz `s1_base_rate`.
    `przerwa_s` — wariant DR-04: łącze wraca po tym czasie, bez doprowadzania do awarii.
    """
    check_range("degradacja_s", degradacja_s, minimum=60.0)
    check_range("segment_s", segment_s, minimum=5.0)
    check_range("mnoznik", mnoznik, minimum=0.0, maximum=5.0)
    if przed_s < 0 or po_awarii_s < 0 or (przerwa_s is not None and przerwa_s <= 0):
        raise ValueError("czasy przed_s, po_awarii_s i przerwa_s muszą być nieujemne (przerwa_s > 0)")
    r = Rng(seed, "S1")
    degradation = r.uniform(*degradacja_s)
    active = przerwa_s if przerwa_s is not None else 2.0 * degradation + 300.0
    horizon = przed_s + active + po_awarii_s + 120.0
    segments, t = [], 0.0
    while t < horizon:
        segments.append({"od_s": r3(t), "mnoznik": r3(r.uniform(*mnoznik))})
        t += r.uniform(*segment_s)
    return {
        "wariant": "dr04_przerwa" if przerwa_s is not None else "do_awarii",
        "degradacja_s": r3(degradation),
        "przed_s": r3(przed_s),
        "przerwa_s": r3(przerwa_s) if przerwa_s is not None else None,
        "limit_s": r3(przed_s + active),
        "po_awarii_s": r3(po_awarii_s),
        "ruch": segments,
    }


def multiplier_at(segments: Sequence[dict], t: float) -> float:
    """Mnożnik natężenia ruchu w chwili t [s od startu przebiegu]."""
    starts = [s["od_s"] for s in segments]
    i = max(bisect.bisect_right(starts, t) - 1, 0)
    return float(segments[i]["mnoznik"])


def s1_base_rate(free_bytes: float, remaining_s: float, *, min_remaining_s: float = 60.0) -> float:
    """Tempo bazowe zapisu WAL [B/s], przy którym wolne miejsce skończy się po `remaining_s`.

    Przeliczane na początku każdego odcinka ruchu (łagodna pętla sprzężenia zwrotnego): WAL
    z innych źródeł (punkty kontrolne, autovacuum) i segmenty z odzysku nie przesuwają awarii
    daleko od zaplanowanego czasu degradacji. Dolna granica pozostałego czasu chroni przed
    gwałtownym wzrostem tempa pod koniec.
    """
    return max(float(free_bytes), 0.0) / max(float(remaining_s), min_remaining_s)


# ------------------------------------------------------------------------------------------ S6

S6_OVERWRITE = (0.05, 0.20)   # odsetek zamówień nadpisanych (status anulowany, kwota 0)
S6_DELETE = (0.02, 0.10)      # odsetek zamówień usuniętych razem z pozycjami
S6_BUCKETS = 1_000_000        # rozdzielczość wyboru ofiar (hash identyfikatora mod 10^6)


def plan_s6(seed: int, *, nadpisanie: Sequence[float] = S6_OVERWRITE, usuniecie: Sequence[float] = S6_DELETE) -> dict:
    """S6: uszkodzenie logiczne — nadpisanie i usunięcie części zamówień kontem administracyjnym.

    Ofiary wybiera warunek na skrócie identyfikatora z solą (= ziarno), więc dla tych samych
    danych i ziarna zawsze są to te same zamówienia, a zbiory nadpisanych i usuniętych są rozłączne.
    """
    check_range("nadpisanie", nadpisanie, minimum=0.0, maximum=0.9)
    check_range("usuniecie", usuniecie, minimum=0.0, maximum=0.9)
    r = Rng(seed, "S6")
    overwrite = round(r.uniform(*nadpisanie), 4)
    delete = round(r.uniform(*usuniecie), 4)
    if overwrite + delete > 0.9:
        raise ValueError("nadpisanie + usunięcie > 90% zamówień — to już nie jest „część” danych")
    return {
        "odsetek_nadpisanych": overwrite,
        "odsetek_usunietych": delete,
        "sol": int(seed),
        "prog_nadpisania": round(overwrite * S6_BUCKETS),
        "prog_usuniecia": round((overwrite + delete) * S6_BUCKETS),
        "kubelki": S6_BUCKETS,
    }


# ------------------------------------------------------------------------------------------ S7

S7_KINDS = ("pik_zapisu", "drgania_lacza", "kopia_pelna")
S7_WEIGHTS = {"pik_zapisu": 0.4, "drgania_lacza": 0.4, "kopia_pelna": 0.2}
S7_PROXIES = ("edge-pg", "dr-s3", "oba")
S7_BURST_S = (30.0, 120.0)           # krótki pik zapisu
S7_BURST_KBS = (100.0, 600.0)        # tempo WAL w piku [KiB/s] — nie zapełni wolumenu S1
S7_LINK_S = (10.0, 60.0)             # chwilowe drgania łącza (dok. 08, §3.2)
S7_LATENCY_MS = (20.0, 300.0)        # opóźnienie w każdym kierunku
S7_BACKUP_BUDGET_S = 240.0           # miejsce w planie na kopię pełną
S7_GAP_S = 5.0                       # minimalna przerwa między zdarzeniami


def plan_s7(seed: int, *, czas_s: float = 600.0, liczba: int | None = None, na_godzine: float = 6.0,
            rodzaje: Sequence[str] = S7_KINDS) -> dict:
    """S7: zdarzenia niegroźne — krótkie piki zapisu, kopia pełna (I/O), chwilowe drgania łącza.

    Liczba zdarzeń: `liczba` albo z rozkładu Poissona (`na_godzine` × czas). Przebieg dzielimy
    na równe sloty, po jednym zdarzeniu w slocie, więc zdarzenia nigdy na siebie nie nachodzą.
    Losowania zależą tylko od rodzaju zdarzenia — nie od tego, czy komponent istnieje (kopia
    pełna bez pgBackRest jest w planie i w logu jako `pominiete`).
    """
    if czas_s <= 0:
        raise ValueError("czas_s musi być dodatni")
    unknown = [k for k in rodzaje if k not in S7_KINDS]
    if unknown or not rodzaje:
        raise ValueError(f"rodzaje zdarzeń: wybierz z {', '.join(S7_KINDS)} (podano: {', '.join(rodzaje) or '—'})")
    if liczba is not None and liczba < 0:
        raise ValueError("liczba zdarzeń nie może być ujemna")
    r = Rng(seed, "S7")
    n = liczba if liczba is not None else r.poisson(na_godzine * czas_s / 3600.0)
    events = []
    if n:
        slot = czas_s / n
        if slot < S7_GAP_S + 10.0:
            raise ValueError(f"za dużo zdarzeń ({n}) na {czas_s} s — slot krótszy niż {S7_GAP_S + 10:.0f} s")
        weights = [(k, S7_WEIGHTS[k]) for k in S7_KINDS if k in rodzaje]
        for i in range(n):
            kind = r.weighted(weights)
            if kind == "pik_zapisu":
                duration = r.uniform(*S7_BURST_S)
                params = {"tempo_kibs": r3(r.uniform(*S7_BURST_KBS))}
            elif kind == "drgania_lacza":
                duration = r.uniform(*S7_LINK_S)
                latency = r.uniform(*S7_LATENCY_MS)
                params = {"proxy": r.choice(S7_PROXIES), "opoznienie_ms": round(latency),
                          "rozrzut_ms": round(r.uniform(0.0, latency / 2.0))}
            else:
                duration = S7_BACKUP_BUDGET_S
                params = {"typ": "full"}
            duration = min(duration, slot - S7_GAP_S)
            start = i * slot + r.uniform(0.0, slot - S7_GAP_S - duration)
            events.append({"nr": i + 1, "rodzaj": kind, "start_s": r3(start), "czas_s": r3(duration),
                           "parametry": params})
    return {"czas_s": r3(czas_s), "liczba": n, "zdarzenia": events}
