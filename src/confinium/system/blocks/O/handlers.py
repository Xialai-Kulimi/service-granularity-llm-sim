"""O（訂單）區塊操作與事件訂閱 handler。"""

from __future__ import annotations

from typing import Any

from . import logic
from .models import CreateOrderRequest, GetOrderRequest, Order, OrderEvent


def handle_create_order(payload: dict[str, Any]) -> dict[str, Any]:
    req = CreateOrderRequest.model_validate(payload)
    order = logic.create_order(
        req.ctx.model_dump(mode="json"),
        req.event_id,
        req.type_id,
        req.seat_ids,
    )
    return order.model_dump(mode="json")


def handle_get_order(payload: dict[str, Any]) -> dict[str, Any]:
    req = GetOrderRequest.model_validate(payload)
    return logic.get_order(req.order_id).model_dump(mode="json")


def handle_payment_completed(payload: dict[str, Any]) -> None:
    logic.on_payment_completed(payload)


HANDLERS = {
    "o.create_order": handle_create_order,
    "o.get_order": handle_get_order,
}

EVENT_HANDLERS = {
    "p.payment_completed": handle_payment_completed,
}

OP_SCHEMAS = {
    "o.create_order": (CreateOrderRequest, Order),
    "o.get_order": (GetOrderRequest, Order),
}

EVENT_SCHEMAS = {
    "o.order_created": OrderEvent,
    "o.order_paid": OrderEvent,
}
