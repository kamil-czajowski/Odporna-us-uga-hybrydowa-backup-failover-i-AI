"""API zamówień (US-10): tworzenie, odczyt, lista, zmiana statusu. Brak usuwania."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from .metrics import ORDERS_CREATED
from .models import (
    ALLOWED_TRANSITIONS,
    OrderCreate,
    OrderList,
    OrderOut,
    OrderStatus,
    OrderSummary,
    Problem,
    StatusChange,
)
from .security import require_scope

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])

_ORDER_COLS = "id, customer_id, status, total, created_at, updated_at"
# Zapis na bazie tylko do odczytu (replika przed promocją) — main.py, health.read_only_handler.
_READ_ONLY = {503: {"description": "Baza tylko do odczytu; treść i powód jak w /health/ready"}}


async def _fetch_items(cur, order_id: int) -> list[dict]:
    await cur.execute(
        "SELECT sku, quantity, unit_price FROM order_items WHERE order_id = %s ORDER BY line_no",
        (order_id,),
    )
    return await cur.fetchall()


@router.post(
    "",
    status_code=201,
    response_model=OrderOut,
    responses={422: {"description": "Błędne dane lub nieznany klient/produkt"}, **_READ_ONLY},
    dependencies=[Depends(require_scope("orders:write"))],
)
async def create_order(body: OrderCreate, request: Request, response: Response) -> OrderOut:
    async with request.app.state.pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute("SELECT 1 FROM customers WHERE id = %s", (body.customer_id,))
            if await cur.fetchone() is None:
                raise HTTPException(422, f"nieznany klient: {body.customer_id}")

            skus = [i.sku for i in body.items]
            await cur.execute(
                "SELECT sku, unit_price, active FROM products WHERE sku = ANY(%s)", (skus,)
            )
            products = {r["sku"]: r for r in await cur.fetchall()}
            missing = [s for s in skus if s not in products or not products[s]["active"]]
            if missing:
                raise HTTPException(422, f"nieznany lub nieaktywny produkt: {', '.join(missing)}")

            lines = [(i.sku, i.quantity, products[i.sku]["unit_price"]) for i in body.items]
            total = sum((Decimal(q) * p for _, q, p in lines), Decimal(0))

            # Jedna transakcja: zamówienie i pozycje powstają razem albo wcale.
            await cur.execute(
                f"INSERT INTO orders (customer_id, total) VALUES (%s, %s) RETURNING {_ORDER_COLS}",
                (body.customer_id, total),
            )
            order = await cur.fetchone()
            await cur.executemany(
                "INSERT INTO order_items (order_id, line_no, sku, quantity, unit_price) "
                "VALUES (%s, %s, %s, %s, %s)",
                [(order["id"], n, sku, q, p) for n, (sku, q, p) in enumerate(lines, start=1)],
            )
            items = await _fetch_items(cur, order["id"])
    ORDERS_CREATED.inc()
    response.headers["Location"] = f"/api/v1/orders/{order['id']}"
    return OrderOut(**order, items=items)


@router.get(
    "",
    response_model=OrderList,
    dependencies=[Depends(require_scope("orders:read"))],
)
async def list_orders(
    request: Request,
    status: OrderStatus | None = None,
    customer_id: int | None = Query(default=None, ge=1),
    before_id: int | None = Query(default=None, ge=1, description="Kursor stronicowania"),
    limit: int = Query(default=50, ge=1, le=200),
) -> OrderList:
    where, params = [], []
    if status is not None:
        where.append("status = %s")
        params.append(status.value)
    if customer_id is not None:
        where.append("customer_id = %s")
        params.append(customer_id)
    if before_id is not None:
        where.append("id < %s")
        params.append(before_id)
    sql = f"SELECT {_ORDER_COLS} FROM orders"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT %s"
    params.append(limit + 1)  # +1: sprawdzamy, czy jest następna strona

    async with request.app.state.pool.connection() as conn, conn.cursor() as cur:
        await cur.execute(sql, params)
        rows = await cur.fetchall()
    has_more = len(rows) > limit
    rows = rows[:limit]
    return OrderList(
        items=[OrderSummary(**r) for r in rows],
        next_before_id=rows[-1]["id"] if has_more else None,
    )


@router.get(
    "/{order_id}",
    response_model=OrderOut,
    responses={404: {"model": Problem}},
    dependencies=[Depends(require_scope("orders:read"))],
)
async def get_order(order_id: int, request: Request) -> OrderOut:
    async with request.app.state.pool.connection() as conn:
        async with conn.cursor() as cur:
            await cur.execute(f"SELECT {_ORDER_COLS} FROM orders WHERE id = %s", (order_id,))
            order = await cur.fetchone()
            if order is None:
                raise HTTPException(404, "zamówienie nie istnieje")
            items = await _fetch_items(cur, order_id)
    return OrderOut(**order, items=items)


@router.patch(
    "/{order_id}/status",
    response_model=OrderOut,
    responses={404: {"model": Problem}, 409: {"model": Problem}, **_READ_ONLY},
    dependencies=[Depends(require_scope("orders:write"))],
)
async def change_status(order_id: int, body: StatusChange, request: Request) -> OrderOut:
    target = body.status
    allowed_from = [s.value for s, nxt in ALLOWED_TRANSITIONS.items() if target in nxt]
    async with request.app.state.pool.connection() as conn:
        async with conn.cursor() as cur:
            # Warunek na bieżącym statusie jest częścią UPDATE, więc dwa równoległe żądania
            # nie przeskoczą stanu końcowego (brak wyścigu odczyt–zapis).
            await cur.execute(
                f"UPDATE orders SET status = %s, updated_at = now() "
                f"WHERE id = %s AND status = ANY(%s) RETURNING {_ORDER_COLS}",
                (target.value, order_id, allowed_from),
            )
            order = await cur.fetchone()
            if order is None:
                await cur.execute("SELECT status FROM orders WHERE id = %s", (order_id,))
                current = await cur.fetchone()
                if current is None:
                    raise HTTPException(404, "zamówienie nie istnieje")
                raise HTTPException(
                    409, f"niedozwolone przejście statusu: {current['status']} -> {target.value}"
                )
            items = await _fetch_items(cur, order_id)
    return OrderOut(**order, items=items)
