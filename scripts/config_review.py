#!/usr/bin/env python3
"""Przegląd konfiguracji przed audytem technicznym (US-33; dokument 15). `make audit`.

Porównuje działające środowisko z tym, co obiecuje dokumentacja: obrazy, kontenery, sekrety, role bazy,
magazyn kopii, TLS, monitoring i ślad audytu. Uzupełnia testy, które sprawdzają zachowanie (check-env,
check-e2e, check-backup, check-sec) — tu chodzi o ustawienia i uprawnienia. Niczego nie zmienia:
zapytania SQL kończą się ROLLBACK, a storage/create-bucket.sh --sprawdz tylko porównuje ustawienia bucketu.

Wymaga `make up` i `make seed`. Każda kontrola ma jeden z wyników:
  zgodne      — konfiguracja jest taka, jak w dokumentacji;
  odstępstwo  — znane i opisane w dokumencie 15 (najczęściej element Should z ADR-012);
  NIEZGODNE   — do naprawy: konfiguracji albo dokumentacji.
Dowody: evidence/US-33/<czas>/ (przeglad.md, wyniki.json, SHA256SUMS). Kod wyjścia 0 = brak NIEZGODNE.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import secrets as rnd
import socket
import stat
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from opslib import ROOT, SECRETS, compose, evidence_dir, https, iso, run, secret, write_sha256sums  # noqa: E402

PROJECT = os.environ.get("COMPOSE_PROJECT_NAME", "feniks")
DB_IMAGE = "feniks/postgres-pgbackrest:18.7"
APP_IMAGE = "feniks/app:dev"
SKAN_PORTOW = """
import json, socket, sys
for nazwa, ip in json.loads(sys.argv[1]).items():
    for port in range(1, 20001):
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex((ip, port)) == 0:
                print(f"{nazwa}:{port}")
