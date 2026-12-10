"""Uwierzytelnianie kluczem API (US-12; dokument 05, rozdział 3; SR-02, zagrożenie T-01).

Klient wysyła klucz w nagłówku `X-API-Key`. Aplikacja liczy skrót SHA-256 klucza i szuka go
w tabeli `api_keys` (db/init/21-api-keys.sql) wśród kluczy nieunieważnionych. W bazie są tylko
skróty; sam klucz nie trafia ani do bazy, ani do logów — log dostępu zawiera nazwę klienta.
Brak klucza, klucz nieznany albo unieważniony → 401 z nagłówkiem `WWW-Authenticate: ApiKey`.
Unieważnienie (`revoked_at`) działa od następnego żądania — aplikacja nie trzyma kluczy w pamięci.

Wyszukiwanie po skrócie nie zdradza czasem odpowiedzi niczego o poprawnych kluczach: baza
porównuje skróty SHA-256, a tych atakujący nie dobierze znak po znaku. Klucze mają 256 bitów
entropii, więc zwykły SHA-256 wystarcza (dokument 05).

Klucza wymaga każdy endpoint `/api/v1/*` przez `require_scope`, które deklaruje też zakres
(`orders:read`, `orders:write`). Zakresy klienta są w `api_keys.scopes`, ale ich wymuszanie
(403) i logowanie odmów to Should — US-60 (ADR-012). `/health/*` i `/metrics` działają bez klucza
(`/metrics` z zewnątrz blokuje brama — dokument 05).
"""
from __future__ import annotations

import hashlib
from collections.abc import Awaitable, Callable

from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import APIKeyHeader

# Schemat w OpenAPI (przycisk „Authorize” w /docs). auto_error=False: odpowiedź 401 budujemy sami.
api_key_header = APIKeyHeader(
    name="X-API-Key",
    scheme_name="ApiKey",
    description="Klucz API klienta; baza przechowuje wyłącznie jego skrót SHA-256.",
    auto_error=False,
)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "ApiKey"})


async def authenticate(request: Request, key: str | None = Security(api_key_header)) -> str:
    """Nazwa klienta dla poprawnego, nieunieważnionego klucza; w przeciwnym razie 401."""
    if not key:
        raise _unauthorized("brak klucza API (nagłówek X-API-Key)")
    digest = hashlib.sha256(key.encode()).hexdigest()
    async with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(
            "SELECT client FROM api_keys WHERE key_sha256 = %s AND revoked_at IS NULL", (digest,)
        )
        row = await cur.fetchone()
    if row is None:
        raise _unauthorized("nieprawidłowy klucz API")
    request.state.api_client = row["client"]  # trafia do logu dostępu (nigdy sam klucz)
    return row["client"]


def require_scope(scope: str) -> Callable[..., Awaitable[None]]:
    """Wymaga klucza API i zapisuje deklarowany zakres do logu dostępu (bez wymuszania — US-60)."""

    async def dependency(request: Request, client: str = Depends(authenticate)) -> None:
        request.state.required_scope = scope  # trafia do logu dostępu

    return dependency
