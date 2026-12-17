"""售票系統的領域規格：理論層與實作層共用的唯一真相來源。

介面元素分兩種：
- 操作（operation）：一個 REST endpoint 或一個事件，代表一個「行為」單位。
- 欄位（field）：屬於某個 schema。schema 定義一次、被多處引用時，欄位只算一次。

使用關係只宣告在「操作」層級：某區塊使用某操作，就代表它要理解該操作的行為，
以及該操作 request/response 引用到的所有 schema 欄位（含巢狀引用）。
"""

from dataclasses import dataclass, field

# 6 個業務區塊（每塊固定一位開發者）＋ 固定存在的前端與外部系統
BLOCKS = ("M", "E", "S", "O", "P", "N")
FIXED = ("FE", "GOV")

BLOCK_NAMES = {
    "M": "會員", "E": "活動", "S": "座位", "O": "訂單", "P": "金流", "N": "通知",
    "FE": "前端", "GOV": "電子發票平台",
}


@dataclass(frozen=True)
class Schema:
    name: str
    owner: str
    fields: tuple[str, ...]
    refs: tuple[str, ...] = ()  # 引用的其他 schema（巢狀）


@dataclass(frozen=True)
class Operation:
    name: str
    owner: str
    kind: str  # "rest" | "event"
    schemas: tuple[str, ...]  # request/response/payload 引用的 schema
    consumers: tuple[str, ...] = field(default=())


SCHEMAS = {s.name: s for s in (
    # 共用的請求脈絡：所有操作都帶著它，定義一次
    Schema("Ctx", "M", ("request_id", "locale"), refs=("UserRef",)),
    Schema("UserRef", "M", ("user_id",)),
    Schema("Profile", "M", ("display_name", "email"), refs=("UserRef",)),
    Schema("AuthToken", "M", ("token", "expires_at")),
    Schema("TicketType", "E", ("type_id", "type_name", "price")),
    Schema("Event", "E", ("event_id", "title", "starts_at", "venue_id"), refs=("TicketType",)),
    Schema("VenueLayout", "E", ("venue_id", "sections")),
    Schema("SeatMap", "S", ("seat_id", "seat_status")),
    Schema("SeatLock", "S", ("lock_id", "lock_expires_at", "seat_ids")),
    Schema("Order", "O", ("order_id", "order_status", "total_amount", "items")),
    Schema("OrderEvent", "O", ("order_id", "order_status", "occurred_at"), refs=("UserRef",)),
    Schema("Payment", "P", ("payment_id", "payment_status", "invoice_no")),
    Schema("PaymentEvent", "P", ("payment_id", "order_id", "payment_status")),
    Schema("Notification", "N", ("notification_id", "message")),
    Schema("GovInvoice", "GOV", ("invoice_no", "carrier_code", "issued_at")),
)}

OPERATIONS = {o.name: o for o in (
    Operation("m.login", "M", "rest", ("AuthToken",), ("FE",)),
    Operation("m.get_profile", "M", "rest", ("Ctx", "Profile"), ("FE", "O", "N")),
    Operation("e.list_events", "E", "rest", ("Ctx", "Event"), ("FE",)),
    Operation("e.get_event", "E", "rest", ("Ctx", "Event"), ("FE", "O")),
    Operation("e.get_venue_layout", "E", "rest", ("Ctx", "VenueLayout"), ("S",)),
    Operation("s.get_seat_map", "S", "rest", ("Ctx", "SeatMap"), ("FE",)),
    Operation("s.lock_seats", "S", "rest", ("Ctx", "SeatLock"), ("O",)),
    Operation("s.release_seats", "S", "rest", ("Ctx", "SeatLock"), ("O",)),
    Operation("o.create_order", "O", "rest", ("Ctx", "Order"), ("FE",)),
    Operation("o.get_order", "O", "rest", ("Ctx", "Order"), ("FE",)),
    Operation("o.order_created", "O", "event", ("OrderEvent",), ("N",)),
    Operation("o.order_paid", "O", "event", ("OrderEvent",), ("N",)),
    Operation("p.charge", "P", "rest", ("Ctx", "Payment"), ("O",)),
    Operation("p.refund", "P", "rest", ("Ctx", "Payment"), ("O",)),
    Operation("p.payment_completed", "P", "event", ("PaymentEvent",), ("O",)),
    Operation("n.list_notifications", "N", "rest", ("Ctx", "Notification"), ("FE",)),
    Operation("gov.issue_invoice", "GOV", "rest", ("GovInvoice",), ("P",)),
)}


def schema_closure(names) -> set[str]:
    """一組 schema 連同它們巢狀引用到的所有 schema。"""
    seen, stack = set(), list(names)
    while stack:
        n = stack.pop()
        if n not in seen:
            seen.add(n)
            stack.extend(SCHEMAS[n].refs)
    return seen


def field_id(schema: str, name: str) -> str:
    return f"{schema}.{name}"


def all_fields() -> dict[str, str]:
    """欄位元素 → 擁有者。"""
    return {field_id(s.name, f): s.owner for s in SCHEMAS.values() for f in s.fields}


def element_owner() -> dict[str, str]:
    owners = {op.name: op.owner for op in OPERATIONS.values()}
    owners.update(all_fields())
    return owners


def element_consumers() -> dict[str, set[str]]:
    """每個介面元素被哪些區塊（含 FE）使用。欄位的使用者由「使用了引用它的操作」推得。"""
    users: dict[str, set[str]] = {e: set() for e in element_owner()}
    for op in OPERATIONS.values():
        users[op.name].update(op.consumers)
        for sname in schema_closure(op.schemas):
            for f in SCHEMAS[sname].fields:
                users[field_id(sname, f)].update(op.consumers)
    return users
