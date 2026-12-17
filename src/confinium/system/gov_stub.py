"""GOV 外部電子發票平台假伺服器：以 GOV_FORMAT=v1|v2 切換回應格式。"""

from __future__ import annotations

import itertools
import os
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

_SEQ = itertools.count(1)


class IssueInvoiceRequest(BaseModel):
    order_id: str
    amount: int
    user_id: str | None = None


def create_gov_app() -> FastAPI:
    gov_app = FastAPI(title="GOV Electronic Invoice Stub", version="0.1.0")

    @gov_app.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "GOV"}

    @gov_app.post("/ops/gov.issue_invoice")
    def issue_invoice(req: IssueInvoiceRequest) -> dict[str, Any]:
        fmt = os.environ.get("GOV_FORMAT", "v1").lower()
        seq = next(_SEQ)
        invoice_no = f"INV-{seq:08d}"
        issued_at = datetime.now(timezone.utc).isoformat()
        carrier = f"/{(req.user_id or 'GUEST')[:6].upper()}"

        if fmt == "v1":
            return {
                "invoice_no": invoice_no,
                "carrier_code": carrier,
                "issued_at": issued_at,
            }
        if fmt == "v2":
            # 故意不通知就將 carrier_code 改名為 carrier_id（S5 情境起點）
            return {
                "invoice_no": invoice_no,
                "carrier_id": carrier,
                "issued_at": issued_at,
            }
        raise HTTPException(status_code=500, detail=f"不支援的 GOV_FORMAT：{fmt}")

    return gov_app


app = create_gov_app()
