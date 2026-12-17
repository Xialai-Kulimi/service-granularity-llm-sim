"""前端替身：完整執行一次購票流程（登入 → 列活動 → 看座位 → 下單 → 查訂單 → 查通知）。"""

from __future__ import annotations

import argparse
import json
import uuid
from pathlib import Path
from typing import Any

from confinium.system import fe_view
from confinium.system.runtime import REPO_ROOT, call, configure, service_context
from confinium.theory.scenarios import NAMED


def run_purchase_flow(
    *,
    user_id: str = "user-1",
    password: str = "pass123",
    event_id: str | None = None,
    type_id: str | None = None,
    seat_ids: list[str] | None = None,
) -> dict[str, Any]:
    """模擬前端執行完整購票流程並回傳各步驟結果。"""
    with service_context("FE"):
        # 1. 登入
        token = call("m.login", {"user_id": user_id, "password": password})

        ctx = {
            "request_id": f"req-{uuid.uuid4().hex[:8]}",
            "locale": "zh-TW",
            "user": {"user_id": user_id},
        }

        # 2. 取得會員資料
        profile = call("m.get_profile", {"ctx": ctx})

        # 3. 列出活動並挑選一場
        events_resp = call("e.list_events", {"ctx": ctx})
        events = events_resp["events"]
        target_event_id = event_id or events[0]["event_id"]
        event = call("e.get_event", {"ctx": ctx, "event_id": target_event_id})

        # 4. 查看座位表並挑選可用座位
        seat_map_resp = call("s.get_seat_map", {"ctx": ctx, "event_id": target_event_id})
        seats = seat_map_resp["seats"]
        chosen_seats = seat_ids or [
            s["seat_id"] for s in seats if s["seat_status"] == "AVAILABLE"
        ][:2]
        chosen_type_id = type_id or event["ticket_types"][0]["type_id"]

        # 5. 下單（O 內部會查會員/活動、鎖座、發訂單建立事件、扣款並觸發付款完成事件）
        order = call(
            "o.create_order",
            {
                "ctx": ctx,
                "event_id": target_event_id,
                "type_id": chosen_type_id,
                "seat_ids": chosen_seats,
            },
        )

        # 6. 查詢訂單狀態
        fetched_order = call("o.get_order", {"ctx": ctx, "order_id": order["order_id"]})

        # 7. 查詢通知
        notifications_resp = call("n.list_notifications", {"ctx": ctx})

        return {
            "token": token,
            "profile": profile,
            "events": events,
            "event": event,
            "seats": seats,
            "order": fetched_order,
            "summary": fe_view.order_summary(fetched_order),
            "notifications": notifications_resp["notifications"],
        }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="執行前端購票流程")
    parser.add_argument("--config", required=True, choices=sorted(NAMED))
    parser.add_argument("--ports-file", type=Path, default=None)
    args = parser.parse_args(argv)

    ports_file = args.ports_file or (REPO_ROOT / "runs" / args.config / "ports.json")
    data = json.loads(ports_file.read_text(encoding="utf-8"))
    configure(
        config_name=args.config,
        service_urls=data["urls"],
        default_service="FE",
    )
    result = run_purchase_flow()
    print(json.dumps(result["order"], indent=2, ensure_ascii=False))
    print(f"通知數：{len(result['notifications'])}")


if __name__ == "__main__":
    main()
