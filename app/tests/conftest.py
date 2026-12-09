"""Testy na prawdziwym PostgreSQL: tymczasowy klaster główny i replika (hot standby).

Wymaga binariów PostgreSQL (domyślnie /usr/lib/postgresql/*/bin; zmienna FENIKS_TEST_PG_BIN).
Klaster powstaje w katalogu tymczasowym i jest usuwany po testach. Gdy binariów brak,
testy są pomijane (a nie zaliczane po cichu — pytest pokaże „skipped”).
"""
from __future__ import annotations

import glob
import os
import pwd
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from feniks_app.config import Settings
from feniks_app.main import create_app

SCHEMA = Path(__file__).resolve().parents[2] / "db" / "init" / "20-schema.sql"
PRIMARY_PORT, STANDBY_PORT = 55432, 55433
APP_PASSWORD = "test-app-rw-password"

# Odpowiednik db/init/10-roles.sql z dokumentu 05 (rozdział 4) — role tworzy je Security/DevOps.
ROLES_SQL = f"""
CREATE ROLE app_rw LOGIN PASSWORD '{APP_PASSWORD}';
GRANT CONNECT ON DATABASE orders TO app_rw;
GRANT USAGE ON SCHEMA public TO app_rw;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO app_rw;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO app_rw;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE ON TABLES TO app_rw;
"""

SEED_SQL = """
INSERT INTO customers (name) VALUES ('Sklep Alfa'), ('Sklep Beta');
INSERT INTO products (sku, name, unit_price, active) VALUES
  ('KAW-001', 'Kawa ziarnista 1 kg', 49.90, true),
  ('HER-002', 'Herbata czarna 100 szt.', 12.50, true),
  ('OLD-999', 'Produkt wycofany', 1.00, false);
"""


def _find_bin() -> Path | None:
    candidates = [os.environ.get("FENIKS_TEST_PG_BIN", "")] + sorted(
        glob.glob("/usr/lib/postgresql/*/bin"), reverse=True
    )
    for c in candidates:
        if c and (Path(c) / "initdb").exists():
            return Path(c)
    return None


class PgCluster:
    def __init__(self, bin_dir: Path, root: Path) -> None:
        self.bin, self.root = bin_dir, root
        self.sock = root / "sock"
        self.sock.mkdir()
        self._chown(self.sock)

    @staticmethod
    def _chown(path: Path) -> None:
        if os.geteuid() == 0:
            u = pwd.getpwnam("postgres")
            for p in [path, *path.rglob("*")]:
                os.chown(p, u.pw_uid, u.pw_gid)

    def run(self, *cmd: str, check: bool = True) -> subprocess.CompletedProcess:
        prefix = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []
        r = subprocess.run([*prefix, *cmd], capture_output=True, text=True, cwd="/tmp", check=False)
        if check and r.returncode:
            raise RuntimeError(f"{' '.join(cmd)} -> {r.returncode}\n{r.stdout}\n{r.stderr}")
        return r

    def psql(self, port: int, sql: str, db: str = "postgres") -> str:
        # -U postgres: bez tej opcji psql łączy się jako użytkownik systemu (w CI `runner`),
        # a w klastrze z initdb -U postgres takiej roli nie ma.
        r = self.run(
            str(self.bin / "psql"), "-X", "-v", "ON_ERROR_STOP=1", "-h", str(self.sock),
            "-p", str(port), "-U", "postgres", "-d", db, "-tAc", sql,
        )
        return r.stdout.strip()

    def start(self, data: Path, port: int) -> None:
        self.run(
            str(self.bin / "pg_ctl"), "-D", str(data), "-w", "-o",
            f"-p {port} -c fsync=off -c listen_addresses=127.0.0.1 -c unix_socket_directories={self.sock}",
            "-l", str(data.parent / f"{data.name}.log"), "start",
        )


@pytest.fixture(scope="session")
def cluster():
    bin_dir = _find_bin()
    if bin_dir is None:
        pytest.skip("brak binariów PostgreSQL (ustaw FENIKS_TEST_PG_BIN)")
    root = Path(tempfile.mkdtemp(prefix="feniks-pg-"))
    os.chmod(root, 0o755)
    if os.geteuid() == 0:  # logi i gniazda zapisuje użytkownik postgres
        u = pwd.getpwnam("postgres")
        os.chown(root, u.pw_uid, u.pw_gid)
    c = PgCluster(bin_dir, root)
    primary, standby = root / "primary", root / "standby"
    try:
        primary.mkdir()
        c._chown(primary)
        c.run(str(bin_dir / "initdb"), "-D", str(primary), "--auth-local=trust",
              "--auth-host=scram-sha-256", "-U", "postgres", "-E", "UTF8", "--no-sync")
        c.start(primary, PRIMARY_PORT)
        c.psql(PRIMARY_PORT, "CREATE DATABASE orders")
        c.psql(PRIMARY_PORT, SCHEMA.read_text(), db="orders")
        c.psql(PRIMARY_PORT, ROLES_SQL, db="orders")  # po schemacie: GRANT ... ON ALL TABLES
        c.psql(PRIMARY_PORT, SEED_SQL, db="orders")
        # Replika strumieniowa — do testu „baza w trybie odtwarzania”.
        standby.mkdir()
        c._chown(standby)
        c.run(str(bin_dir / "pg_basebackup"), "-D", str(standby), "-h", str(c.sock),
              "-p", str(PRIMARY_PORT), "-U", "postgres", "-R", "-X", "stream", "--no-sync", "--checkpoint=fast")
        os.chmod(standby, 0o700)
        c.start(standby, STANDBY_PORT)
        for _ in range(50):  # czekaj aż replika przyjmie połączenia w trybie odtwarzania
            if c.psql(STANDBY_PORT, "SELECT pg_is_in_recovery()") == "t":
                break
            time.sleep(0.2)
        yield c
    finally:
        for d in (standby, primary):
            if d.exists():
                c.run(str(bin_dir / "pg_ctl"), "-D", str(d), "-m", "immediate", "stop", check=False)
        shutil.rmtree(root, ignore_errors=True)


def make_settings(port: int, **over) -> Settings:
    base = dict(
        db_host="127.0.0.1", db_port=port, db_name="orders", db_user="app_rw",
        db_password=APP_PASSWORD, db_sslmode="disable",  # TLS weryfikuje test integracyjny w Compose
        db_sslrootcert=None, pool_min=1, pool_max=5, ready_timeout_s=1.5, site="test",
    )
    base.update(over)
    return Settings(**base)


@pytest.fixture()
def client(cluster):
    with TestClient(create_app(make_settings(PRIMARY_PORT))) as c:
        yield c


@pytest.fixture()
def standby_client(cluster):
    with TestClient(create_app(make_settings(STANDBY_PORT))) as c:
        yield c


@pytest.fixture()
def dead_client():
    """Aplikacja, której baza nie istnieje (port bez nasłuchu)."""
    with TestClient(create_app(make_settings(1, ready_timeout_s=1.0))) as c:
        yield c


@pytest.fixture()
def new_order(client):
    def _make(customer_id: int = 1, items=None):
        items = items or [{"sku": "KAW-001", "quantity": 2}, {"sku": "HER-002", "quantity": 4}]
        r = client.post("/api/v1/orders", json={"customer_id": customer_id, "items": items})
        assert r.status_code == 201, r.text
        return r.json()

    return _make
