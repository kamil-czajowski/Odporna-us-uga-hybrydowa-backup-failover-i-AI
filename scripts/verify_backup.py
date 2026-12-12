#!/usr/bin/env python3
"""RB-05 — weryfikacja kopii na żądanie (US-24; dokument 06, §6; SR-07). `make verify`.

1. `pgbackrest verify` w backup-verifier — sumy kontrolne plików kopii i segmentów WAL w repozytorium;
2. pełny test odtworzenia: najnowsza kopia + archiwum WAL do końca, do pustego wolumenu verifier-pgdata
   (klucz pgbr-reader — weryfikator niczego nie zapisze ani nie usunie w magazynie);
3. walidacja danych: złota suma kontrolna (scripts/seed.py --verify), liczności, pg_amcheck;
4. raport w evidence/RB-05/<czas>/ (report.json, timeline.jsonl, verify.txt, restore.log, SHA256SUMS).

Kod wyjścia 0 — kopia odtwarzalna i dane zgodne; 1 — błąd lub niezgodność.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from opslib import (  # noqa: E402
    OpsError,
    Timeline,
    Verifier,
    archive_current_segment,
    compose,
    evidence_dir,
    iso,
    write_sha256sums,
)


def main() -> int:
    p = argparse.ArgumentParser(description="RB-05: pgbackrest verify i test odtworzenia z walidacją danych")
    p.add_argument("--out", type=Path, help="katalog dowodów (domyślnie evidence/RB-05/<czas>)")
    args = p.parse_args()
    out = args.out or evidence_dir("RB-05")
    tl = Timeline(out / "timeline.jsonl", "RB-05")
    report: dict = {"procedura": "RB-05", "start": iso()}
    code = 0
    v = Verifier("feniks-backup-verifier-rb05")
    try:
        # bieżący WAL do archiwum — odtworzenie ma objąć dane aż do chwili testu
        archive_current_segment(tl)
        t0 = time.monotonic()
        r = compose("--profile", "backup-ops", "run", "--rm", "--no-deps", "backup-verifier", "verifier.sh", "verify",
                    check=False, timeout=900)
        (out / "verify.txt").write_text(r.stdout + r.stderr)
        report["pgbackrest_verify"] = {"kod": r.returncode, "czas_s": round(time.monotonic() - t0, 2)}
        tl.event("pgbackrest_verify", "ok" if r.returncode == 0 else "blad", kod=r.returncode)
        info = compose("--profile", "backup-ops", "run", "--rm", "--no-deps", "backup-verifier", "verifier.sh", "info",
                       "--output=json", check=False, timeout=300)
        try:
            backups = json.loads(info.stdout)[0]["backup"]
            report["kopia"] = {"etykieta": backups[-1]["label"], "typ": backups[-1]["type"], "kopii": len(backups)}
        except Exception:  # noqa: BLE001
            report["kopia"] = None
        t0 = time.monotonic()
        v.start([])
        report["odtworzenie_s"] = round(time.monotonic() - t0, 2)
        tl.event("odtworzenie", opis=f"najnowsza kopia + WAL do końca archiwum w {report['odtworzenie_s']} s")
        report["walidacja"] = v.checks()
        tl.event("walidacja", report["walidacja"]["wynik"], **report["walidacja"])
        ok = r.returncode == 0 and report["walidacja"]["wynik"] == "ok"
        report["wynik"] = "zaliczony" if ok else "niezaliczony"
        code = 0 if ok else 1
    except OpsError as e:
        report["wynik"], report["przyczyna"] = "blad", str(e)
        tl.event("blad", "blad", opis=str(e))
        code = 1
    finally:
        (out / "restore.log").write_text(v.logs())
        v.stop()
    report["koniec"] = iso()
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    write_sha256sums(out)
    print(f"RB-05: {report['wynik']} — {out}/report.json")
    return code


if __name__ == "__main__":
    sys.exit(main())
