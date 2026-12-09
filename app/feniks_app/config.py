"""Konfiguracja z zmiennych środowiskowych; hasło bazy z pliku (Docker secrets)."""
from __future__ import annotations

import os
from dataclasses import dataclass


def _password() -> str:
    path = os.environ.get("FENIKS_DB_PASSWORD_FILE")
    if path:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    return os.environ.get("FENIKS_DB_PASSWORD", "")


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    db_sslmode: str
    db_sslrootcert: str | None
    pool_min: int
    pool_max: int
    ready_timeout_s: float
    site: str

    def conninfo_kwargs(self) -> dict:
        kw = {
            "host": self.db_host,
            "port": self.db_port,
            "dbname": self.db_name,
            "user": self.db_user,
            "password": self.db_password,
            "sslmode": self.db_sslmode,
            "connect_timeout": 3,
            "application_name": f"feniks-app-{self.site}",
        }
        if self.db_sslrootcert:
            kw["sslrootcert"] = self.db_sslrootcert
        return kw


def load_settings() -> Settings:
    env = os.environ.get
    return Settings(
        db_host=env("FENIKS_DB_HOST", "localhost"),
        db_port=int(env("FENIKS_DB_PORT", "5432")),
        db_name=env("FENIKS_DB_NAME", "orders"),
        db_user=env("FENIKS_DB_USER", "app_rw"),
        db_password=_password(),
        # Domyślnie najostrzejszy tryb (SR-01); luzowanie tylko jawnie, w testach.
        db_sslmode=env("FENIKS_DB_SSLMODE", "verify-full"),
        db_sslrootcert=env("FENIKS_DB_SSLROOTCERT") or None,
        pool_min=int(env("FENIKS_DB_POOL_MIN", "1")),
        pool_max=int(env("FENIKS_DB_POOL_MAX", "10")),
        ready_timeout_s=float(env("FENIKS_READY_TIMEOUT", "1.5")),
        site=env("FENIKS_SITE", "edge"),
    )