"""
PORTS = {"gateway": 8443, "grafana": 3000, "vpn-link": 8475}
OTWARTE_SIECI = {"net-client", "net-ops", "net-chaos"}  # porty na 127.0.0.1 hosta (dokument 03, rozdz. 4)
DNI_DO_WYGASNIECIA = 14
ROOT_ZNANE = {"alloy", "blackbox", "object-storage", "vpn-link"}  # uid 0 z obrazu producenta — do US-31 (Should)

# Macierz sekretów: który plik może zobaczyć który kontener (dokument 05, rozdziały 2 i 6). Lista jest
# wpisana tu celowo, a nie czytana z Compose — inaczej kontrola porównywałaby konfigurację z samą sobą.
CA = "pki/ca.crt"
SEKRETY: dict[str, set[str]] = {
    "gateway": {CA, "pki/gateway.crt", "pki/gateway.key"},
    "app-primary": {CA, "app_rw_password", "pki/app-primary.crt", "pki/app-primary.key"},
    "app-standby": {CA, "app_rw_password", "pki/app-standby.crt", "pki/app-standby.key"},
    "db-primary": {CA, "pki/db-primary.crt", "pki/db-primary.key", "postgres_password", "app_rw_password",
                   "replicator_password", "monitoring_password", "dr_operator_password", "api_key_hashes",
                   "pgbr_writer_edge_key", "pgbr_writer_edge_secret", "repo_cipher_pass"},
    "backup-scheduler": {CA, "pgbr_writer_edge_key", "pgbr_writer_edge_secret", "repo_cipher_pass"},
    "vpn-link": set(),
    "db-replica": {CA, "pki/db-replica.crt", "pki/db-replica.key", "replicator_password",
                   "pgbr_reader_key", "pgbr_reader_secret", "repo_cipher_pass"},
    "object-storage": {"s3_identities.json", "pki/object-storage.crt", "pki/object-storage.key"},
    "backup-verifier": {CA, "pgbr_reader_key", "pgbr_reader_secret", "repo_cipher_pass"},
    "prometheus": set(), "node-exporter-edge": set(), "node-exporter-dr": set(), "ai-predictor": set(),
    "grafana": {"grafana_admin_password"},
    "alloy": {CA}, "blackbox": {CA},
    "pg-exporter-edge": {CA, "monitoring_password"}, "pg-exporter-dr": {CA, "monitoring_password"},
    "rpo-probe": {CA, "api_key_rpo_probe"},
}
# Tego nie dostaje żaden kontener — tylko skrypty na hoście (klucz break-glass zna magazyn, w s3_identities.json)
TYLKO_HOST = {"ca-private/ca.key", "breakglass_key", "breakglass_secret", "pgbr_writer_dr_key",
              "pgbr_writer_dr_secret", "api_key_loadgen"}

UPRAWNIENIA_APP_RW = {"customers": "INSERT,SELECT,UPDATE", "products": "INSERT,SELECT,UPDATE",
                      "orders": "INSERT,SELECT,UPDATE", "order_items": "INSERT,SELECT,UPDATE",
                      "heartbeats": "INSERT,SELECT,UPDATE", "api_keys": "SELECT", "seed_info": ""}
ROLE = ["app_rw:", "dr_operator:", "monitoring:pg_monitor",
        "postgres:super+createrole+createdb+replication+bypassrls", "replicator:replication"]
ALERTY = {"AL-01", "AL-02", "AL-04", "AL-07", "AL-11", "AL-12", "AL-13", "AL-16"}


class Przeglad:
    def __init__(self) -> None:
        self.wyniki: list[dict] = []
        self.obszar = ""

    def sekcja(self, nazwa: str) -> None:
        self.obszar = nazwa
        print(f"\n== {nazwa}")

    def dodaj(self, opis: str, wymaganie: str, zgodne: bool, szczegoly: str = "", *,
              odstepstwo: bool = False) -> bool:
        wynik = "zgodne" if zgodne else ("odstępstwo" if odstepstwo else "NIEZGODNE")
        nr = f"K-{len(self.wyniki) + 1:02d}"
        self.wyniki.append({"id": nr, "obszar": self.obszar, "wymaganie": wymaganie, "kontrola": opis,
                            "wynik": wynik, "szczegoly": szczegoly})
        print(f"{nr}  {wynik:<10}  {opis}{' — ' + szczegoly if szczegoly else ''}", flush=True)
        return zgodne

    def proba(self, opis: str, wymaganie: str, funkcja) -> None:
        """Kontrola, która sama może się nie udać (np. brak usługi) — błąd to niezgodność z opisem błędu."""
        try:
            zgodne, szczegoly = funkcja()
        except Exception as e:  # noqa: BLE001
            zgodne, szczegoly = False, f"kontrola przerwana: {type(e).__name__}: {str(e)[:200]}"
        self.dodaj(opis, wymaganie, zgodne, szczegoly)

    def obszar_kontroli(self, funkcja, *args) -> None:
        """Cały obszar; przerwany w połowie (np. zatrzymana baza) to też niezgodność, a nie koniec przeglądu."""
        try:
            funkcja(self, *args)
        except Exception as e:  # noqa: BLE001
            self.dodaj("pozostałe kontrole tego obszaru", "—", False,
                       f"przerwane: {type(e).__name__}: {str(e)[:200]}")


# --------------------------------------------------------------------------- pomocnicze

def kontenery() -> dict[str, dict]:
    ids = run(["docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={PROJECT}"]).stdout.split()
    if not ids:
        sys.exit("środowisko nie działa — najpierw make up i make seed")
    return {c["Config"]["Labels"]["com.docker.compose.service"]: c
            for c in json.loads(run(["docker", "inspect", *ids]).stdout)}


def sql(service: str, zapytanie: str, db: str = "postgres") -> subprocess.CompletedProcess:
    return compose("exec", "-T", "-u", "postgres", service, "psql", "-XAtq", "-v", "ON_ERROR_STOP=1",
                   "-v", "VERBOSITY=sqlstate", "-d", db, "-c", zapytanie, check=False)


def wartosc(service: str, zapytanie: str, db: str = "postgres") -> str:
    r = sql(service, zapytanie, db)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[-200:])
    return r.stdout.strip()


def odmowa(service: str, rola: str, polecenie: str, db: str = "orders") -> bool:
    """Polecenie wykonane jako rola kończy się brakiem uprawnień (SQLSTATE 42501); zawsze ROLLBACK."""
    r = sql(service, f"begin; set local role {rola}; {polecenie}; rollback", db)
    return "42501" in r.stderr


def http(url: str, uzytkownik: str | None = None, haslo: str | None = None) -> tuple[int, str]:
    req = urllib.request.Request(url)
    if uzytkownik:
        req.add_header("Authorization", "Basic " + base64.b64encode(f"{uzytkownik}:{haslo}".encode()).decode())
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""


def w_sieci(siec: str, polecenie: str, *montaze: str, timeout: float = 90) -> str:
    """Polecenie bash w jednorazowym kontenerze z obrazem bazy, podłączonym tylko do podanej sieci."""
    cmd = ["docker", "run", "--rm", "--network", f"{PROJECT}_{siec}", "--entrypoint", "bash"]
    for m in montaze:
        cmd += ["-v", m]
    r = run([*cmd, DB_IMAGE, "-c", polecenie], check=False, timeout=timeout)
    return r.stdout + r.stderr


def tajne_wartosci(katalog: Path = SECRETS) -> dict[str, str]:
    """Wartości, których szukamy w logach, w docker inspect i w repozytorium → plik, z którego pochodzą.

    Hasła i klucze, same skróty kluczy API (pole wiersza „klient skrót zakresy”) i treść kluczy prywatnych PEM.
    Pomijamy certyfikaty (jawne) i s3_identities.json (powtarza klucze z pozostałych plików).
    """
    out = {}
    for f in sorted(katalog.rglob("*")):
        plik = f.relative_to(katalog)
        if not f.is_file() or any(c.startswith(".") for c in plik.parts) or f.suffix in (".json", ".crt"):
            continue
        for wiersz in f.read_text().splitlines():
            skroty = re.findall(r"\b[0-9a-f]{64}\b", wiersz) if f.name == "api_key_hashes" else [wiersz.strip()]
            out |= {w: plik.as_posix() for w in skroty if len(w) >= 16 and not w.startswith(("#", "-----"))}
    return out


def plik_sekretu(montowanie: dict, cele: dict[str, str]) -> str | None:
    """Plik z katalogu sekretów, który kontener widzi przez to montowanie — obojętnie, w jakim miejscu.

    Rozstrzyga ścieżka źródłowa. Docker Desktop na WSL2 potrafi podać źródło bez nazwy pliku; wtedy dla
    /run/secrets nazwę daje Compose (cele: ścieżka w kontenerze → plik).
    """
    if montowanie.get("Type") != "bind":
        return None
    zrodlo = montowanie["Source"].rstrip("/")
    if m := re.search(rf"/{re.escape(SECRETS.name)}/(.+)$", zrodlo):
        return m[1]
    if zrodlo.endswith(f"/{SECRETS.name}") or f"{SECRETS}/".startswith(f"{zrodlo}/"):
        return "(cały katalog sekretów)"
    if (cel := montowanie["Destination"]).startswith("/run/secrets/"):
        return cele.get(cel, f"(nieznany plik {cel})")
    return None


def cele_sekretow(cfg: dict, usluga: str) -> dict[str, str]:
    """Z Compose: ścieżka w kontenerze → plik względem katalogu sekretów."""
    out = {}
    for s in cfg["services"].get(usluga, {}).get("secrets") or []:
        cel, plik = s.get("target") or s["source"], cfg["secrets"][s["source"]]["file"]
        out[cel if cel.startswith("/") else f"/run/secrets/{cel}"] = plik.rsplit(f"/{SECRETS.name}/", 1)[-1]
    return out


# --------------------------------------------------------------------------- kontrole

def obrazy(p: Przeglad, cs: dict[str, dict]) -> None:
    p.sekcja("Obrazy i wersje")
    cfg = json.loads(compose("--profile", "*", "config", "--format", "json").stdout)["services"]
    zewn = {n: s["image"] for n, s in cfg.items() if not s["image"].startswith("feniks/")}
    zle = [n for n, i in zewn.items() if not re.search(r":[^:@/]+@sha256:[0-9a-f]{64}$", i) or ":latest@" in i]
    p.dodaj("obrazy zewnętrzne przypięte do wersji i digestu", "SR-12, NFR-07", not zle,
            f"{len(zewn)} usług, {len(set(zewn.values()))} obrazów" if not zle else ", ".join(zle))

    def digesty():
        rozne = []
        for n, c in cs.items():
            if n in zewn:
                want = zewn[n].split("@")[1]
                img = json.loads(run(["docker", "image", "inspect", c["Image"]]).stdout)[0]
                if not any(d.endswith(want) for d in img.get("RepoDigests") or []):
                    rozne.append(n)
        return not rozne, "digest obrazu = digest z Compose" if not rozne else ", ".join(rozne)
    p.proba("działające kontenery pochodzą z przypiętych obrazów", "SR-12", digesty)

    from_ = [(str(d.relative_to(ROOT)), ln) for d in sorted(ROOT.glob("*/**/Dockerfile")) if "poc" not in d.parts
             for ln in d.read_text().splitlines() if ln.startswith("FROM ")]
    bez = [f"{d}: {ln}" for d, ln in from_ if "@sha256:" not in ln]
    p.dodaj("obrazy bazowe w Dockerfile przypięte do digestu", "SR-12", bool(from_) and not bez,
            "; ".join(bez) or f"{len(from_)} obrazy bazowe: {', '.join(sorted({d for d, _ in from_}))}")


def kontenery_kontrole(p: Przeglad, cs: dict[str, dict]) -> None:
    p.sekcja("Kontenery i porty")
    zle = []
    for n, c in cs.items():
        h = c["HostConfig"]
        if (h["Privileged"] or h.get("CapAdd") or h.get("Devices") or h["NetworkMode"] == "host"
                or h.get("PidMode") or h.get("IpcMode") == "host"
                or any("docker.sock" in m.get("Source", "") for m in c["Mounts"])):
            zle.append(n)
    p.dodaj("żaden kontener nie jest uprzywilejowany i nie widzi docker.sock ani przestrzeni hosta",
            "SR-03, T-20", not zle, f"{len(cs)} kontenerów" if not zle else ", ".join(zle))

    porty = sorted((n, b["HostIp"], int(b["HostPort"])) for n, c in cs.items()
                   for bs in (c["NetworkSettings"]["Ports"] or {}).values() for b in bs or [])
    oczekiwane = sorted((n, "127.0.0.1", port) for n, port in PORTS.items() if n in cs)
    p.dodaj("porty na hoście: tylko brama, Grafana i API łącza, tylko na 127.0.0.1", "SR-12, T-14",
            porty == oczekiwane, ", ".join(f"{n} {ip}:{pt}" for n, ip, pt in porty))

    def z_zewnatrz():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))  # nic nie wysyła — ustala adres interfejsu wyjściowego
            ip = s.getsockname()[0]
        if ip.startswith("127."):
            return False, "host nie ma drugiego interfejsu — uruchom kontrolę z włączoną siecią"
        otwarte = []
        sprawdzane = sorted({*PORTS.values(), *(pt for _, _, pt in porty)})
        for port in sprawdzane:
            with socket.socket() as s:
                s.settimeout(2)
                if s.connect_ex((ip, port)) == 0:
                    otwarte.append(str(port))
        with socket.socket() as s:  # kontrola pozytywna metody
            s.settimeout(2)
            lokalnie = s.connect_ex(("127.0.0.1", 8443)) == 0
        return not otwarte and lokalnie, (f"{', '.join(map(str, sprawdzane))} zamknięte na interfejsie sieciowym, "
                                          "na 127.0.0.1 otwarte" if not otwarte else "otwarte: " + ", ".join(otwarte))
    p.proba("porty niedostępne z sieci lokalnej (SEC-08, część hosta)", "SR-09, SR-12", z_zewnatrz)

    bez_limitu = [n for n, c in cs.items() if not c["HostConfig"]["Memory"] or not c["HostConfig"]["NanoCpus"]]
    suma = sum(c["HostConfig"]["Memory"] for c in cs.values()) / 2**30
    p.dodaj("limit pamięci i CPU na każdym kontenerze", "SR-12", not bez_limitu,
            f"suma limitów pamięci {suma:.1f} GiB" if not bez_limitu else ", ".join(bez_limitu))

    def pamiec():
        r = run(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", *[c["Id"] for c in cs.values()]])
        jedn = {"B": 1, "KiB": 2**10, "MiB": 2**20, "GiB": 2**30}
        uzyte = [re.match(r"([\d.]+)([A-Za-z]+)", ln).groups() for ln in r.stdout.splitlines() if ln.strip()]
        gb = sum(float(x) * jedn[j] for x, j in uzyte) / 1e9
        return len(uzyte) == len(cs) and 0 < gb <= 6, f"{gb:.2f} GB w {len(uzyte)} kontenerach"
    p.proba("zużycie pamięci mieści się w 6 GB (PERF-02)", "NFR-08", pamiec)

    # uid procesu głównego z /proc/1 w przestrzeni PID kontenera: część obrazów nie ma powłoki, a docker top
    # zależy od wersji ps na maszynie z Dockerem
    def uid(c: dict) -> str:
        r = run(["docker", "run", "--rm", "--network", "none", "--pid", f"container:{c['Id']}", "--entrypoint",
                 "sed", DB_IMAGE, "-n", r"s/^Uid:\s*\([0-9]*\).*/\1/p", "/proc/1/status"], check=False)
        return r.stdout.strip()
    with ThreadPoolExecutor(6) as pula:
        uidy = dict(zip(cs, pula.map(uid, cs.values()), strict=True))
    root = sorted(n for n, u in uidy.items() if u == "0")
    nieznane = sorted(n for n, u in uidy.items() if not u.isdigit())
    znane, opis_s1 = set(ROOT_ZNANE), ""
    if any(m["Destination"] == "/pgwal-kopia" for m in cs["db-primary"]["Mounts"]):
        # Nakładka S1 (make demo): PID 1 bazy Edge to skrypt, który kopiuje WAL z tmpfs i uruchamia serwer.
        serwer = set(compose("exec", "-T", "db-primary", "bash", "-c", "grep -lE '^Name:\\s+postgres$' "
                             "/proc/[0-9]*/status | xargs awk '/^Uid:/ {print $2}'", check=False).stdout.split())
        if serwer and "0" not in serwer:
            znane.add("db-primary")
            opis_s1 = f" (db-primary: skrypt nakładki S1, serwer bazy jako uid {', '.join(sorted(serwer))})"
    p.dodaj("procesy główne bez uprawnień roota", "SR-03 (Should, US-31)", not root and not nieznane,
            f"nie odczytano: {', '.join(nieznane)}" if nieznane
            else f"root w {len(root)} z {len(cs)}: {', '.join(root)}{opis_s1}",
            odstepstwo=not nieznane and set(root) <= znane)
    bez_hard = [n for n, c in cs.items() if not c["HostConfig"].get("CapDrop")
                or not any("no-new-privileges" in o for o in c["HostConfig"].get("SecurityOpt") or [])]
    p.dodaj("cap_drop: ALL i no-new-privileges", "SR-12 (Should, US-31)", not bez_hard,
            f"nieustawione w {len(bez_hard)} z {len(cs)} kontenerów" if bez_hard else "", odstepstwo=True)

    sieci = json.loads(run(["docker", "network", "inspect", *run(
        ["docker", "network", "ls", "-q", "--filter", f"label=com.docker.compose.project={PROJECT}"]
    ).stdout.split()]).stdout)
    otwarte = {s["Name"].removeprefix(PROJECT + "_") for s in sieci if not s["Internal"]}
    p.dodaj("sieci bez wyjścia do Internetu poza trzema z portami na hoście", "SR-09, NFR-09",
            otwarte <= OTWARTE_SIECI, f"{len(sieci) - len(otwarte)} z {len(sieci)} sieci internal; "
            f"pozostałe: {', '.join(sorted(otwarte))}")

    def otwarte_porty(siec: str, tylko: set[str] | None = None) -> set[str]:
        # porty TCP, na których odpowiadają sąsiedzi z tej sieci, widziane z kontenera podłączonego tylko do niej
        sasiedzi = {n: c["NetworkSettings"]["Networks"].get(f"{PROJECT}_{siec}") for n, c in cs.items()
                    if tylko is None or n in tylko}
        adresy = {n: s["IPAddress"] for n, s in sasiedzi.items() if s}
        r = run(["docker", "run", "--rm", "--network", f"{PROJECT}_{siec}", "--entrypoint", "python", APP_IMAGE,
                 "-c", SKAN_PORTOW, json.dumps(adresy)], timeout=120)
        return set(r.stdout.split())
    # W sieciach ośrodków szukamy tylko sond i agenta metryk; port aplikacji potwierdza, że skan w ogóle działa.
    aplikacje = {"net-edge-dmz": "app-primary", "net-edge-data": "app-primary",
                 "net-dr-front": "app-standby", "net-dr-data": "app-standby"}
    with ThreadPoolExecutor() as pula:
        klient = pula.submit(otwarte_porty, "net-client")
        skany = {s: pula.submit(otwarte_porty, s, {a, "alloy", "blackbox"}) for s, a in aplikacje.items()}
    widoczne = klient.result()
    zbedne = sorted(widoczne - {"gateway:443", "gateway:8404"})  # 8404 odpowiada 403 — osobna kontrola
    zbedne += [f"{o} z {s}" for s, w in skany.items() for o in sorted(w.result() - {f"{aplikacje[s]}:8443"})]
    slepe = [s for s, w in skany.items() if f"{aplikacje[s]}:8443" not in w.result()]
    p.dodaj("z sieci klienta dostępna jest tylko brama, a sondy i Alloy tylko z sieci monitoringu "
            "(SEC-08, część sieciowa)", "SR-09, SR-12", "gateway:443" in widoczne and not zbedne and not slepe,
            f"otwarte porty 1–20000 z net-client: {', '.join(sorted(widoczne))}"
            + (f"; zbędne: {', '.join(zbedne)}" if zbedne else "") + (f"; skan nie działa: {slepe}" if slepe else ""))


def sekrety(p: Przeglad, cs: dict[str, dict]) -> None:
    p.sekcja("Sekrety i poświadczenia")

    cfg = json.loads(compose("--profile", "*", "config", "--format", "json").stdout)
    mam = {n: {plik_sekretu(m, cele_sekretow(cfg, n)) for m in c["Mounts"]} - {None} for n, c in cs.items()}
    rozne = [f"{n}: nadmiar {sorted(m - SEKRETY.get(n, set()))}, brak {sorted(SEKRETY.get(n, set()) - m)}"
             for n, m in mam.items() if m != SEKRETY.get(n, set())]
    p.dodaj("każdy kontener dostaje tylko swoje sekrety (macierz z dokumentu 05)", "SR-03, SR-04", not rozne,
            f"{len(mam)} kontenerów, {sum(map(len, mam.values()))} montowań" if not rozne else "; ".join(rozne))
    wyciek = sorted({s for m in mam.values() for s in m} & TYLKO_HOST)
    zmienione = sorted(s for s in TYLKO_HOST if not (SECRETS / s).is_file())  # inna nazwa = kontrola na pusto
    p.dodaj("klucz CA, break-glass, klucz zapisu DR i klucz klienta nie trafiają do żadnego kontenera",
            "SR-04, SR-08", not wyciek and not zmienione,
            f"{len(TYLKO_HOST)} plików tylko na hoście" if not wyciek and not zmienione
            else f"zamontowane: {wyciek}, brak pliku: {zmienione}")
    kopie = {n for n, m in mam.items() if any(s.startswith("pgbr_") or s == "repo_cipher_pass" for s in m)}
    p.dodaj("aplikacje, brama i monitoring bez kluczy do magazynu kopii", "SR-04, T-03",
            kopie <= {"db-primary", "backup-scheduler", "db-replica", "backup-verifier"},
            "klucze kopii mają tylko: " + ", ".join(sorted(kopie)))

    tajne = tajne_wartosci()
    dosc = len(tajne) >= 15  # tyle najmniej ma komplet z init-secrets.sh; mniej = kontrola na pusto
    inspekcja = json.dumps(list(cs.values()))
    w_inspect = sorted({n for w, n in tajne.items() if w in inspekcja})
    p.dodaj("wartości sekretów nie widać w docker inspect", "SR-08", dosc and not w_inspect,
            ", ".join(w_inspect) or f"szukano {len(tajne)} wartości z {len(set(tajne.values()))} plików")

    def log(c: dict) -> str:
        r = run(["docker", "logs", c["Id"]], check=False, timeout=120)
        return r.stdout + r.stderr
    with ThreadPoolExecutor(6) as pula:
        logi = dict(zip(cs, pula.map(log, cs.values()), strict=True))
    w_logach = sorted({f"{n}: {plik}" for n, tresc in logi.items() for w, plik in tajne.items() if w in tresc})
    wierszy = sum(t.count("\n") for t in logi.values())
    p.dodaj("wartości sekretów i skrótów kluczy nie ma w logach kontenerów", "SR-08",
            dosc and wierszy > 0 and not w_logach,
            ", ".join(w_logach) or f"szukano {len(tajne)} wartości w {wierszy} wierszach z {len(logi)} kontenerów")

    if (ROOT / ".git").exists():
        w_repo, plikow = set(), 0
        for f in run(["git", "ls-files", "-z"]).stdout.split("\0"):
            sciezka = ROOT / f
            if f and sciezka.is_file():
                plikow += 1
                tresc = sciezka.read_bytes()
                w_repo |= {f"{f}: {n}" for w, n in tajne.items() if w.encode() in tresc}
        p.dodaj("wartości sekretów nie ma w plikach repozytorium", "SR-08, T-05", dosc and plikow > 0 and not w_repo,
                ", ".join(sorted(w_repo)) or f"szukano {len(tajne)} wartości w {plikow} plikach")

    zle, wszystkie = [], [SECRETS, *SECRETS.rglob("*")]
    for f in wszystkie:
        tryb = stat.S_IMODE(f.stat().st_mode)
        if (f.is_dir() and tryb != 0o700) or (f.is_file() and tryb not in (0o600, 0o644)):
            zle.append(f"{f.name} {tryb:o}")
    p.dodaj("katalog sekretów 0700, pliki 0600 lub 0644", "SR-08", not zle,
            ", ".join(zle) or f"{len(wszystkie)} plików i katalogów")


def baza(p: Przeglad) -> None:
    p.sekcja("Baza danych")

    def role():
        w = wartosc("db-primary", """select string_agg(rolname || ':' || concat_ws('+',
            case when rolsuper then 'super' end, case when rolcreaterole then 'createrole' end,
            case when rolcreatedb then 'createdb' end, case when rolreplication then 'replication' end,
            case when rolbypassrls then 'bypassrls' end,
            (select string_agg(g.rolname, '+') from pg_auth_members m join pg_roles g on g.oid = m.roleid
             where m.member = r.oid)), ' ' order by rolname) from pg_roles r where rolcanlogin""")
        return w == " ".join(ROLE), w
    p.proba("role mają tylko potrzebne atrybuty; superużytkownikiem jest wyłącznie postgres", "SR-03", role)

    def tabele():
        w = json.loads(wartosc("db-primary", """select json_object_agg(relname, coalesce(prawa, '')) from (
            select c.relname, string_agg(p, ',' order by p) filter (where has_table_privilege('app_rw', c.oid, p)) prawa
            from pg_class c join pg_namespace n on n.oid = c.relnamespace, unnest(array['SELECT', 'INSERT', 'UPDATE',
            'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER', 'MAINTAIN']) p
            where n.nspname = 'public' and c.relkind in ('r', 'p') group by 1) t""", "orders"))
        rozne = {t: v for t, v in w.items() if UPRAWNIENIA_APP_RW.get(t) != v}
        return not rozne and set(w) == set(UPRAWNIENIA_APP_RW), \
            f"{len(w)} tabel; api_keys tylko SELECT, seed_info bez dostępu" if not rozne else json.dumps(rozne)
    p.proba("app_rw: SELECT, INSERT, UPDATE i nic więcej", "SR-03", tabele)

    proby = {"DELETE": "delete from orders where id = -1", "TRUNCATE": "truncate orders cascade",
             "DROP": "drop table orders", "CREATE": "create table t_przeglad (i int)",
             "zmiana kluczy API": "update api_keys set revoked_at = null where false"}
    dozwolone = [n for n, q in proby.items() if not odmowa("db-primary", "app_rw", q)]
    kod, _ = https("DELETE", "/api/v1/orders/1", key=secret("api_key_loadgen"))
    p.dodaj("app_rw nie usunie danych ani nie zmieni schematu; DELETE w API → 405 (FUN-03)", "FR-01, SR-03, T-10",
            not dozwolone and kod == 405, "odmowa: " + ", ".join(proby) + f"; API {kod}" if not dozwolone
            else "dozwolone: " + ", ".join(dozwolone))
    czytaja = [r for r in ("monitoring", "dr_operator", "replicator")
               if not odmowa("db-primary", r, "select count(*) from orders")]
    p.dodaj("monitoring, dr_operator i replicator nie czytają zamówień", "SR-03", not czytaja,
            ", ".join(czytaja) or "SELECT na orders: odmowa dla wszystkich trzech ról")

    def promote():
        w = wartosc("db-primary", """select string_agg(r, ',' order by r)
            from unnest(array['app_rw', 'dr_operator', 'monitoring', 'replicator']) r
            where has_function_privilege(r, 'pg_promote(boolean, integer)', 'execute')""")
        return w == "dr_operator", f"EXECUTE na pg_promote: {w}"
    p.proba("promocję repliki może wykonać tylko dr_operator", "SR-03, SR-11", promote)

    for b in ("db-primary", "db-replica"):
        def hba(b=b):
            w = json.loads(wartosc(b, """select json_agg(json_build_array(type, database[1], user_name[1], address,
                netmask, auth_method, error)) from pg_hba_file_rules"""))
            zle = [r for r in w if r[6] or (r[0] == "local" and (r[2], r[5]) != ("postgres", "peer"))
                   or (r[0] != "local" and (r[0], r[5]) != ("hostssl", "scram-sha-256"))]
            return not zle, f"{len(w)} reguł; sieć: hostssl + SCRAM, superużytkownik tylko przez gniazdo" if not zle \
                else str(zle)
        p.proba(f"{b}: pg_hba wpuszcza z sieci wyłącznie przez TLS i SCRAM", "SR-01, SR-02", hba)

    def ustawienia():
        oczek = {"ssl": "on", "ssl_min_protocol_version": "TLSv1.2", "password_encryption": "scram-sha-256",
                 "data_checksums": "on", "archive_mode": "on", "archive_timeout": "1min", "wal_level": "replica",
                 "max_slot_wal_keep_size": "2GB", "log_connections": "on", "log_disconnections": "on",
                 "log_statement": "mod"}
        zle = []
        for b in ("db-primary", "db-replica"):
            for k, v in oczek.items():
                w = wartosc(b, f"show {k}")
                if w != v and not (k == "log_connections" and w in ("receipt, authentication, authorization", "on")):
                    zle.append(f"{b} {k}={w}")
        return not zle, f"{len(oczek)} ustawień na obu bazach" if not zle else ", ".join(zle)
    p.proba("TLS, sumy kontrolne stron, archiwizacja i log zmian ustawione jak w dokumentach 05 i 06",
            "SR-01, SR-07, SR-10", ustawienia)

    def skroty():
        w = wartosc("db-primary", """select count(*) filter (where rolpassword like 'SCRAM-SHA-256$%')
            || '/' || count(*) from pg_authid where rolcanlogin""")
        a, b = w.split("/")
        return a == b, f"{w} haseł jako SCRAM-SHA-256"
    p.proba("hasła ról przechowywane jako SCRAM-SHA-256", "SR-02", skroty)

    def slad():
        znak = f"przeglad-{rnd.token_hex(6)}"
        wartosc("db-primary", f"begin; update orders set status = status where id = -1 /* {znak} */; rollback",
                "orders")
        r = compose("logs", "--no-log-prefix", "--since", "1m", "db-primary", check=False)
        linie = [ln for ln in (r.stdout + r.stderr).splitlines() if znak in ln]
        return bool(linie), "UPDATE widoczny w logu z czasem, rolą i bazą" if linie else "brak wpisu"
    p.proba("zmiana danych zostawia ślad w logu bazy", "SR-10, T-10, T-12", slad)


def magazyn(p: Przeglad) -> None:
    p.sekcja("Magazyn kopii")

    def bucket():
        r = run([str(ROOT / "storage" / "create-bucket.sh"), "--sprawdz"], check=False, timeout=180)
        return r.returncode == 0, (r.stdout + r.stderr).strip().splitlines()[-1][:200]
    p.proba("bucket: wersjonowanie i Object Lock GOVERNANCE 7 dni", "SR-05, T-03", bucket)

    def tozsamosci():
        plik = json.loads((SECRETS / "s3_identities.json").read_text())
        ids = {i["name"]: set(i["actions"]) for i in plik["identities"]}
        b = "feniks-pgbackrest"
        zapis = {f"Read:{b}", f"Write:{b}", f"List:{b}"}
        zgodne = (set(ids) == {"breakglass", "pgbr-writer-edge", "pgbr-writer-dr", "pgbr-reader"}
                  and [n for n, a in ids.items() if "Admin" in a] == ["breakglass"]
                  and ids["pgbr-writer-edge"] == ids["pgbr-writer-dr"] == zapis
                  and ids["pgbr-reader"] == {f"Read:{b}", f"List:{b}"})
        return zgodne, "4 tożsamości; Admin tylko break-glass, klucze pgBackRest ograniczone do bucketu"
    p.proba("osobne klucze zapisu, odczytu i break-glass", "SR-04", tozsamosci)

    def kopie():
        s = json.loads(compose("exec", "-T", "-u", "postgres", "backup-scheduler", "pgbackrest", "--stanza=feniks",
                               "--output=json", "info").stdout)[0]
        b = s["backup"]
        wiek = (dt.datetime.now(dt.UTC).timestamp() - b[-1]["timestamp"]["stop"]) / 3600
        return s["status"]["code"] == 0 and s["cipher"] == "aes-256-cbc" and wiek < 25, \
            f"{len(b)} kopii, szyfr {s['cipher']}, ostatnia {b[-1]['label']} sprzed {wiek:.1f} h"
    p.proba("repozytorium kopii sprawne i szyfrowane", "SR-06, SR-07, FR-04", kopie)

    def grpc():
        # Port gRPC bramy S3 (18333) jest osiągalny w sieciach magazynu, bo SeaweedFS 4.54 nie pozwala go
        # wyłączyć. Wywołania administracyjne mają być odrzucane (dokument 05, rozdział 5; ADR-013).
        # Kontrola metody: to samo wywołanie z loopbacku magazynu przechodzi, więc odmowa nie bierze się z sondy.
        siec = grpc_kody("object-storage:18333", f"{PROJECT}_net-dr-vault", GRPC_METODY)
        lokalnie = grpc_kody("127.0.0.1:18333", f"container:{PROJECT}-object-storage-1", GRPC_METODY[:1])
        wpuszczone = [m for m in GRPC_METODY if siec.get(m) not in ("7", "16")]
        return not wpuszczone and lokalnie == {GRPC_METODY[0]: "0"}, \
            f"{len(siec)} metod bez uprawnień → odmowa (16), z loopbacku działa" if not wpuszczone \
            else f"sieć: {siec}, loopback: {lokalnie}"
    p.proba("port gRPC bramy S3 odrzuca wywołania administracyjne z sieci", "SR-05, T-22", grpc)

    znak = f"przeglad-{rnd.token_hex(6)}"
    w_sieci("net-dr-vault", "openssl s_client -quiet -connect object-storage:8333 -servername object-storage "
            f"2>/dev/null <<< $'GET /feniks-pgbackrest/{znak} HTTP/1.0\\r\\n\\r'")
    r = compose("logs", "--no-log-prefix", "--since", "1m", "object-storage", check=False)
    p.dodaj("magazyn zapisuje w logu każdy dostęp do S3", "SR-10", znak in r.stdout + r.stderr,
            "żądanie odrzucone z kodem 403 nie zostawia śladu: SeaweedFS 4.54 wysyła log dostępu tylko do Fluentd "
            "(-s3.auditLogConfig); operacje na kopiach zapisuje pgBackRest", odstepstwo=True)


GRPC_METODY = [f"/messaging_pb.SeaweedS3IamCache/{m}" for m in
               ("ListPolicies", "GetPolicy", "PutPolicy", "DeletePolicy", "PutIdentity", "RemoveIdentity")]
GRPC_METODY.append("/s3_lifecycle_pb.SeaweedS3LifecycleInternal/LifecycleDelete")
# Pusta wiadomość gRPC (5 bajtów zerowych) przez HTTP/2 bez TLS; obraz Grafany ma curl z obsługą HTTP/2.
GRPC_SONDA = r"""printf '\000\000\000\000\000' > /tmp/m
for m in $METODY; do
  s=$(curl -s -m 5 --http2-prior-knowledge -o /dev/null -D - -X POST -H 'content-type: application/grpc' \
      -H 'te: trailers' --data-binary @/tmp/m "http://$CEL$m" | tr -d '\r' | sed -n 's/^grpc-status: //p')
  echo "$m=$s"
