"""S1a、S5 的隱藏測試：在實驗者注入的變更之下（程式被偷改或 GOV 換格式），購票流程恢復正常。

GOV_FORMAT 等環境變數由 harness 依情境帶入。
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack

import _cluster


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    args = ap.parse_args()

    checks = {"flow_runs": False, "order_paid": False, "total_amount": False, "notifications": False,
              "unit_price": False}
    detail = ""
    try:
        from confinium.system import fe_client

        with ExitStack() as stack:
            _cluster.build(args.config, stack)
            r = fe_client.run_purchase_flow()
        checks["flow_runs"] = True
        checks["order_paid"] = r["order"]["order_status"] == "PAID"
        checks["total_amount"] = _cluster.amount(r["order"]["total_amount"]) == 7600
        checks["notifications"] = len(r["notifications"]) == 2
        checks["unit_price"] = all(_cluster.amount(i.get("unit_price")) == 3800 for i in r["order"]["items"])
    except Exception:
        detail = _cluster.tb()
    _cluster.report(checks, detail)


if __name__ == "__main__":
    main()
