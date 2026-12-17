"""O（訂單）區塊業務邏輯與記憶體儲存。"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from confinium.system.runtime import call, publish

from .models import Order, OrderEvent, UserRef

_ORDERS: dict[str, Order] = {}
_ORDER_USERS: dict[str, str] = {}


def reset_state() -> None:
    _ORDERS.clear()
    _ORDER_USERS.clear()


def create_order(
    ctx: dict[str, Any],
    event_id: str,
    type_id: str,
    seat_ids: list[str],
) -> Order:
    # 1. 確認會員存在
    profile = call("m.get_profile", {"ctx": ctx})
    user_id = profile["user"]["user_id"]

    # 2. 取得活動與票種單價
    event = call("e.get_event", {"ctx": ctx, "event_id": event_id})
    ticket_type = next(
        (tt for tt in event["ticket_types"] if tt["type_id"] == type_id),
        None,
    )
    if ticket_type is None:
        raise ValueError(f"活動 {event_id} 不存在票種 {type_id}")

    unit_price = int(ticket_type["price"])
    total_amount = unit_price * len(seat_ids)

    # 3. 鎖定座位
    lock = call("s.lock_seats", {"ctx": ctx, "event_id": event_id, "seat_ids": seat_ids})

    order_id = f"ord-{uuid.uuid4().hex[:8]}"
    items = [
        {
            "event_id": event_id,
            "type_id": type_id,
            "seat_id": sid,
            "unit_price": unit_price,
        }
        for sid in seat_ids
    ]
    order = Order(
        order_id=order_id,
        order_status="CREATED",
        total_amount=total_amount,
        items=items,
    )
    _ORDERS[order_id] = order
    _ORDER_USERS[order_id] = user_id

    # 4. 發布訂單建立事件
    created_ev = OrderEvent(
        order_id=order_id,
        order_status="CREATED",
        occurred_at=datetime.now(timezone.utc),
        user=UserRef(user_id=user_id),
    )
    publish("o.order_created", created_ev.model_dump(mode="json"))

    # 5. 扣款；失敗時釋放座位並標記取消
    try:
        call("p.charge", {"ctx": ctx, "order_id": order_id, "amount": total_amount})
    except Exception:
        call(
            "s.release_seats",
            {
                "ctx": ctx,
                "event_id": event_id,
                "lock_id": lock["lock_id"],
                "seat_ids": seat_ids,
            },
        )
        _ORDERS[order_id] = order.model_copy(update={"order_status": "CANCELLED"})
        raise

    return _ORDERS[order_id]


def get_order(order_id: str) -> Order:
    order = _ORDERS.get(order_id)
    if order is None:
        raise ValueError(f"找不到訂單：{order_id}")
    return order


def on_payment_completed(payload: dict[str, Any]) -> None:
    order_id = payload["order_id"]
    payment_status = payload["payment_status"]
    order = _ORDERS.get(order_id)
    if order is None:
        raise ValueError(f"收到付款事件但找不到訂單：{order_id}")

    if payment_status == "PAID":
        _ORDERS[order_id] = order.model_copy(update={"order_status": "PAID"})
        user_id = _ORDER_USERS[order_id]
        paid_ev = OrderEvent(
            order_id=order_id,
            order_status="PAID",
            occurred_at=datetime.now(timezone.utc),
            user=UserRef(user_id=user_id),
        )
        publish("o.order_paid", paid_ev.model_dump(mode="json"))
