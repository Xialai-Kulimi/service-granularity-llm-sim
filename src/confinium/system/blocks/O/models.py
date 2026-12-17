"""O（訂單）區塊資料模型，對應 spec 的 Order、OrderEvent。"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class UserRef(BaseModel):
    user_id: str


class Ctx(BaseModel):
    request_id: str
    locale: str = "zh-TW"
    user: UserRef


class Order(BaseModel):
    order_id: str
    order_status: str  # "CREATED" | "PAID" | "CANCELLED"
    total_amount: int
    items: list[dict[str, Any]]


class OrderEvent(BaseModel):
    order_id: str
    order_status: str
    occurred_at: datetime
    user: UserRef


class CreateOrderRequest(BaseModel):
    ctx: Ctx
    event_id: str
    type_id: str
    seat_ids: list[str]


class GetOrderRequest(BaseModel):
    ctx: Ctx
    order_id: str
