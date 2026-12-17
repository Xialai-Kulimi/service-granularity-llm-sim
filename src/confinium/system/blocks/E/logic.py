"""E（活動）區塊業務邏輯與記憶體種子資料（2 場活動）。"""

from __future__ import annotations

from datetime import datetime, timezone

from .models import Event, TicketType, VenueLayout

_EVENTS: dict[str, Event] = {}
_VENUES: dict[str, VenueLayout] = {}


def reset_state() -> None:
    _EVENTS.clear()
    _VENUES.clear()

    _VENUES["venue-1"] = VenueLayout(
        venue_id="venue-1",
        sections=[
            {"section_id": "A", "name": "VIP區", "count": 10},
            {"section_id": "B", "name": "一般區", "count": 10},
        ],
    )
    _VENUES["venue-2"] = VenueLayout(
        venue_id="venue-2",
        sections=[
            {"section_id": "A", "name": "前排", "count": 10},
            {"section_id": "B", "name": "後排", "count": 10},
        ],
    )

    _EVENTS["evt-1"] = Event(
        event_id="evt-1",
        title="2026 台北小巨蛋演唱會",
        starts_at=datetime(2026, 12, 20, 19, 30, tzinfo=timezone.utc),
        venue_id="venue-1",
        ticket_types=[
            TicketType(type_id="vip", type_name="VIP", price=3800),
            TicketType(type_id="std", type_name="一般區", price=1800),
        ],
    )
    _EVENTS["evt-2"] = Event(
        event_id="evt-2",
        title="跨年交響音樂會",
        starts_at=datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc),
        venue_id="venue-2",
        ticket_types=[
            TicketType(type_id="std", type_name="標準票", price=2200),
        ],
    )


reset_state()


def list_events() -> list[Event]:
    return list(_EVENTS.values())


def get_event(event_id: str) -> Event:
    event = _EVENTS.get(event_id)
    if event is None:
        raise ValueError(f"找不到活動：{event_id}")
    return event


def get_venue_layout(venue_id: str) -> VenueLayout:
    venue = _VENUES.get(venue_id)
    if venue is None:
        raise ValueError(f"找不到場地：{venue_id}")
    return venue
