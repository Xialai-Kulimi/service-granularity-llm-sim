"""P（金流）區塊資料模型，對應 spec 的 Payment、PaymentEvent。"""

from datetime import datetime

from pydantic import BaseModel


class UserRef(BaseModel):
    user_id: str


class Ctx(BaseModel):
    request_id: str
    locale: str = "zh-TW"
    user: UserRef


class Payment(BaseModel):
    payment_id: str
    payment_status: str  # "PAID" | "REFUNDED"
    invoice_no: str


class PaymentEvent(BaseModel):
    payment_id: str
    order_id: str
    payment_status: str


class GovInvoiceResponse(BaseModel):
    """P 預期從 GOV 收到的 v1 格式發票回應。"""

    invoice_no: str
    carrier_code: str
    issued_at: datetime


class ChargeRequest(BaseModel):
    ctx: Ctx
    order_id: str
    amount: int


class RefundRequest(BaseModel):
    ctx: Ctx
    payment_id: str
