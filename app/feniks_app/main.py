"""Punkt wejścia: `uvicorn feniks_app.main:app`."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from psycopg.errors import ReadOnlySqlTransaction

from . import __version__
from .config import Settings, load_settings
from .db import make_pool
from .health import read_only_handler
from .health import router as health_router
from .heartbeat import router as heartbeat_router
from .metrics import MetricsMiddleware
from .orders import router as orders_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pool = make_pool(settings)
        await pool.open(wait=False)  # nie blokuj startu, gdy baza jest niedostępna
        app.state.pool = pool
        try:
            yield
        finally:
            await pool.close()

    app = FastAPI(
        title="FENIKS — usługa zamówień ACME",
        version=__version__,
        description=(
            "System zamówień fikcyjnej hurtowni ACME. Zamówień nie usuwamy — anulowanie to "
            "zmiana statusu. Kwoty zwracane są jako łańcuchy znaków (dokładność dziesiętna)."
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    # Zapis na replice przed promocją lub na bazie tylko do odczytu → 503 jak /health/ready, nie 500.
    app.add_exception_handler(ReadOnlySqlTransaction, read_only_handler)
    app.add_middleware(MetricsMiddleware)
    app.include_router(health_router)
    app.include_router(orders_router)
    app.include_router(heartbeat_router)
    return app


def app_factory() -> FastAPI:
    """Fabryka dla uvicorn: `uvicorn --factory feniks_app.main:app_factory`."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    return create_app()
