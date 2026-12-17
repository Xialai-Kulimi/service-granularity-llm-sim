"""P（金流）區塊業務邏輯與記憶體儲存。"""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import ValidationError

from confinium.system.runtime import call, publish

from .models import GovInvoiceResponse, Payment, PaymentEvent

_PAYMENTS: dict[str, Payment] = {}


def reset_state() -> None:
    _PAYMENTS.clear()


def charge(ctx: dict[str, Any], order_id: str, amount: int) -> Payment:
    if amount <= 0:
        raise ValueError(f"扣款金額必須大於 0：{amount}")

    user_id = ctx["user"]["user_id"]
    raw_invoice = call(
        "gov.issue_invoice",
        {"order_id": order_id, "amount": amount, "user_id": user_id},
    )
    # 嚴格驗證 v1 GovInvoice 格式；當 GOV_FORMAT=v2（缺 carrier_code）時會在此失敗
    try:
        invoice = GovInvoiceResponse.model_validate(raw_invoice)
    except ValidationError as exc:
        raise RuntimeError(f"[P] GOV 發票格式不相容：{exc}") from exc

    payment_id = f"pay-{uuid.uuid4().hex[:8]}"
    payment = Payment(
        payment_id=payment_id,
        payment_status="PAID",
        invoice_no=invoice.invoice_no,
    )
    _PAYMENTS[payment_id] = payment

    ev = PaymentEvent(
        payment_id=payment_id,
        order_id=order_id,
        payment_status="PAID",
    )
    publish("p.payment_completed", ev.model_dump(mode="json"))
    return payment


def refund(payment_id: str) -> Payment:
    payment = _PAYMENTS.get(payment_id)
    if payment is None:
        raise ValueError(f"找不到付款紀錄：{payment_id}")
    updated = payment.model_copy(update={"payment_status": "REFUNDED"})
    _PAYMENTS[payment_id] = updated
    return updated
