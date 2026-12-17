"""P（金流）區塊操作 handler。"""

from __future__ import annotations

from typing import Any

from . import logic
from .models import ChargeRequest, Payment, PaymentEvent, RefundRequest


def handle_charge(payload: dict[str, Any]) -> dict[str, Any]:
    req = ChargeRequest.model_validate(payload)
    payment = logic.charge(req.ctx.model_dump(mode="json"), req.order_id, req.amount)
    return payment.model_dump(mode="json")


def handle_refund(payload: dict[str, Any]) -> dict[str, Any]:
    req = RefundRequest.model_validate(payload)
    return logic.refund(req.payment_id).model_dump(mode="json")


HANDLERS = {
    "p.charge": handle_charge,
    "p.refund": handle_refund,
}

EVENT_HANDLERS: dict[str, Any] = {}

OP_SCHEMAS = {
    "p.charge": (ChargeRequest, Payment),
    "p.refund": (RefundRequest, Payment),
}

EVENT_SCHEMAS = {
    "p.payment_completed": PaymentEvent,
}
