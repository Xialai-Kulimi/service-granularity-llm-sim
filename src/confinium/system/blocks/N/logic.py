"""N（通知）區塊業務邏輯與記憶體儲存。"""

from __future__ import annotations

import uuid
from typing import Any

from confinium.system.runtime import call

from .models import Notification

# user_id -> list[Notification]
_NOTIFICATIONS: dict[str, list[Notification]] = {}


def reset_state() -> None:
    _NOTIFICATIONS.clear()


def list_notifications(user_id: str) -> list[Notification]:
    return list(_NOTIFICATIONS.get(user_id, []))


def on_order_created(payload: dict[str, Any]) -> None:
    user_id = payload["user"]["user_id"]
    order_id = payload["order_id"]
    notif = Notification(
        notification_id=f"ntf-{uuid.uuid4().hex[:8]}",
        message=f"訂單 {order_id} 已建立，等待付款中",
    )
    _NOTIFICATIONS.setdefault(user_id, []).append(notif)


def on_order_paid(payload: dict[str, Any]) -> None:
    user_id = payload["user"]["user_id"]
    order_id = payload["order_id"]
    profile = call(
        "m.get_profile",
        {
            "ctx": {
                "request_id": f"ntf-{uuid.uuid4().hex[:8]}",
                "locale": "zh-TW",
                "user": {"user_id": user_id},
            }
        },
    )
    display_name = profile["display_name"]
    notif = Notification(
        notification_id=f"ntf-{uuid.uuid4().hex[:8]}",
        message=f"{display_name} 您好，訂單 {order_id} 已完成付款",
    )
    _NOTIFICATIONS.setdefault(user_id, []).append(notif)
