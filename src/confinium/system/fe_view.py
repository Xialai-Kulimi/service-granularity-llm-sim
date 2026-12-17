"""前端畫面資料：把後端回傳的資料整理成畫面要顯示的欄位（FE 區塊）。"""

from __future__ import annotations

from typing import Any


def order_summary(order: dict[str, Any]) -> dict[str, Any]:
    """訂單頁顯示的摘要。"""
    return {
        "order_id": order["order_id"],
        "status": order["order_status"],
        "total": order["total_amount"],
        "seat_count": len(order["items"]),
    }
