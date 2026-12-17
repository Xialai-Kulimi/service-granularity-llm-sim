"""代理人看得到的測試（run_tests）：既有購票流程的回歸測試。"""

from __future__ import annotations

import argparse
from contextlib import ExitStack

import _cluster


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()

    checks: dict[str, bool] = {}
    detail = ""
    try:
        from confinium.system import fe_client

        with ExitStack() as stack:
            _cluster.build(args.config, stack)
            r = fe_client.run_purchase_flow()
        checks["flow_runs"] = True
        checks["order_paid"] = r["order"]["order_status"] == "PAID"
        checks["total_amount"] = _cluster.amount(r["order"]["total_amount"]) == 3800 * 2
        checks["two_notifications"] = len(r["notifications"]) == 2
        checks["summary"] = r["summary"]["order_id"] == r["order"]["order_id"]
    except Exception:
        checks.setdefault("flow_runs", False)
        detail = _cluster.tb()
    _cluster.report(checks, detail)


if __name__ == "__main__":
    main()
