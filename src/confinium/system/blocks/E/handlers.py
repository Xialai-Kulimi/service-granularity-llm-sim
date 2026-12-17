"""E（活動）區塊操作 handler。"""

from __future__ import annotations

from typing import Any

from . import logic
from .models import (
    Event,
    GetEventRequest,
    GetVenueLayoutRequest,
    ListEventsRequest,
    ListEventsResponse,
    VenueLayout,
)


def handle_list_events(payload: dict[str, Any]) -> dict[str, Any]:
    ListEventsRequest.model_validate(payload)
    events = logic.list_events()
    return ListEventsResponse(events=events).model_dump(mode="json")


def handle_get_event(payload: dict[str, Any]) -> dict[str, Any]:
    req = GetEventRequest.model_validate(payload)
    return logic.get_event(req.event_id).model_dump(mode="json")


def handle_get_venue_layout(payload: dict[str, Any]) -> dict[str, Any]:
    req = GetVenueLayoutRequest.model_validate(payload)
    return logic.get_venue_layout(req.venue_id).model_dump(mode="json")


HANDLERS = {
    "e.list_events": handle_list_events,
    "e.get_event": handle_get_event,
    "e.get_venue_layout": handle_get_venue_layout,
}

EVENT_HANDLERS: dict[str, Any] = {}

OP_SCHEMAS = {
    "e.list_events": (ListEventsRequest, ListEventsResponse),
    "e.get_event": (GetEventRequest, Event),
    "e.get_venue_layout": (GetVenueLayoutRequest, VenueLayout),
}

EVENT_SCHEMAS: dict[str, Any] = {}
