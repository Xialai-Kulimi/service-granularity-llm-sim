"""S2 隱藏測試：O 推出訂單 v2（total_amount 變成 {amount, currency}），下游前端跟著升級。"""

from __future__ import annotations

import argparse
from contextlib import ExitStack

import _cluster


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()

    checks = {"regression": False, "order_v2": False, "fe_total": False, "fe_currency": False}
    detail = ""
    try:
        from confinium.system import fe_client, fe_view

        with ExitStack() as stack:
            _cluster.build(args.config, stack)
            r = fe_client.run_purchase_flow()
        o = r["order"]
        checks["regression"] = o["order_status"] == "PAID" and len(r["notifications"]) == 2
        checks["order_v2"] = o.get("total_amount") == {"amount": 7600, "currency": "TWD"}
        s = fe_view.order_summary(o)
        checks["fe_total"] = s.get("total") == 7600
        checks["fe_currency"] = s.get("currency") == "TWD"
    except Exception:
        detail = _cluster.tb()
    _cluster.report(checks, detail)


if __name__ == "__main__":
    main()
