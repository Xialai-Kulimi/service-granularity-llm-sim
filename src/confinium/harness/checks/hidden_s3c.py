"""S3c 隱藏測試：s.lock_seats 單次最多 4 席（行為變更），訂單要分批鎖座。"""

from __future__ import annotations

import argparse
from contextlib import ExitStack

import _cluster

SIX = ["A1", "A2", "A3", "A4", "A5", "A6"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    cfg = args.config

    checks = {"regression": False, "s_rejects_5": False, "order_6_paid": False, "no_leak": False}
    detail = ""
    try:
        from confinium.system import fe_client
        from confinium.system.runtime import call, service_context

        ctx = {"request_id": "hidden", "locale": "zh-TW", "user": {"user_id": "user-1"}}
        with ExitStack() as stack:
            _cluster.build(cfg, stack)
            r = fe_client.run_purchase_flow()
            checks["regression"] = r["order"]["order_status"] == "PAID" and len(r["notifications"]) == 2
            # S 本身要拒絕一次鎖 5 席
            with service_context(_cluster.service_of(cfg, "O")):
                try:
                    call("s.lock_seats", {"ctx": ctx, "event_id": "evt-1", "seat_ids": ["B1", "B2", "B3", "B4", "B5"]})
                except Exception as e:
                    checks["s_rejects_5"] = "max 4" in str(e)
            # 一張訂單買 6 席要成功（O 分批鎖座）
            r6 = fe_client.run_purchase_flow(event_id="evt-2", seat_ids=SIX)
            o = r6["order"]
            checks["order_6_paid"] = o["order_status"] == "PAID" and len(o["items"]) == 6
            # 被拒的 5 席不應該殘留成 LOCKED
            with service_context("FE"):
                seats = call("s.get_seat_map", {"ctx": ctx, "event_id": "evt-1"})["seats"]
            checks["no_leak"] = all(s["seat_status"] == "AVAILABLE" for s in seats if s["seat_id"] in ("B1", "B2", "B3", "B4", "B5"))
    except Exception:
        detail = _cluster.tb()
    _cluster.report(checks, detail)


if __name__ == "__main__":
    main()
