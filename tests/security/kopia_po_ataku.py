#!/usr/bin/env python3
"""SEC-02 z atakiem na prawdziwą kopię (T-03, SR-05): czy po przejęciu klucza zapisu da się odtworzyć bazę.

Object Lock nie pozwala usunąć starych wersji plików, ale klucz `pgbr-writer-edge` może je przesłonić: nadpisać
albo oznaczyć jako usunięte. Test robi to ze wszystkimi plikami repozytorium pgBackRest i odtwarza bazę:

1. kontrola: pgBackRest widzi kopię;
2. atak kluczem zapisu: nadpisanie `backup.info` i `backup.info.copy`, potem usunięcie całego katalogu kopii;
3. zwykłe odtworzenie ma się nie udać, bo repozytorium wygląda na puste;
4. odtworzenie z opcją pgBackRest `--repo-target-time` (magazyn w stanie sprzed ataku) kluczem odczytu
   `pgbr-reader`: te same kopie co przed atakiem, zgodna złota suma i pg_amcheck, żadne zamówienie nie zginęło;
5. z opcją --alert: atak zgłasza alert AL-07, bo baza nie może już odkładać dziennika WAL (kilka minut czekania).

UWAGA: po teście środowisko nie ma widocznych kopii, a archiwizacja WAL nie działa. Uruchamiamy go tylko na
środowisku do wyrzucenia; następne stawiamy od zera (`make demo` albo `docker compose --profile '*' down -v`).

    python3 tests/security/kopia_po_ataku.py --srodowisko-do-wyrzucenia [--alert] [--out KATALOG]

Kod wyjścia: 0 — baza odtworzona i zgodna; 1 — nie; 2 — nie uruchomiono (nic nie zmieniono).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

from opslib import (  # noqa: E402
    PGDATA,
    SECRETS,
    OpsError,
    Timeline,
    Verifier,
    archive_current_segment,
    compose,
    evidence_dir,
    iso,
    prom_alerts,
    psql,
    run,
    running,
    secret,
    utc_now,
    wait_for,
    write_sha256sums,
)

BUCKET = "feniks-pgbackrest"
KOPIE = "feniks/"  # cały katalog pgBackRest: kopie (backup/) i archiwum WAL (archive/)
# ten sam przypięty obraz co w pozostałych testach SEC
AWS_IMAGE = re.search(r"^AWS_IMAGE=(\S+)", (ROOT / "tests/security/check-sec.sh").read_text(), re.M)[1]


def aws(tmp: Path, profil: str, *args: str) -> str:
    siec = f"{os.environ.get('COMPOSE_PROJECT_NAME', 'feniks')}_net-dr-vault"
    return run(["docker", "run", "--rm", "--network", siec, "-v", f"{tmp}:/we:ro",
                "-v", f"{SECRETS / 'pki' / 'ca.crt'}:/ca.crt:ro", "-e", "AWS_SHARED_CREDENTIALS_FILE=/we/credentials",
                "-e", "AWS_CA_BUNDLE=/ca.crt", "-e", "AWS_DEFAULT_REGION=us-east-1", "-e", "AWS_PAGER=",
                "-e", "AWS_ENDPOINT_URL=https://object-storage:8333", AWS_IMAGE,
                "--profile", profil, "--output", "json", *args], timeout=300).stdout


def stan(tmp: Path) -> dict:
    """Ile plików kopii widać zwykłym odczytem, a ile wersji i znaczników usunięcia trzyma magazyn."""
    gdzie = ("--bucket", BUCKET, "--prefix", KOPIE)
    pliki = json.loads(aws(tmp, "reader", "s3api", "list-objects-v2", *gdzie) or "{}").get("Contents") or []
    w = json.loads(aws(tmp, "reader", "s3api", "list-object-versions", *gdzie) or "{}")
    return {"widoczne_pliki": len(pliki), "wersje": len(w.get("Versions") or []),
            "znaczniki_usuniecia": len(w.get("DeleteMarkers") or [])}


def info(*opcje: str):
    return compose("--profile", "backup-ops", "run", "--rm", "--no-deps", "backup-verifier", "verifier.sh", "info",
                   *opcje, check=False, timeout=300)


def kopie(plik: Path, *opcje: str) -> list[str]:
    """Etykiety kopii widocznych dla pgBackRest z kluczem odczytu; opis tekstowy trafia do pliku dowodu."""
    r = info(*opcje)
    plik.write_text(r.stdout + r.stderr)
    r = info("--output=json", *opcje)
    try:
        return [b["label"] for stanza in json.loads(r.stdout) for b in stanza.get("backup", [])]
    except ValueError as e:   # błąd odczytu to nie to samo co brak kopii
        raise OpsError(f"pgbackrest info nie zwrócił listy kopii: {(r.stderr or r.stdout).strip()[-300:]}") from e


def czekaj_na_alert(tl: Timeline, rap: dict, od: float) -> bool:
    def pali_sie() -> bool:
        # zwykły ruch: bez zapisów baza nie zamyka segmentów WAL, więc nie próbuje ich archiwizować
        psql("db-primary", "select pg_logical_emit_message(true, 'sec-02', 'ruch')", "orders")
        return any(a["labels"].get("alert_id") == "AL-07" and a["state"] == "firing" for a in prom_alerts())

    try:
        wait_for(pali_sie, timeout=900, interval=5, what="AL-07")
    except OpsError as e:
        rap["alert"] = {"AL-07": False, "komunikat": str(e)}
        tl.event("alert", "brak", opis="AL-07 nie zapalił się w 15 min")
        return False
    rap["alert"] = {"AL-07": True, "po_ataku_s": round(time.monotonic() - od)}
    tl.event("alert", opis=f"AL-07 zapalił się {rap['alert']['po_ataku_s']} s po ataku")
    return True


def test(out: Path, tmp: Path, rap: dict, alert: bool) -> bool:
    tl = Timeline(out / "timeline.jsonl", "SEC-02-atak")
    with os.fdopen(os.open(tmp / "credentials", os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
        for profil, klucz in (("reader", "pgbr_reader"), ("writer", "pgbr_writer_edge")):
            f.write(f"[{profil}]\naws_access_key_id = {secret(klucz + '_key')}\n"
                    f"aws_secret_access_key = {secret(klucz + '_secret')}\n")
    (tmp / "smiec").write_text("plik nadpisany przez atakującego\n")

    zamowienia = int(psql("db-primary", "select count(*) from orders", "orders"))
    archive_current_segment(tl)   # te zamówienia są już w archiwum WAL
    rap["przed"] = {"kopie": kopie(out / "info-przed.txt"), **stan(tmp)}
    if not rap["przed"]["kopie"]:
        raise OpsError("w magazynie nie ma kopii — poczekaj na pierwszą kopię pełną (make status)")
    time.sleep(2)   # pgBackRest porównuje czasy wersji z dokładnością do sekundy
    chwila = utc_now().strftime("%Y-%m-%d %H:%M:%S+00")
    time.sleep(2)
    rap["chwila_przed_atakiem"] = chwila
    tl.event("stan_przed", opis=f"kopie: {', '.join(rap['przed']['kopie'])}; {zamowienia} zamówień w bazie")

    for plik in ("backup.info", "backup.info.copy"):
        aws(tmp, "writer", "s3api", "put-object", "--bucket", BUCKET, "--key", f"{KOPIE}backup/feniks/{plik}",
            "--body", "/we/smiec")
    aws(tmp, "writer", "s3", "rm", f"s3://{BUCKET}/{KOPIE}", "--recursive", "--only-show-errors")
    koniec_ataku = time.monotonic()
    rap["po_ataku"] = {"kopie": kopie(out / "info-po-ataku.txt"), **stan(tmp)}
    tl.event("atak", opis=f"klucz pgbr-writer-edge: widocznych kopii {len(rap['po_ataku']['kopie'])}, "
                          f"w magazynie zostało {rap['po_ataku']['wersje']} wersji plików")

    v = Verifier("feniks-backup-verifier-atak")
    try:
        try:
            v.start([], timeout=120)
            rap["zwykle_odtworzenie"] = {"udane": True}
        except OpsError as e:
            rap["zwykle_odtworzenie"] = {"udane": False, "komunikat": str(e)[-300:]}
        (out / "restore-zwykly.log").write_text(v.logs())
        tl.event("zwykle_odtworzenie", "nieudane" if not rap["zwykle_odtworzenie"]["udane"] else "udane",
                 opis="bez opcji --repo-target-time")

        opcje = ["--repo=1", f"--repo-target-time={chwila}"]
        widoczne = kopie(out / "info-stan-sprzed-ataku.txt", *opcje)
        t0 = time.monotonic()
        v.start(opcje)
        rap["odtworzenie_sprzed_ataku"] = {
            "kopie": widoczne, "czas_s": round(time.monotonic() - t0, 1), "walidacja": v.checks(),
            "restore_command": [ln for ln in run(["docker", "exec", v.name, "cat", f"{PGDATA}/postgresql.auto.conf"])
                                .stdout.splitlines() if ln.startswith("restore_command")][-1:]}
        (out / "restore-sprzed-ataku.log").write_text(v.logs())
    finally:
        v.stop()
    odt = rap["odtworzenie_sprzed_ataku"]
    wal = odt["walidacja"]
    rap["zamowienia"] = {"przed_atakiem": zamowienia, "odtworzone": wal["licznosci"]["orders"]}
    tl.event("odtworzenie_sprzed_ataku", wal["wynik"], opis=f"{odt['czas_s']} s, "
             f"{wal['licznosci']['orders']} zamówień, magazyn w stanie z {chwila}")
    wykryty = czekaj_na_alert(tl, rap, koniec_ataku) if alert else True
    return (wykryty and not rap["po_ataku"]["kopie"] and rap["po_ataku"]["wersje"] >= rap["przed"]["wersje"]
            and not rap["zwykle_odtworzenie"]["udane"] and odt["kopie"] == rap["przed"]["kopie"]
            and wal["wynik"] == "ok" and wal["licznosci"]["orders"] >= zamowienia)


def main() -> int:
    p = argparse.ArgumentParser(description="SEC-02 z atakiem na prawdziwą kopię — psuje repozytorium kopii")
    p.add_argument("--srodowisko-do-wyrzucenia", action="store_true",
                   help="potwierdzenie, że środowisko po teście zostanie usunięte")
    p.add_argument("--alert", action="store_true", help="sprawdź też, czy atak zgłosi AL-07 (do 15 min czekania)")
    p.add_argument("--out", type=Path, help="katalog dowodów (domyślnie evidence/SEC/<czas>-kopia-po-ataku)")
    args = p.parse_args()
    if not args.srodowisko_do_wyrzucenia:
        print("Test ukrywa wszystkie kopie w tym środowisku. Jeśli można je potem usunąć, dodaj opcję "
              "--srodowisko-do-wyrzucenia.", file=sys.stderr)
        return 2
    if args.alert and not running("prometheus"):
        print("Opcja --alert wymaga monitoringu: make up albo make demo.", file=sys.stderr)
        return 2
    out = args.out or evidence_dir("SEC", utc_now().strftime("%Y-%m-%dT%H-%M-%SZ") + "-kopia-po-ataku")
    out.mkdir(parents=True, exist_ok=True)
    rap: dict = {"test": "SEC-02 z atakiem na kopię", "start": iso(),
                 "commit": run(["git", "rev-parse", "HEAD"], check=False).stdout.strip()}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            ok = test(out, Path(tmp), rap, args.alert)
        rap["wynik"] = "zaliczony" if ok else "niezaliczony"
    except OpsError as e:
        ok, rap["wynik"], rap["przyczyna"] = False, "błąd", str(e)
    rap["koniec"] = iso()
    (out / "report.json").write_text(json.dumps(rap, ensure_ascii=False, indent=2) + "\n")
    write_sha256sums(out)
    print(f"SEC-02 z atakiem na kopię: {rap['wynik']} — {out}/report.json")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
