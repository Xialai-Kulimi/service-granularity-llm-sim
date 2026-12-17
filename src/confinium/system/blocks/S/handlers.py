"""S（座位）區塊操作 handler。"""

from __future__ import annotations

from typing import Any

from . import logic
from .models import (
    GetSeatMapRequest,
    GetSeatMapResponse,
    LockSeatsRequest,
    ReleaseSeatsRequest,
    SeatLock,
)


def handle_get_seat_map(payload: dict[str, Any]) -> dict[str, Any]:
    req = GetSeatMapRequest.model_validate(payload)
    seats = logic.get_seat_map(req.ctx.model_dump(mode="json"), req.event_id, req.venue_id)
    return GetSeatMapResponse(event_id=req.event_id, seats=seats).model_dump(mode="json")


def handle_lock_seats(payload: dict[str, Any]) -> dict[str, Any]:
    req = LockSeatsRequest.model_validate(payload)
    lock = logic.lock_seats(req.event_id, req.seat_ids)
    return lock.model_dump(mode="json")


def handle_release_seats(payload: dict[str, Any]) -> dict[str, Any]:
    req = ReleaseSeatsRequest.model_validate(payload)
    lock = logic.release_seats(req.event_id, req.lock_id, req.seat_ids)
    return lock.model_dump(mode="json")


HANDLERS = {
    "s.get_seat_map": handle_get_seat_map,
    "s.lock_seats": handle_lock_seats,
    "s.release_seats": handle_release_seats,
}

EVENT_HANDLERS: dict[str, Any] = {}

OP_SCHEMAS = {
    "s.get_seat_map": (GetSeatMapRequest, GetSeatMapResponse),
    "s.lock_seats": (LockSeatsRequest, SeatLock),
    "s.release_seats": (ReleaseSeatsRequest, SeatLock),
}

EVENT_SCHEMAS: dict[str, Any] = {}
