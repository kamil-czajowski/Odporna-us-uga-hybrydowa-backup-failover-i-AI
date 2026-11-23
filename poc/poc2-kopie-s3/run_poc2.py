#!/usr/bin/env python3
"""PoC-2: pgBackRest → SeaweedFS — kopie szyfrowane, niezmienne (Object Lock), odtworzenie PITR.

Uruchomienie z katalogu głównego repozytorium:

    python3 poc/poc2-kopie-s3/run_poc2.py           # pełny scenariusz, środowisko usuwane na końcu
    python3 poc/poc2-kopie-s3/run_poc2.py --keep    # środowisko zostaje do oględzin

Przebieg (kroki PoC-2 z dokumentu 13 + odtworzenie PITR jak w runbooku RB-02 z dokumentu 06):
  1. SeaweedFS z bramą S3 wyłącznie przez HTTPS; bucket z wersjonowaniem i Object Lock (GOVERNANCE)
     zakłada konto break-glass; tożsamości: pgbr-writer-edge (zapis), pgbr-reader (odczyt);
  2. db-primary: stanza-create i check kluczem zapisu przez tunel (vpn-link → dr-s3.vpn, verify-tls);
  3. dane syntetyczne, kopia pełna, zmiany po kopii (tylko w WAL), znacznik czasu T_target;
  4. incydent S6 (nadpisanie i usunięcie części zamówień), archiwizacja WAL z incydentem;
  5. odtworzenie do T_target w strefie kopii kluczem tylko do odczytu, pg_amcheck, porównanie sum;
  6. testy niezmienności, uprawnień i szyfrowania w magazynie, `pgbackrest verify` na końcu.

Wymagania: Docker z Compose v2, Python 3.9+ (tylko biblioteka standardowa).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "common"))
import lib  # noqa: E402

PROJECT = "feniks-poc2"
BUCKET = "feniks-pgbackrest"
PGDATA = "/var/lib/postgresql/18/docker"
SECRET_NAMES = ["repo_cipher_pass", "postgres_password"]
PKI_SPECS = ["object-storage=object-storage,dr-s3.vpn"]
IMAGES = [lib.IMAGE, "chrislusf/seaweedfs:4.54", "ghcr.io/shopify/toxiproxy:2.13.0", "amazon/aws-cli:2.42.1"]
DENIED = ("accessdenied", "access denied", "denied", "forbidden", "objectlocked", "locked", "retention")

S3_ACTIONS = {
    "breakglass": ["Admin", "Read", "Write", "List", "Tagging"],
    "pgbr-writer-edge": [f"Read:{BUCKET}", f"Write:{BUCKET}", f"List:{BUCKET}"],
    "pgbr-reader": [f"Read:{BUCKET}", f"List:{BUCKET}"],
}
PROFILES = {"breakglass": "breakglass", "pgbr-writer-edge": "writer", "pgbr-reader": "reader"}


# --------------------------------------------------------------------------- sekrety i tożsamości S3

def gen_s3_identities(d: Path) -> list[str]:
    """Tożsamości S3 według dokumentu 05 (rozdział 2). Zwraca listę wartości sekretów do redakcji."""
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    reg = d / "s3-keys.json"
    if reg.exists():
        keys = json.loads(reg.read_text())
    else:
        keys = {}
        for name in S3_ACTIONS:
            ak, sk = lib.gen_access_key()
            keys[name] = {"accessKey": ak, "secretKey": sk}
        reg.write_text(json.dumps(keys, indent=2))
        os.chmod(reg, 0o600)

    s3 = {"identities": [{"name": n, "credentials": [keys[n]], "actions": a} for n, a in S3_ACTIONS.items()]}
    files = {
        "s3.json": json.dumps(s3, indent=2),
        "aws_credentials": "".join(f"[{PROFILES[n]}]\naws_access_key_id = {k['accessKey']}\n"
                                   f"aws_secret_access_key = {k['secretKey']}\n\n" for n, k in keys.items()),
        "writer_key": keys["pgbr-writer-edge"]["accessKey"],
        "writer_secret": keys["pgbr-writer-edge"]["secretKey"],
        "reader_key": keys["pgbr-reader"]["accessKey"],
        "reader_secret": keys["pgbr-reader"]["secretKey"],
    }
    for name, content in files.items():
        (d / name).write_text(content)
        os.chmod(d / name, 0o600)
    return [v for k in keys.values() for v in k.values()]


# --------------------------------------------------------------------------- pomocnicze

class Env:
    def __init__(self, c: lib.Compose):
        self.c = c
        self.tools = c.cid("s3-tools")
        self.prim = c.cid("db-primary")
        self.verifier = c.cid("backup-verifier")

    def aws(self, profile: str, *args: str):
        return lib.dexec(self.tools, "aws", "--profile", profile, "--output", "json", *args, check=False, timeout=90)

    def sh_tools(self, script: str):
        return lib.dexec(self.tools, "sh", "-c", script, check=False, timeout=90)

    def pgbr(self, cid: str, *args: str, check: bool = True, timeout: float = 900):
        return lib.dexec(cid, "pgbackrest", "--stanza=feniks", *args, user="postgres", check=check, timeout=timeout)

    def sql(self, cid: str, sql: str, db: str = "orders", check: bool = True):
        return lib.dexec(cid, "psql", "-X", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-d", db, "-c", sql,
                         user="postgres", check=check, timeout=300)

    def sql_json(self, cid: str, sql: str, db: str = "orders"):
        out = self.sql(cid, f"SELECT coalesce(json_agg(t), '[]'::json) FROM ({sql}) t", db).stdout.strip()
        return json.loads(out)


def check(name: str, opis: str, res, *, ok: bool, contains=DENIED) -> dict:
    text = (res.stdout + res.stderr).strip()
    if ok:
        passed = res.returncode == 0
    else:
        needles = (contains,) if isinstance(contains, str) else contains
        passed = res.returncode != 0 and any(n.lower() in text.lower() for n in needles)
    return {"test": name, "opis": opis, "oczekiwane": "sukces" if ok else "odmowa",
            "kod_wyjscia": res.returncode, "wynik": text[-600:], "zaliczony": passed}


def jparse(res) -> dict:
    try:
        return json.loads(res.stdout) if res.stdout.strip() else {}
    except json.JSONDecodeError:
        return {}


CHECKSUM = "SELECT count(*) AS wiersze, md5(string_agg(o::text, ',' ORDER BY id)) AS md5 FROM orders o"


# --------------------------------------------------------------------------- etapy

def phase_storage(e: Env, r: dict) -> None:
    lib.wait_until(lambda: e.aws("breakglass", "s3api", "list-buckets").returncode == 0,
                   timeout=120, interval=1, what="brama S3 SeaweedFS (HTTPS)")
    tests = []
    plain = e.sh_tools("curl -s -m 5 http://object-storage:8333/ ; echo \" [kod curl: $?]\"")
    text = plain.stdout + plain.stderr
    tests.append({"test": "S3-TLS-01", "opis": "brama S3 nie obsługuje zwykłego HTTP (tylko HTTPS)",
                  "oczekiwane": "odmowa", "kod_wyjscia": plain.returncode, "wynik": text.strip()[-300:],
                  "zaliczony": "HTTPS" in text or "kod curl: 52" in text or "kod curl: 56" in text})
    internal = e.sh_tools("for p in 8888 9333 8080 18888 19333; do "
                          "curl -s -o /dev/null -m 3 http://object-storage:$p/ ; echo \"port $p: kod curl $?\"; done")
    itext = (internal.stdout + internal.stderr).strip()
    tests.append({"test": "S3-SEG-01", "opis": "wewnętrzne API SeaweedFS (filer, master, volume, gRPC) "
                                               "niedostępne z sieci — tylko brama S3",
                  "oczekiwane": "odmowa połączenia (kod curl 7)", "kod_wyjscia": internal.returncode,
                  "wynik": itext, "zaliczony": itext.count("kod curl 7") == 5})

    cb = e.aws("breakglass", "s3api", "create-bucket", "--bucket", BUCKET, "--object-lock-enabled-for-bucket")
    if cb.returncode != 0:
        raise RuntimeError(f"create-bucket z Object Lock nieudane: {cb.stderr}")
    lock_cfg = {"ObjectLockEnabled": "Enabled", "Rule": {"DefaultRetention": {"Mode": "GOVERNANCE", "Days": 1}}}
    pl = e.aws("breakglass", "s3api", "put-object-lock-configuration", "--bucket", BUCKET,
               "--object-lock-configuration", json.dumps(lock_cfg))
    r["bucket"] = {
        "create_bucket": jparse(cb) or cb.stdout.strip(),
        "put_object_lock_configuration_kod": pl.returncode,
        "put_object_lock_configuration_blad": pl.stderr.strip()[-300:],
        "versioning": jparse(e.aws("breakglass", "s3api", "get-bucket-versioning", "--bucket", BUCKET)),
        "object_lock": jparse(e.aws("breakglass", "s3api", "get-object-lock-configuration", "--bucket", BUCKET)),
    }
    tests.append(check("IAM-01", "klucz zapisu nie zakłada bucketów",
                       e.aws("writer", "s3api", "create-bucket", "--bucket", "feniks-obcy"), ok=False))
    tests.append(check("IAM-02", "klucz zapisu nie zmienia konfiguracji Object Lock",
                       e.aws("writer", "s3api", "put-object-lock-configuration", "--bucket", BUCKET,
                             "--object-lock-configuration", json.dumps({"ObjectLockEnabled": "Enabled"})), ok=False))
    r["testy"] += tests


def phase_backup(e: Env, r: dict) -> None:
    t = time.monotonic()
    out = e.pgbr(e.prim, "stanza-create")
    r["czasy"]["stanza_create_s"] = round(time.monotonic() - t, 2)
    r["logi"]["pgbackrest-stanza-create.txt"] = out.stdout + out.stderr
    t = time.monotonic()
    out = e.pgbr(e.prim, "check")
    r["czasy"]["check_s"] = round(time.monotonic() - t, 2)
    r["logi"]["pgbackrest-check.txt"] = out.stdout + out.stderr

    e.sql(e.prim, """
        CREATE TABLE orders (
            id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            customer_id int           NOT NULL,
            amount      numeric(10,2) NOT NULL,
            status      text          NOT NULL,
            note        text,
            created_at  timestamptz   NOT NULL
        );
        SELECT setseed(0.42);
        INSERT INTO orders (customer_id, amount, status, note, created_at)
        SELECT 1 + (random() * 999)::int, round((random() * 5000)::numeric, 2),
               (ARRAY['nowe','oplacone','wyslane','dostarczone'])[1 + (random() * 3)::int],
               CASE WHEN g % 1000 = 0 THEN 'FENIKS-POC2-JAWNY-TEKST' END,
               timestamptz '2026-01-01 00:00+00' + make_interval(mins => g)
        FROM generate_series(1, 50000) g;""")
    r["dane"]["po_zaladowaniu"] = e.sql_json(e.prim, CHECKSUM)[0]
    r["dane"]["rozmiar_bazy"] = e.sql(e.prim, "SELECT pg_size_pretty(pg_database_size('orders'))").stdout.strip()

    t = time.monotonic()
    out = e.pgbr(e.prim, "--type=full", "backup")
    r["czasy"]["kopia_pelna_s"] = round(time.monotonic() - t, 2)
    r["logi"]["pgbackrest-backup-full.txt"] = out.stdout + out.stderr

    e.sql(e.prim, """
        INSERT INTO orders (customer_id, amount, status, created_at)
        SELECT 1 + (g % 1000), 100 + g, 'nowe', timestamptz '2026-11-01 00:00+00' + make_interval(secs => g)
        FROM generate_series(1, 1000) g;""")
    r["dane"]["przed_incydentem"] = e.sql_json(e.prim, CHECKSUM)[0]
    time.sleep(1.5)
    r["t_target"] = e.sql(e.prim, "SELECT to_char(clock_timestamp() AT TIME ZONE 'UTC', "
                                  "'YYYY-MM-DD HH24:MI:SS.US') || '+00'").stdout.strip()
    time.sleep(1.5)

    # S6: uszkodzenie logiczne (symulacja ransomware / błędu operatora) kontem administracyjnym
    e.sql(e.prim, "UPDATE orders SET status = 'ZASZYFROWANE', note = 'ransomware-poc' WHERE id % 3 = 0; "
                  "DELETE FROM orders WHERE id % 5 = 0;")
    r["dane"]["po_incydencie"] = e.sql_json(e.prim, CHECKSUM)[0]
    seg = e.sql(e.prim, "SELECT pg_walfile_name(pg_switch_wal())").stdout.strip()
    lib.wait_until(lambda: e.sql(e.prim, f"SELECT coalesce(last_archived_wal >= '{seg}', false) "
                                          "FROM pg_stat_archiver").stdout.strip() == "t",
                   timeout=180, interval=1, what=f"archiwizacja segmentu WAL {seg}")
    r["segment_wal_z_incydentem"] = seg
    r["archiwizacja"] = e.sql_json(e.prim, "SELECT archived_count, last_archived_wal, failed_count, "
                                           "last_failed_wal FROM pg_stat_archiver", db="postgres")[0]
    info = e.pgbr(e.prim, "info", "--output=json")
    r["pgbackrest_info"] = json.loads(info.stdout)
    r["logi"]["pgbackrest-info.txt"] = e.pgbr(e.prim, "info").stdout


def phase_restore(e: Env, r: dict) -> None:
    lib.dexec(e.verifier, "sh", "-c", f"mkdir -p {PGDATA} && chown -R postgres:postgres /var/lib/postgresql "
                                      f"&& chmod 0700 {PGDATA}")
    t0 = time.monotonic()
    out = e.pgbr(e.verifier, "--type=time", f"--target={r['t_target']}", "--target-action=promote", "restore")
    t1 = time.monotonic()
    r["logi"]["pgbackrest-restore.txt"] = out.stdout + out.stderr
    lib.dexec(e.verifier, "pg_ctl", "-D", PGDATA, "-l", "/tmp/pg-restore.log", "-w", "-t", "300",
              "-o", "-c listen_addresses='' -c archive_mode=off", "start", user="postgres", timeout=320)
    lib.wait_until(lambda: e.sql(e.verifier, "SELECT pg_is_in_recovery()", db="postgres").stdout.strip() == "f",
                   timeout=300, interval=0.5, what="koniec odtwarzania i promocja")
    t2 = time.monotonic()
    r["czasy"]["restore_pgbackrest_s"] = round(t1 - t0, 2)
    r["czasy"]["odtwarzanie_wal_i_promocja_s"] = round(t2 - t1, 2)
    r["czasy"]["pitr_razem_s"] = round(t2 - t0, 2)
    r["dane"]["po_odtworzeniu"] = e.sql_json(e.verifier, CHECKSUM)[0]
    amc = lib.dexec(e.verifier, "pg_amcheck", "--install-missing", "--heapallindexed", "-d", "orders",
                    user="postgres", check=False, timeout=600)
    r["pg_amcheck"] = {"kod_wyjscia": amc.returncode, "wynik": (amc.stdout + amc.stderr).strip()[-500:]}
    r["logi"]["postgres-restore.log"] = lib.dexec(e.verifier, "cat", "/tmp/pg-restore.log", check=False).stdout


def phase_immutability(e: Env, r: dict) -> None:
    label = r["pgbackrest_info"][0]["backup"][-1]["label"]
    prefix = f"feniks/backup/feniks/{label}/"
    manifest = prefix + "backup.manifest"
    tests = []

    objs = jparse(e.aws("reader", "s3api", "list-objects-v2", "--bucket", BUCKET, "--prefix", "feniks/"))
    contents = objs.get("Contents", [])
    r["obiekty_w_repozytorium"] = {"liczba": len(contents), "bajty": sum(o.get("Size", 0) for o in contents)}
    data_files = sorted((o for o in contents if o["Key"].startswith(prefix + "pg_data/")),
                        key=lambda o: o.get("Size", 0), reverse=True)
    wal_files = [o for o in contents if o["Key"].startswith("feniks/archive/feniks/") and "/0000" in o["Key"]]

    vers = jparse(e.aws("writer", "s3api", "list-object-versions", "--bucket", BUCKET, "--prefix", manifest))
    vid = vers.get("Versions", [{}])[0].get("VersionId")
    ret = e.aws("writer", "s3api", "get-object-retention", "--bucket", BUCKET, "--key", manifest, "--version-id", vid)
    if ret.returncode != 0:
        ret = e.aws("breakglass", "s3api", "get-object-retention", "--bucket", BUCKET, "--key", manifest,
                    "--version-id", vid)
    r["blokada_kopii"] = {"klucz": manifest, "wersja": vid, "retencja": jparse(ret) or ret.stderr.strip()[-300:]}

    tests.append(check("IMM-01", "klucz zapisu: trwałe usunięcie zablokowanej wersji pliku kopii",
                       e.aws("writer", "s3api", "delete-object", "--bucket", BUCKET, "--key", manifest,
                             "--version-id", vid), ok=False))
    tests.append(check("IMM-02", "klucz zapisu: usunięcie wersji z obejściem GOVERNANCE (bypass)",
                       e.aws("writer", "s3api", "delete-object", "--bucket", BUCKET, "--key", manifest,
                             "--version-id", vid, "--bypass-governance-retention"), ok=False))
    shorter = json.dumps({"Mode": "GOVERNANCE", "RetainUntilDate": lib.iso(time.time() + 60)})
    tests.append(check("IMM-03", "klucz zapisu: skrócenie retencji zablokowanej wersji",
                       e.aws("writer", "s3api", "put-object-retention", "--bucket", BUCKET, "--key", manifest,
                             "--version-id", vid, "--retention", shorter), ok=False))

    # Kanarek: osobny obiekt poza repozytorium pgBackRest — testy nie naruszają prawdziwej kopii
    canary = "poc/kanarek.txt"
    e.sh_tools("printf 'kanarek-v1' > /tmp/k1 && printf 'kanarek-v2-nadpisany' > /tmp/k2")
    v1 = jparse(e.aws("writer", "s3api", "put-object", "--bucket", BUCKET, "--key", canary, "--body", "/tmp/k1"))
    v1id = v1.get("VersionId")
    r["kanarek_retencja"] = jparse(e.aws("writer", "s3api", "get-object-retention", "--bucket", BUCKET,
                                         "--key", canary, "--version-id", v1id)) if v1id else None
    tests.append(check("IMM-04", "klucz zapisu: nadpisanie obiektu tworzy nową wersję (dozwolone)",
                       e.aws("writer", "s3api", "put-object", "--bucket", BUCKET, "--key", canary, "--body", "/tmp/k2"),
                       ok=True))
    tests.append(check("IMM-05", "klucz zapisu: usunięcie bez wersji tworzy tylko znacznik usunięcia (dozwolone)",
                       e.aws("writer", "s3api", "delete-object", "--bucket", BUCKET, "--key", canary), ok=True))
    old = e.sh_tools(f"aws --profile reader s3api get-object --bucket {BUCKET} --key {canary} "
                     f"--version-id {v1id} /tmp/k1-odczyt >/dev/null && cat /tmp/k1-odczyt")
    tests.append({"test": "IMM-06", "opis": "po nadpisaniu i usunięciu pierwotna wersja nadal jest do odczytu",
                  "oczekiwane": "treść „kanarek-v1”", "kod_wyjscia": old.returncode,
                  "wynik": (old.stdout + old.stderr).strip()[-300:], "zaliczony": old.stdout.strip() == "kanarek-v1"})
    r["kanarek_wersje"] = jparse(e.aws("breakglass", "s3api", "list-object-versions", "--bucket", BUCKET,
                                       "--prefix", canary))
    tests.append(check("IMM-07", "break-glass bez nagłówka bypass: usunięcie zablokowanej wersji",
                       e.aws("breakglass", "s3api", "delete-object", "--bucket", BUCKET, "--key", canary,
                             "--version-id", v1id), ok=False))
    tests.append(check("IMM-08", "break-glass z obejściem GOVERNANCE: usunięcie wersji (ścieżka awaryjna)",
                       e.aws("breakglass", "s3api", "delete-object", "--bucket", BUCKET, "--key", canary,
                             "--version-id", v1id, "--bypass-governance-retention"), ok=True))

    tests.append(check("IAM-03", "klucz odczytu: zapis obiektu",
                       e.aws("reader", "s3api", "put-object", "--bucket", BUCKET, "--key", "poc/obcy.txt",
                             "--body", "/tmp/k1"), ok=False))
    tests.append(check("IAM-04", "klucz odczytu: usunięcie obiektu kopii",
                       e.aws("reader", "s3api", "delete-object", "--bucket", BUCKET, "--key", manifest), ok=False))
    tests.append(check("IAM-05", "klucz odczytu: odczyt manifestu kopii (dozwolone)",
                       e.aws("reader", "s3api", "head-object", "--bucket", BUCKET, "--key", manifest), ok=True))

    def magic(key: str) -> tuple[str, str]:
        res = e.sh_tools(f"aws --profile reader s3api get-object --bucket {BUCKET} --key '{key}' /tmp/obj >/dev/null "
                         "&& head -c 8 /tmp/obj && echo && (grep -c -a '\\[backup\\]' /tmp/obj || true)")
        lines = (res.stdout or "").splitlines()
        return (lines[0] if lines else res.stderr.strip()[-200:]), (lines[1] if len(lines) > 1 else "")

    enc = {}
    for label_, key in [("manifest kopii", manifest),
                        ("największy plik danych", data_files[0]["Key"] if data_files else ""),
                        ("segment WAL", wal_files[0]["Key"] if wal_files else ""),
                        ("backup.info", "feniks/backup/feniks/backup.info"),
                        ("archive.info", "feniks/archive/feniks/archive.info")]:
        if key:
            head, plain_hits = magic(key)
            enc[label_] = {"klucz": key, "pierwsze_bajty": head, "jawny_naglowek_[backup]": plain_hits}
    r["szyfrowanie"] = enc
    tests.append({"test": "ENC-01", "opis": "obiekty w magazynie zaczynają się kopertą szyfru (Salted__), "
                                            "manifest nie zawiera jawnego tekstu",
                  "oczekiwane": "Salted__ we wszystkich", "kod_wyjscia": 0,
                  "wynik": json.dumps({k: v["pierwsze_bajty"] for k, v in enc.items()}, ensure_ascii=False),
                  "zaliczony": bool(enc) and all(v["pierwsze_bajty"] == "Salted__" and v["jawny_naglowek_[backup]"]
                                                 in ("", "0") for v in enc.values())})

    vr = e.pgbr(e.verifier, "verify", check=False)
    r["logi"]["pgbackrest-verify.txt"] = vr.stdout + vr.stderr
    tests.append(check("VER-01", "pgbackrest verify kluczem odczytu po wszystkich próbach usunięcia", vr, ok=True))
    r["testy"] += tests


def summarize(r: dict, meta: dict) -> tuple[dict, str]:
    tests = {t["test"]: t for t in r.get("testy", [])}
    d = r.get("dane", {})
    restored, before, bad = d.get("po_odtworzeniu", {}), d.get("przed_incydentem", {}), d.get("po_incydencie", {})
    lock = r.get("bucket", {}).get("object_lock", {}).get("ObjectLockConfiguration", {})
    ok = lambda *ids: all(tests.get(i, {}).get("zaliczony") for i in ids)  # noqa: E731
    criteria = {
        "kopia i odtworzenie działają z SeaweedFS": bool(restored) and restored.get("md5") == before.get("md5"),
        "PITR przywraca stan sprzed incydentu (suma kontrolna = stan przed, ≠ stan po incydencie)":
            bool(restored) and restored.get("md5") == before.get("md5") != bad.get("md5"),
        "bucket z wersjonowaniem i Object Lock (GOVERNANCE)":
            r.get("bucket", {}).get("versioning", {}).get("Status") == "Enabled"
            and lock.get("Rule", {}).get("DefaultRetention", {}).get("Mode") == "GOVERNANCE",
        "zablokowanej wersji nie da się trwale usunąć kluczem zapisu": ok("IMM-01", "IMM-02", "IMM-03"),
        "dane w magazynie są zaszyfrowane": ok("ENC-01"),
        "rozdział uprawnień kluczy (zapis / odczyt / break-glass)": ok("IAM-01", "IAM-02", "IAM-03", "IAM-04", "IAM-05"),
        "pgbackrest verify bez błędów": ok("VER-01"),
        "pg_amcheck bez błędów na odtworzonej bazie": r.get("pg_amcheck", {}).get("kod_wyjscia") == 0,
    }
    agg = {"kryteria": criteria, "wynik": "SUKCES" if all(criteria.values()) else "NIEPOWODZENIE",
           "testy_zaliczone": f"{sum(t['zaliczony'] for t in tests.values())}/{len(tests)}",
           "czasy": r.get("czasy", {})}

    info = (r.get("pgbackrest_info") or [{}])[0]
    bk = (info.get("backup") or [{}])[-1]
    size_db = bk.get("info", {}).get("size")
    size_repo = bk.get("info", {}).get("repository", {}).get("size")
    lines = [
        "# PoC-2 — pgBackRest → SeaweedFS: kopie szyfrowane, niezmienne, odtworzenie PITR",
        "",
        f"**Wynik: {agg['wynik']}** · data: {meta['srodowisko']['data_utc']} · testy: {agg['testy_zaliczone']}",
        "",
        "Plik wygenerowany automatycznie przez `poc/poc2-kopie-s3/run_poc2.py`. Surowe dane: `wyniki.json`, "
        "logi pgBackRest i PostgreSQL: `logi/`, sumy kontrolne: `SHA256SUMS`.",
        "",
        "## Kryteria sukcesu (dokument 13 + PITR z runbooka RB-02)",
        "",
        "| Kryterium | Spełnione |",
        "|---|---|",
    ]
    lines += [f"| {k} | {'tak' if v else '**nie**'} |" for k, v in criteria.items()]
    cz = r.get("czasy", {})
    lines += [
        "",
        "## Pomiary",
        "",
        "| Miara | Wartość |",
        "|---|---|",
        f"| Rozmiar bazy `orders` (51 000 wierszy przed incydentem) | {d.get('rozmiar_bazy', '—')} |",
        f"| Kopia pełna: dane w klastrze → w repozytorium (zstd + AES-256-CBC) | "
        f"{size_db and round(size_db / 2**20, 1)} MiB → {size_repo and round(size_repo / 2**20, 1)} MiB |",
        f"| `stanza-create` przez tunel [s] | {cz.get('stanza_create_s', '—')} |",
        f"| `check` (test archiwizacji WAL) [s] | {cz.get('check_s', '—')} |",
        f"| Kopia pełna [s] | {cz.get('kopia_pelna_s', '—')} |",
        f"| PITR: `pgbackrest restore` kluczem odczytu [s] | {cz.get('restore_pgbackrest_s', '—')} |",
        f"| PITR: odtworzenie WAL do T_target i promocja [s] | {cz.get('odtwarzanie_wal_i_promocja_s', '—')} |",
        f"| **PITR razem (od startu odtwarzania do bazy gotowej do zapisu)** [s] | **{cz.get('pitr_razem_s', '—')}** |",
        "",
        "Czasy dotyczą małej bazy laboratoryjnej i nie obejmują wykrycia incydentu ani wyznaczenia T_target "
        "z logów — to mierzy test DR-02 (dokument 06).",
        "",
        "## Dane: sumy kontrolne",
        "",
        "| Stan | Wiersze | MD5 całej tabeli |",
        "|---|---|---|",
        f"| po załadowaniu (przed kopią pełną) | {d.get('po_zaladowaniu', {}).get('wiersze')} | `{d.get('po_zaladowaniu', {}).get('md5')}` |",
        f"| przed incydentem (zmiany po kopii — tylko w WAL) | {before.get('wiersze')} | `{before.get('md5')}` |",
        f"| po incydencie S6 (UPDATE co 3., DELETE co 5. zamówienia) | {bad.get('wiersze')} | `{bad.get('md5')}` |",
        f"| **po odtworzeniu do T_target = {r.get('t_target')}** | **{restored.get('wiersze')}** | `{restored.get('md5')}` |",
        "",
        "## Testy niezmienności, uprawnień i szyfrowania",
        "",
        "| Test | Opis | Oczekiwane | Zaliczony |",
        "|---|---|---|---|",
    ]
    for t in r.get("testy", []):
        lines.append(f"| {t['test']} | {t['opis']} | {t['oczekiwane']} | {'tak' if t['zaliczony'] else '**nie**'} |")
    lines += ["", "## Konfiguracja magazynu", "",
              f"- wersjonowanie: `{r.get('bucket', {}).get('versioning')}`",
              f"- Object Lock: `{lock}`",
              f"- retencja wersji manifestu kopii: `{r.get('blokada_kopii', {}).get('retencja')}`",
              f"- obiekty w repozytorium: {r.get('obiekty_w_repozytorium')}",
              "", "## Środowisko", ""]
    lines += [f"- {k}: {v}" for k, v in meta["srodowisko"].items()]
    lines += [f"- obraz `{k}`: `{v}`" for k, v in meta["obrazy"].items()]
    lines += [f"- pgBackRest: {meta['pgbackrest']}"]
    if r.get("blad"):
        lines += ["", "## Błąd", "", "```text", r["blad"][-2500:], "```"]
    return agg, "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--keep", action="store_true", help="nie usuwaj środowiska po teście")
    ap.add_argument("--rebuild", action="store_true", help="przebuduj obraz PostgreSQL + pgBackRest")
    args = ap.parse_args()

    pgbr = lib.ensure_image(args.rebuild)
    secret_values = list(lib.gen_secrets(HERE / ".secrets", SECRET_NAMES).values())
    secret_values += gen_s3_identities(HERE / ".secrets")
    lib.gen_pki(HERE / ".pki", PKI_SPECS)
    c = lib.Compose(HERE, PROJECT)

    meta = {"srodowisko": lib.environment_info(), "obrazy": lib.image_ids(IMAGES), "pgbackrest": pgbr}
    r = {"start_utc": lib.iso(), "czasy": {}, "dane": {}, "testy": [], "logi": {}}
    try:
        c("down", "-v", "--remove-orphans", check=False, timeout=120)
        lib.log("start: object-storage (SeaweedFS, S3 przez HTTPS), vpn-link, narzędzia S3")
        c("up", "-d", "object-storage", "vpn-link", "s3-tools", "backup-verifier", timeout=300)
        c("up", "-d", "--wait", "db-primary", timeout=300)
        e = Env(c)
        lib.log("bucket z wersjonowaniem i Object Lock (konto break-glass), testy bramy S3")
        phase_storage(e, r)
        lib.log("stanza-create, check, dane syntetyczne, kopia pełna, incydent S6")
        phase_backup(e, r)
        lib.log(f"odtworzenie PITR do {r['t_target']} kluczem tylko do odczytu")
        phase_restore(e, r)
        lib.log("testy niezmienności, uprawnień i szyfrowania; pgbackrest verify")
        phase_immutability(e, r)
        r["status"] = "ukończony"
    except Exception as ex:  # noqa: BLE001 — błąd też jest wynikiem PoC; dowody zapisujemy niżej
        r["status"] = "błąd"
        r["blad"] = str(ex)[-4000:]
        lib.log(f"BŁĄD — {str(ex).splitlines()[0]}")
    finally:
        r["koniec_utc"] = lib.iso()
        logs = r.pop("logi")
        for svc in ("object-storage", "vpn-link", "db-primary", "backup-verifier"):
            logs[f"{svc}.log"] = c.logs(svc)
        for svc, path in (("db-primary", "/var/log/pgbackrest"), ("backup-verifier", "/var/log/pgbackrest")):
            res = lib.run(["docker", "compose", "-p", PROJECT, "-f", str(HERE / "compose.yaml"), "exec", "-T",
                           svc, "sh", "-c", f"tail -n 400 {path}/*.log"], check=False)
            logs[f"pgbackrest-{svc}-pliki-logu.txt"] = res.stdout + res.stderr

    agg, summary = summarize(r, meta)
    out_dir = lib.EVIDENCE_DIR / "PoC-2" / lib.stamp()
    files = {f"logi/{k}": v for k, v in logs.items()}
    files["wyniki.json"] = lib.jdump({"meta": meta, "podsumowanie": agg, "wyniki": r})
    files["podsumowanie.md"] = summary
    lib.write_evidence(out_dir, files, secret_values)
    if not args.keep:
        c("down", "-v", "--remove-orphans", check=False, timeout=120)
    lib.log(f"wynik: {agg['wynik']} ({agg['testy_zaliczone']} testów) — dowody: {out_dir.relative_to(lib.ROOT)}")
    print(json.dumps(agg, ensure_ascii=False, indent=2))
    return 0 if agg["wynik"] == "SUKCES" else 1


if __name__ == "__main__":
    sys.exit(main())