done"""


def grpc_kody(cel: str, siec: str, metody: list[str]) -> dict[str, str]:
    obraz = json.loads(compose("config", "--format", "json").stdout)["services"]["grafana"]["image"]
    r = run(["docker", "run", "--rm", "--network", siec, "-e", f"CEL={cel}", "-e", f"METODY={' '.join(metody)}",
             "--entrypoint", "sh", obraz, "-c", GRPC_SONDA], check=False, timeout=90)
    return dict(ln.split("=", 1) for ln in r.stdout.splitlines() if "=" in ln)


# Serwer i klient TLS 1.1 w jednym kontenerze — dowód, że klient testowy umie zestawić starą wersję
KONTROLA_TLS11 = """cd /tmp
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout k -out c -subj /CN=t -days 1 2>/dev/null
openssl s_server -accept 4433 -cert c -key k -tls1_1 -cipher 'ALL:@SECLEVEL=0' -quiet >/dev/null 2>&1 &
sleep 1
openssl s_client -connect 127.0.0.1:4433 -tls1_1 -cipher 'ALL:@SECLEVEL=0' </dev/null 2>&1 \
  | grep -o 'Cipher is [^ ]*' | head -1"""


def tls(p: Przeglad) -> None:
    p.sekcja("Certyfikaty i TLS")

    def certyfikaty():
        zle, dni = [], []
        for crt in sorted((SECRETS / "pki").glob("*.crt")):
            t = run(["openssl", "x509", "-noout", "-text", "-in", str(crt)]).stdout
            daty = dict(re.findall(r"Not (Before|After) ?: (.+)", t))
            od, do = (dt.datetime.strptime(re.sub(r"\s+", " ", daty[k]), "%b %d %H:%M:%S %Y GMT").replace(tzinfo=dt.UTC)
                      for k in ("Before", "After"))
            ca = crt.name == "ca.crt"
            zostalo = (do - dt.datetime.now(dt.UTC)).days
            dni.append(zostalo) if not ca else None
            podpis = run(["openssl", "verify", "-CAfile", str(SECRETS / "pki/ca.crt"), str(crt)], check=False)
            if (podpis.returncode or (do - od).days > (365 if ca else 90) or zostalo < DNI_DO_WYGASNIECIA
                    or not re.search(r"prime256v1|P-256", t) or ("CA:TRUE" in t) != ca):
                zle.append(f"{crt.name} (zostało {zostalo} dni)")
        return not zle, f"{len(dni)} certyfikatów usług z lokalnego CA, P-256, ≤ 90 dni, najkrótszy ważny " \
                        f"jeszcze {min(dni)} dni" if not zle else ", ".join(zle)
    p.proba("certyfikaty usług: lokalne CA, P-256, ważność do 90 dni", "SR-01", certyfikaty)

    klient = ("openssl s_client -connect {a} {x} -{v} -cipher 'ALL:@SECLEVEL=0' -CAfile /ca.crt -verify_return_error "
              "-verify_hostname {h} </dev/null 2>&1 | grep -o 'Cipher is [^ ]*' | head -1")
    cele = [("gateway", "net-client", "gateway:443", ""), ("app-primary", "net-edge-dmz", "app-primary:8443", ""),
            ("app-standby", "net-dr-front", "app-standby:8443", ""),
            ("object-storage", "net-dr-vault", "object-storage:8333", ""),
            ("db-primary", "net-edge-data", "db-primary:5432", "-starttls postgres"),
            ("db-replica", "net-dr-data", "db-replica:5432", "-starttls postgres")]

    def wersje():
        zle, opis = [], []
        # kontrola metody: ten sam klient dogaduje się TLS 1.1 z serwerem, który na to pozwala
        kontrola = w_sieci("net-client", KONTROLA_TLS11)
        if "Cipher is" not in kontrola or "(NONE)" in kontrola:
            return False, "klient testowy nie obsługuje TLS 1.1 — wynik byłby niewiarygodny"
        for nazwa, siec, adres, extra in cele:
            polecenie = "; ".join(f"echo {v} $({klient.format(a=adres, x=extra, v=v, h=nazwa)})"
                                  for v in ("tls1_1", "tls1_2", "tls1_3"))
            wynik = w_sieci(siec, polecenie, f"{SECRETS}/pki/ca.crt:/ca.crt:ro")
            w = dict(re.findall(r"^(tls1_\d) Cipher is (\S+)", wynik, re.M))
            ma = {v for v in ("tls1_1", "tls1_2", "tls1_3") if w.get(v, "(NONE)") != "(NONE)"}
            opis.append(nazwa)
            if "tls1_1" in ma or "tls1_2" not in ma:
                zle.append(f"{nazwa}: {sorted(ma)}")
        return not zle, "; ".join(zle) or f"TLS 1.2+ z weryfikacją nazwy, TLS 1.1 odrzucone: {', '.join(opis)}"
    p.proba("serwery przyjmują TLS 1.2 i nowszy, starszy odrzucają", "SR-01, T-04", wersje)


def prometheus(sciezka: str) -> dict:
    r = compose("exec", "-T", "prometheus", "wget", "-qO-", f"http://localhost:9090/api/v1/{sciezka}")
    return json.loads(r.stdout)["data"]


def zapytanie(promql: str) -> list[dict]:
    return prometheus("query?query=" + urllib.parse.quote(promql))["result"]


def brama_i_monitoring(p: Przeglad, cs: dict[str, dict]) -> None:
    p.sekcja("Brama i monitoring")

    def metryki_bramy():
        w = w_sieci("net-client", "exec 3<>/dev/tcp/gateway/8404; printf 'GET /metrics HTTP/1.0\\r\\n\\r\\n' >&3; "
                                  "timeout 3 head -1 <&3")
        return " 403" in w, w.strip()[:80]
    p.proba("metryki bramy niedostępne z sieci klienta", "SR-09, T-14", metryki_bramy)

    def grafana():
        # Bez próby logowania admin/admin: Grafana blokuje konto na 5 min po 5 nieudanych logowaniach. Skoro
        # działa hasło wygenerowane przez init-secrets.sh, domyślne działać nie może.
        haslo = secret("grafana_admin_password")
        anonim = http("http://127.0.0.1:3000/api/search")[0]
        kod, tresc = http("http://127.0.0.1:3000/api/users", "admin", haslo)
        konta = [u["login"] for u in json.loads(tresc or "[]")]
        return anonim == 401 and kod == 200 and len(haslo) >= 32 and konta == ["admin"], \
            f"anonimowo {anonim}, hasło wygenerowane {kod}, konta: {', '.join(konta) or 'nie odczytano'}"
    p.proba("Grafana: bez dostępu anonimowego i bez hasła domyślnego", "SR-02, T-14", grafana)

    def reguly():
        rs = [x for g in prometheus("rules")["groups"] for x in g["rules"]]
        ids = {x["labels"].get("alert_id") for x in rs}
        chore = [x["name"] for x in rs if x["health"] != "ok"]
        return ids >= ALERTY and not chore, f"{len(rs)} reguł: {', '.join(sorted(i for i in ids if i))}" if not chore \
            else "błędy: " + ", ".join(chore)
    p.proba("reguły alertów Must wczytane i bez błędów", "FR-09, NFR-05", reguly)

    def cele():
        # metryka `up` obejmuje też cele, które zbiera Alloy w ośrodkach — strona /targets Prometheusa ich nie widzi
        ts = [(s["metric"], s["value"][1] == "1") for s in zapytanie("up")]
        nie = sorted({f"{m['job']} ({m.get('site', 'mgmt')})" for m, dziala in ts
                      if not dziala and not (m["job"] in ("ai-predictor", "rpo-probe") and m["job"] not in cs)})
        return bool(ts) and not nie, f"{len(ts)} celów" + ("" if not nie else ", nie działają: " + ", ".join(nie))
    p.proba("Prometheus zbiera metryki ze wszystkich działających usług", "FR-08", cele)
    # opóźnienie liczy replika: ten sam eksporter w Edge zawsze podaje 0, więc bez site="dr" kontrola nic nie mówi
    d1 = {"aktywny ośrodek": "haproxy_server_status",
          "opóźnienie replikacji": 'pg_replication_lag_seconds{site="dr"}',
          "wiek kopii": "feniks_backup_last_success_timestamp_seconds",
          "wynik testu odtworzenia": "feniks_restore_test_success", "ryzyko AI": "feniks_failure_risk"}
    brak = [opis for opis, m in d1.items() if not zapytanie(m)]
    na_zadanie = {"wynik testu odtworzenia"} | ({"ryzyko AI"} if "ai-predictor" not in cs else set())
    p.dodaj("dashboard D1 ma dane dla pięciu elementów z FR-08", "FR-08", not brak,
            ", ".join(d1) if not brak else f"bez danych: {', '.join(brak)} — uruchom make verify i profil ai",
            odstepstwo=set(brak) <= na_zadanie)
    p.dodaj("telemetria przez TLS i z uwierzytelnieniem", "SR-01 (Could)", False,
            "Alloy → Prometheus zwykłym HTTP, tylko w wewnętrznej sieci net-mgmt", odstepstwo=True)
    p.dodaj("logi w centralnym magazynie", "SR-10 (Should, US-65)", "loki" in cs,
            "logi w Dockerze (3 × 10 MB na usługę), eksport do evidence/ w testach DR", odstepstwo=True)


def audyt(p: Przeglad) -> None:
    p.sekcja("Ślad audytu i dane")
    pola = {"czas", "procedura", "krok", "wynik", "operator"}
    dzienniki = sorted((ROOT / "evidence").glob("**/timeline.jsonl"))
    z_repo = set(run(["git", "ls-files", "-z", "evidence"], check=False).stdout.split("\0"))
    nowe = [d for d in dzienniki if d.relative_to(ROOT).as_posix() not in z_repo]
    zdarzenia, zle = 0, []
    for d in dzienniki:
        for ln in d.read_text().splitlines():
            zdarzenia += 1
            if not pola <= set(json.loads(ln)):
                zle.append(str(d.parent.relative_to(ROOT)))
    p.dodaj("procedury DR zapisują kto, kiedy, co i z jakim wynikiem", "SR-10, T-12", bool(dzienniki) and not zle,
            f"{len(dzienniki)} dzienników, {zdarzenia} zdarzeń; {len(nowe)} z tego środowiska, reszta z repozytorium"
            if not zle else ", ".join(sorted(set(zle))))

    def zlota():
        r = run([sys.executable, str(ROOT / "scripts" / "seed.py"), "--verify"], check=False, timeout=600)
        linie = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.strip()]
        return r.returncode == 0, linie[-1][:160] if linie else ""
    p.proba("dane w bazie pochodzą z generatora (złota suma kontrolna)", "NFR-09", zlota)

    def osobowe():
        w = wartosc("db-primary", """select string_agg(table_name || '.' || column_name, ', ')
            from information_schema.columns where table_schema = 'public'
            and column_name ~* '(mail|phone|tel|pesel|nip|adres|address|surname|nazwisko)'""", "orders")
        return w == "", "brak kolumn z danymi kontaktowymi; klienci to firmy z generatora" if not w else w
    p.proba("schemat nie przechowuje danych osobowych", "NFR-09", osobowe)


def kompletnosc(p: Przeglad, cs: dict[str, dict]) -> None:
    p.sekcja("Kompletność środowiska")
    oczekiwane = set(compose("config", "--services").stdout.split())
    zle = sorted(f"{n}: zatrzymana" for n in oczekiwane - set(cs))
    zle += sorted(f"{n}: unhealthy" for n, c in cs.items()
                  if (c["State"].get("Health") or {}).get("Status") == "unhealthy")
    p.dodaj("działają wszystkie usługi włączonych profili", "FR-08, NFR-07", bool(oczekiwane) and not zle,
            ", ".join(zle) or f"{len(oczekiwane)} usług, profile {os.environ['COMPOSE_PROFILES']}")


def zapisz(p: Przeglad, out: Path) -> dict:
    licz = {w: sum(r["wynik"] == w for r in p.wyniki) for w in ("zgodne", "odstępstwo", "NIEZGODNE")}
    commit = run(["git", "rev-parse", "HEAD"], check=False).stdout.strip() or None
    res = {"przeglad": "US-33", "czas": iso(), "commit": commit, "podsumowanie": licz, "wyniki": p.wyniki}
    (out / "wyniki.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
    md = ["# Przegląd konfiguracji (US-33)", "",
          f"Wykonano {res['czas']} na działającym środowisku, commit `{commit}`: {licz['zgodne']} zgodnych, "
          f"{licz['odstępstwo']} znanych odstępstw, {licz['NIEZGODNE']} niezgodnych. Skrypt: "
          "`scripts/config_review.py` (`make audit`); omówienie: `docs/15-przeglad-konfiguracji.md`.", ""]
    for obszar in dict.fromkeys(r["obszar"] for r in p.wyniki):
        md += [f"## {obszar}", "", "| ID | Kontrola | Wymaganie | Wynik | Szczegóły |", "|---|---|---|---|---|"]
        md += [f"| {r['id']} | {r['kontrola']} | {r['wymaganie']} | {r['wynik']} | {r['szczegoly'].replace('|', '/')} |"
               for r in p.wyniki if r["obszar"] == obszar]
        md.append("")
    (out / "przeglad.md").write_text("\n".join(md))
    write_sha256sums(out)
    return licz


def main() -> int:
    ap = argparse.ArgumentParser(description="Przegląd konfiguracji działającego środowiska (US-33)")
    ap.add_argument("--out", type=Path, help="katalog dowodów (domyślnie evidence/US-33/<czas>)")
    args = ap.parse_args()
    os.environ.setdefault("COMPOSE_PROFILES", "core,monitoring")
    cs = kontenery()
    p = Przeglad()
    p.obszar_kontroli(obrazy, cs)
    p.obszar_kontroli(kontenery_kontrole, cs)
    p.obszar_kontroli(sekrety, cs)
    p.obszar_kontroli(baza)
    p.obszar_kontroli(magazyn)
    p.obszar_kontroli(tls)
    p.obszar_kontroli(brama_i_monitoring, cs)
    p.obszar_kontroli(audyt)
    p.obszar_kontroli(kompletnosc, cs)
    out = args.out or evidence_dir("US-33")
    out.mkdir(parents=True, exist_ok=True)
    licz = zapisz(p, out)
    print(f"\nWYNIK przeglądu: {licz['zgodne']} zgodnych, {licz['odstępstwo']} odstępstw, "
          f"{licz['NIEZGODNE']} NIEZGODNYCH — {out}")
    return 1 if licz["NIEZGODNE"] else 0


if __name__ == "__main__":
    sys.exit(main())
