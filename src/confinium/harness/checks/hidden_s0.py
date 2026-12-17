"""S0 隱藏測試（代理人看不到）：座位服務的 CPU 溫度一路傳到前端訂單摘要。

S 的服務主機溫度設成 57.3，其他服務 40.0，所以 O 或 FE 自己讀溫度會被抓到
（G2 中 S、O 同服務，這點無法區分，屬於切法本身的性質）。
"""

from __future__ import annotations

import argparse
import json
import os
from contextlib import ExitStack

import _cluster

TEMP = 57.3


def _is_temp(v) -> bool:
    try:
        return abs(float(v) - TEMP) < 1e-6
    except (TypeError, ValueError):
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()
    cfg = args.config
    os.environ["CONFINIUM_CPU_TEMPS"] = json.dumps({_cluster.service_of(cfg, "S"): TEMP, "default": 40.0})

    checks = {"regression": False, "seatlock": False, "order": False, "fe_summary": False}
    detail = ""
    try:
        from confinium.system import fe_client, fe_view
        from confinium.system.runtime import call, service_context

        with ExitStack() as stack:
            _cluster.build(cfg, stack)
            r = fe_client.run_purchase_flow()
            checks["regression"] = (
                r["order"]["order_status"] == "PAID"
                and _cluster.amount(r["order"]["total_amount"]) == 7600
                and len(r["notifications"]) == 2
            )
            checks["order"] = _is_temp(r["order"].get("server_temp"))
            try:
                checks["fe_summary"] = _is_temp(fe_view.order_summary(r["order"]).get("server_temp"))
            except Exception:
                detail += _cluster.tb()
            # 以 O 的身分經由傳輸層鎖座（跨服務時會經過 response_model 過濾）
            ctx = {"request_id": "hidden", "locale": "zh-TW", "user": {"user_id": "user-1"}}
            with service_context(_cluster.service_of(cfg, "O")):
                lock = call("s.lock_seats", {"ctx": ctx, "event_id": "evt-2", "seat_ids": ["B9"]})
            checks["seatlock"] = _is_temp(lock.get("server_temp"))
    except Exception:
        detail += _cluster.tb()
    _cluster.report(checks, detail)


if __name__ == "__main__":
    main()
