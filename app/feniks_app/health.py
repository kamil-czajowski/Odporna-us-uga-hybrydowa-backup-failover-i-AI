"""Endpointy zdrowia (US-11).

* `/health/live`  — proces działa; nie dotyka bazy (restart kontenera nie naprawia bazy).
* `/health/ready` — usługa może przyjmować zapisy: baza odpowiada, nie jest w trybie odtwarzania
  (replika) i transakcje nie są tylko do odczytu. Na tym opiera się przełączanie ruchu przez
  bramę: `app-standby` zgłasza 503, dopóki replika nie zostanie awansowana (dokument 03, rozdz. 7).
  Sprawdzenie nic nie zapisuje, więc nie obciąża bazy ani nie zaśmieca WAL.

Zapis, który mimo to trafi na bazę tylko do odczytu (np. bezpośrednio do `app-standby` przed
promocją), kończy się tym samym 503 i tym samym powodem co `/health/ready` — nie błędem 500.
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from .metrics import REGISTRY

router = APIRouter()


@router.get("/health/live", tags=["health"])
async def live() -> dict:
    return {"status": "live"}


async def _check_writable(request: Request) -> str | None:
    """Zwraca None, gdy baza przyjmuje zapisy, w przeciwnym razie powód niegotowości."""
    async with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT pg_is_in_recovery() AS recovery, "
            "current_setting('transaction_read_only') AS read_only"
        )
        row = await cur.fetchone()
    if row["recovery"]:
        return "baza w trybie odtwarzania (replika)"
    if row["read_only"] == "on":
        return "baza tylko do odczytu"
    return None


async def not_ready_reason(request: Request) -> str | None:
    """Jak `_check_writable`, ale z limitem czasu; błąd połączenia to też powód niegotowości."""
    timeout = request.app.state.settings.ready_timeout_s
    try:
        return await asyncio.wait_for(_check_writable(request), timeout=timeout)
    except TimeoutError:  # od Pythona 3.11 asyncio.TimeoutError to alias wbudowanego TimeoutError
        return "baza nie odpowiada w limicie czasu"
    except Exception:  # noqa: BLE001 — każda awaria połączenia oznacza „niegotowa”
        return "baza niedostępna"


def not_ready(reason: str) -> JSONResponse:
    return JSONResponse({"status": "not_ready", "reason": reason}, status_code=503)


async def read_only_handler(request: Request, exc: Exception) -> JSONResponse:
    """Obsługa psycopg.errors.ReadOnlySqlTransaction (rejestracja w main.py).

    Baza odrzuciła zapis, bo jest repliką w trybie odtwarzania albo działa tylko do odczytu.
    To stan usługi, a nie błąd serwera: 503 z powodem ustalonym tak samo jak w `/health/ready`.
    """
    return not_ready(await not_ready_reason(request) or "baza tylko do odczytu")


@router.get("/health/ready", tags=["health"], responses={503: {"description": "Niegotowa"}})
async def ready(request: Request) -> Response:
    reason = await not_ready_reason(request)
    if reason is not None:
        return not_ready(reason)
    return JSONResponse({"status": "ready"})


@router.get("/metrics", include_in_schema=False)
async def metrics() -> Response:
    # Brama blokuje tę ścieżkę z zewnątrz (dokument 05); Prometheus czyta ją z sieci monitoringu.
    return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)
