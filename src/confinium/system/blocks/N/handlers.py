"""N（通知）區塊操作與事件訂閱 handler。"""

from __future__ import annotations

from typing import Any

from . import logic
from .models import ListNotificationsRequest, ListNotificationsResponse


def handle_list_notifications(payload: dict[str, Any]) -> dict[str, Any]:
    req = ListNotificationsRequest.model_validate(payload)
    items = logic.list_notifications(req.ctx.user.user_id)
    return ListNotificationsResponse(notifications=items).model_dump(mode="json")


def handle_order_created(payload: dict[str, Any]) -> None:
    logic.on_order_created(payload)


def handle_order_paid(payload: dict[str, Any]) -> None:
    logic.on_order_paid(payload)


HANDLERS = {
    "n.list_notifications": handle_list_notifications,
}

EVENT_HANDLERS = {
    "o.order_created": handle_order_created,
    "o.order_paid": handle_order_paid,
}

OP_SCHEMAS = {
    "n.list_notifications": (ListNotificationsRequest, ListNotificationsResponse),
}

EVENT_SCHEMAS: dict[str, Any] = {}
