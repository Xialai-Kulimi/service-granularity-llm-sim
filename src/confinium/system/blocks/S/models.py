"""S（座位）區塊資料模型，對應 spec 的 SeatMap、SeatLock。"""

from datetime import datetime

from pydantic import BaseModel


class UserRef(BaseModel):
    user_id: str


class Ctx(BaseModel):
    request_id: str
    locale: str = "zh-TW"
    user: UserRef


class SeatMap(BaseModel):
    seat_id: str
    seat_status: str  # "AVAILABLE" | "LOCKED" | "SOLD"


class SeatLock(BaseModel):
    lock_id: str
    lock_expires_at: datetime
    seat_ids: list[str]


class GetSeatMapRequest(BaseModel):
    ctx: Ctx
    event_id: str
    venue_id: str | None = None


class GetSeatMapResponse(BaseModel):
    event_id: str
    seats: list[SeatMap]


class LockSeatsRequest(BaseModel):
    ctx: Ctx
    event_id: str
    seat_ids: list[str]


class ReleaseSeatsRequest(BaseModel):
    ctx: Ctx
    event_id: str
    lock_id: str | None = None
    seat_ids: list[str] | None = None
