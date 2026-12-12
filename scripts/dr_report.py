#!/usr/bin/env python3
"""Analiza pomiarów RTO/RPO z przebiegów DR-01 i DR-02 (US-51; dokument 06, §8 i §10).

    python3 scripts/dr_report.py            # make dr-report

Czyta evidence/DR-01/*/report.json i evidence/DR-02/*/report.json, liczy minimum, medianę, 90. percentyl
i maksimum, porównuje z celami NFR-01…NFR-04 i zapisuje evidence/DR-analiza/<czas>/:
podsumowanie.md (tabela do dokumentu 06, §10), wyniki.json, rto.svg (wykres bez zewnętrznych bibliotek).
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from opslib import ROOT, evidence_dir, iso, write_sha256sums  # noqa: E402

TESTS = {
    "DR-01": {"cele": {"rto_calkowite_s": 300, "rto_techniczne_s": 60, "rpo_s": 30}},
    "DR-02": {"cele": {"rto_calkowite_s": 1800, "rpo_s": 300}},
}
METRICS = [("rto_calkowite_s", "RTO całkowite"), ("rto_techniczne_s", "RTO techniczne"),
           ("TTD_s", "TTD (wykrycie)"), ("rpo_s", "RPO"), ("utracone", "utracone zapisy"),
           ("odrzucone_po_incydencie", "odrzucone po incydencie (PITR)")]


def p90(xs: list[float]) -> float:
    s = sorted(xs)
    k = max(0, math.ceil(0.9 * len(s)) - 1)  # metoda najbliższej rangi
    return s[k]


def stats(xs: list[float]) -> dict:
    return {"n": len(xs), "min": min(xs), "mediana": statistics.median(xs), "p90": p90(xs), "max": max(xs)}


def fmt(v: float | None, unit: str = "s") -> str:
    if v is None:
        return "—"
    return f"{v:.1f} {unit}".replace(".", ",") if unit else f"{v:g}"


def load(test: str) -> list[dict]:
    out = []
    for i, p in enumerate(sorted((ROOT / "evidence" / test).glob("*/report.json")), 1):
        rep = json.loads(p.read_text())
        rep["_dir"] = str(p.parent.relative_to(ROOT))
        rep["przebieg_w_serii"], rep["przebieg"] = rep.get("przebieg"), i  # numeracja kolejna po dacie
        out.append(rep)
    return out


def svg(series: dict[str, list[dict]]) -> str:
    """Wykres punktowy RTO całkowitego i technicznego na przebieg, z liniami celów — czysty SVG."""
    w, h, pad = 760, 300, 50
    rows = [(t, r) for t, rs in series.items() for r in rs if r.get("rto_calkowite_s") is not None]
    if not rows:
        return ""
    vmax = max(max(r["rto_calkowite_s"] for _, r in rows), 60) * 1.15
    xstep = (w - 2 * pad) / max(len(rows), 1)
    y = lambda v: h - pad - (v / vmax) * (h - 2 * pad)  # noqa: E731
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
             'font-family="sans-serif" font-size="11">',
             f'<rect width="{w}" height="{h}" fill="white"/>',
             f'<text x="{pad}" y="20" font-size="13">RTO na przebieg [s] — ● całkowite, ○ techniczne</text>',
             f'<line x1="{pad}" y1="{h - pad}" x2="{w - pad}" y2="{h - pad}" stroke="#444"/>',
             f'<line x1="{pad}" y1="{pad}" x2="{pad}" y2="{h - pad}" stroke="#444"/>']
    for v in (60, 300):
        if v < vmax:
            parts.append(f'<line x1="{pad}" y1="{y(v):.1f}" x2="{w - pad}" y2="{y(v):.1f}" stroke="#c33" '
                         f'stroke-dasharray="4 3"/><text x="{w - pad + 3}" y="{y(v) + 4:.1f}" fill="#c33">{v} s</text>')
    for tick in range(0, int(vmax) + 1, max(10, int(vmax / 5) // 10 * 10 or 10)):
        parts.append(f'<text x="{pad - 6}" y="{y(tick) + 4:.1f}" text-anchor="end" fill="#666">{tick}</text>')
    colors = {"DR-01": "#1f6fb4", "DR-02": "#d97706"}
    for i, (t, r) in enumerate(rows):
        x = pad + xstep * (i + 0.5)
        c = colors.get(t, "#333")
        parts.append(f'<circle cx="{x:.1f}" cy="{y(r["rto_calkowite_s"]):.1f}" r="5" fill="{c}"/>')
        if r.get("rto_techniczne_s") is not None:
            ty = y(r["rto_techniczne_s"])
            parts.append(f'<circle cx="{x:.1f}" cy="{ty:.1f}" r="5" fill="white" stroke="{c}" stroke-width="2"/>')
        parts.append(f'<text x="{x:.1f}" y="{h - pad + 16}" text-anchor="middle">{t} #{r.get("przebieg")}</text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def main() -> int:
    data = {t: load(t) for t in TESTS}
    out = evidence_dir("DR-analiza")
    res: dict = {"wygenerowano": iso(), "testy": {}}
    md = ["# Analiza pomiarów RTO/RPO (US-51)", "",
          f"Wygenerowano {res['wygenerowano']} z `evidence/DR-01/*/report.json` i `evidence/DR-02/*/report.json` "
          "(`scripts/dr_report.py`). Statystyki: minimum, mediana, 90. percentyl (najbliższa ranga), maksimum.", ""]
    for test, reps in data.items():
        ok_runs = [r for r in reps if r.get("rto_calkowite_s") is not None]
        res["testy"][test] = {"przebiegi": len(reps), "zaliczone": sum(r.get("wynik") == "zaliczony" for r in reps),
                              "statystyki": {}, "katalogi": [r["_dir"] for r in reps]}
        md += [f"## {test}", "", f"Przebiegi: {len(reps)}, zaliczone: {res['testy'][test]['zaliczone']}. "
               f"Cele: {', '.join(f'{k} ≤ {v} s' for k, v in TESTS[test]['cele'].items())}.", "",
               "| Miara | n | min | mediana | p90 | maks. | cel | spełniony (maks.) |",
               "|---|---|---|---|---|---|---|---|"]
        for key, label in METRICS:
            xs = [r[key] for r in ok_runs if isinstance(r.get(key), (int, float))]
            if not xs:
                continue
            st = stats(xs)
            res["testy"][test]["statystyki"][key] = st
            unit = "" if key in ("utracone", "odrzucone_po_incydencie") else "s"
            goal = TESTS[test]["cele"].get(key)
            md.append(f"| {label} | {st['n']} | {fmt(st['min'], unit)} | {fmt(st['mediana'], unit)} "
                      f"| {fmt(st['p90'], unit)} "
                      f"| {fmt(st['max'], unit)} | {f'≤ {goal} s' if goal else '—'} | "
                      f"{('tak' if st['max'] <= goal else 'NIE') if goal else '—'} |")
        md += ["", "| Przebieg | Wynik | RTO całk. | RTO techn. | RPO | utracone | katalog |",
               "|---|---|---|---|---|---|---|"]
        for r in reps:
            md.append(f"| {r.get('przebieg')} | {r.get('wynik')} | {fmt(r.get('rto_calkowite_s'))} | "
                      f"{fmt(r.get('rto_techniczne_s'))} | {fmt(r.get('rpo_s'))} | {r.get('utracone', '—')} | "
                      f"`{r['_dir']}` |")
        md.append("")
    chart = svg(data)
    if chart:
        (out / "rto.svg").write_text(chart)
        md += ["![RTO na przebieg](rto.svg)", ""]
    (out / "podsumowanie.md").write_text("\n".join(md))
    (out / "wyniki.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
    write_sha256sums(out)
    print("\n".join(md))
    print(f"\nZapisano: {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
