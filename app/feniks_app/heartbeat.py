"""Zapisy kontrolne rpo-probe (US-44; dokument 06, rozdział 8).

`POST /api/v1/heartbeat` zapisuje wiersz do tabeli `heartbeats` (db/init/23-heartbeats.sql) i odpowiada
201 dopiero po zatwierdzeniu transakcji — tylko taki zapis sonda liczy jako potwierdzony. Odpowiedź
podaje ośrodek, który przyjął zapis (`site`), więc w logu sondy widać chwilę przełączenia Edge → DR.
Ponowne wysłanie tego samego (`run_id`, `seq`) jest idempotentne: 201 z pierwotnym czasem zatwierdzenia.
Na replice przed promocją zapis kończy się 503 (main.py, health.read_only_handler).
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from .security import require_scope

router = APIRouter(prefix="/api/v1/heartbeat", tags=["heartbeat"])


class HeartbeatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(pattern=r"^[A-Za-z0-9._:-]{1,64}$", examples=["2026-12-12T13-00-00Z"])
    seq: int = Field(ge=1, examples=[1])
    sent_at: datetime


class HeartbeatOut(BaseModel):
    run_id: str
    seq: int
    site: str
    committed_at: datetime


@router.post(
    "",
    status_code=201,
    response_model=HeartbeatOut,
    responses={503: {"description": "Baza tylko do odczytu; treść i powód jak w /health/ready"}},
    dependencies=[Depends(require_scope("probe:write"))],
)
async def heartbeat(body: HeartbeatIn, request: Request) -> HeartbeatOut:
    site = request.app.state.settings.site
    async with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        # ON CONFLICT DO UPDATE bez zmiany wartości zwraca istniejący wiersz (powtórka po timeoucie)
        await cur.execute(
            "INSERT INTO heartbeats (run_id, seq, sent_at, site) VALUES (%s, %s, %s, %s) "
            "ON CONFLICT (run_id, seq) DO UPDATE SET run_id = EXCLUDED.run_id "
            "RETURNING run_id, seq, site, committed_at",
            (body.run_id, body.seq, body.sent_at, site),
        )
        row = await cur.fetchone()
    return HeartbeatOut(**row)
