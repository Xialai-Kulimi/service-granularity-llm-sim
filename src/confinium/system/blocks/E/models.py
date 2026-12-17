"""E（活動）區塊資料模型，對應 spec 的 TicketType、Event、VenueLayout。"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class UserRef(BaseModel):
    user_id: str


class Ctx(BaseModel):
    request_id: str
    locale: str = "zh-TW"
    user: UserRef


class TicketType(BaseModel):
    type_id: str
    type_name: str
    price: int


class Event(BaseModel):
    event_id: str
    title: str
    starts_at: datetime
    venue_id: str
    ticket_types: list[TicketType]


class VenueLayout(BaseModel):
    venue_id: str
    sections: list[dict[str, Any]]


class ListEventsRequest(BaseModel):
    ctx: Ctx


class ListEventsResponse(BaseModel):
    events: list[Event]


class GetEventRequest(BaseModel):
    ctx: Ctx
    event_id: str


class GetVenueLayoutRequest(BaseModel):
    ctx: Ctx
    venue_id: str
