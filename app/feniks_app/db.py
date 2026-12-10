"""Pula połączeń z PostgreSQL. Pula otwiera się leniwie, więc aplikacja startuje także wtedy,
gdy baza jest chwilowo niedostępna lub działa jako replika (`/health/ready` zwróci 503)."""
from __future__ import annotations

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from .config import Settings


def make_pool(settings: Settings) -> AsyncConnectionPool:
    return AsyncConnectionPool(
        conninfo="",
        kwargs={**settings.conninfo_kwargs(), "row_factory": dict_row},
        min_size=settings.pool_min,
        max_size=settings.pool_max,
        timeout=5,
        open=False,
    )
