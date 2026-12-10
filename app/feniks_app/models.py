"""Modele żądań i odpowiedzi API (źródło specyfikacji OpenAPI)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

SKU_PATTERN = r"^[A-Za-z0-9._-]{1,40}$"


class OrderStatus(str, Enum):
    new = "new"
    confirmed = "confirmed"
    shipped = "shipped"
    cancelled = "cancelled"


# Dozwolone przejścia statusów. `shipped` i `cancelled` są stanami końcowymi.
# Anulowanie jest zmianą statusu — zamówień nie usuwamy (FR-01).
ALLOWED_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.new: frozenset({OrderStatus.confirmed, OrderStatus.cancelled}),
    OrderStatus.confirmed: frozenset({OrderStatus.shipped, OrderStatus.cancelled}),
    OrderStatus.shipped: frozenset(),
    OrderStatus.cancelled: frozenset(),
}


class OrderItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sku: str = Field(pattern=SKU_PATTERN, examples=["KAW-001"])
    quantity: int = Field(ge=1, le=1000, examples=[3])


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    customer_id: int = Field(ge=1, examples=[1])
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)

    @field_validator("items")
    @classmethod
    def _unique_skus(cls, items: list[OrderItemIn]) -> list[OrderItemIn]:
        skus = [i.sku for i in items]
        if len(set(skus)) != len(skus):
            raise ValueError("pozycje zamówienia nie mogą się powtarzać (ten sam sku)")
        return items


class OrderItemOut(BaseModel):
    sku: str
    quantity: int
    unit_price: Decimal


class OrderOut(BaseModel):
    id: int
    customer_id: int
    status: OrderStatus
    total: Decimal
    created_at: datetime
    updated_at: datetime
    items: list[OrderItemOut]


class OrderSummary(BaseModel):
    id: int
    customer_id: int
    status: OrderStatus
    total: Decimal
    created_at: datetime
    updated_at: datetime


class OrderList(BaseModel):
    items: list[OrderSummary]
    next_before_id: int | None = Field(
        default=None,
        description="Kursor: przekaż jako before_id, by pobrać kolejną stronę (starsze zamówienia).",
    )


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: OrderStatus


class Problem(BaseModel):
    detail: str
