"""S（座位）區塊業務邏輯與記憶體種子資料（每場 20 個座位）。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from confinium.system.runtime import call

from .models import SeatLock, SeatMap

# event_id -> {seat_id -> seat_status}
_SEATS: dict[str, dict[str, str]] = {}
_LOCKS: dict[str, dict[str, Any]] = {}


def _seed_event_seats() -> dict[str, str]:
    seats: dict[str, str] = {}
    for section in ("A", "B"):
        for num in range(1, 11):
            seats[f"{section}{num}"] = "AVAILABLE"
    return seats


def reset_state() -> None:
    _SEATS.clear()
    _LOCKS.clear()
    _SEATS["evt-1"] = _seed_event_seats()
    _SEATS["evt-2"] = _seed_event_seats()


reset_state()


def get_seat_map(ctx: dict[str, Any], event_id: str, venue_id: str | None = None) -> list[SeatMap]:
    if event_id not in _SEATS:
        if venue_id is None:
            raise ValueError(f"找不到活動座位：{event_id}")
        layout = call("e.get_venue_layout", {"ctx": ctx, "venue_id": venue_id})
        seats: dict[str, str] = {}
        for sec in layout["sections"]:
            prefix = sec["section_id"]
            for num in range(1, int(sec.get("count", 10)) + 1):
                seats[f"{prefix}{num}"] = "AVAILABLE"
        _SEATS[event_id] = seats

    return [
        SeatMap(seat_id=sid, seat_status=status)
        for sid, status in _SEATS[event_id].items()
    ]


def lock_seats(event_id: str, seat_ids: list[str]) -> SeatLock:
    if event_id not in _SEATS:
        raise ValueError(f"找不到活動座位：{event_id}")
    if not seat_ids:
        raise ValueError("seat_ids 不可為空")

    event_seats = _SEATS[event_id]
    for sid in seat_ids:
        if sid not in event_seats:
            raise ValueError(f"座位不存在：{sid}")
        if event_seats[sid] != "AVAILABLE":
            raise ValueError(f"座位不可鎖定：{sid}（目前狀態 {event_seats[sid]}）")

    for sid in seat_ids:
        event_seats[sid] = "LOCKED"

    lock_id = f"lock-{uuid.uuid4().hex[:8]}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=15)
    _LOCKS[lock_id] = {
        "event_id": event_id,
        "seat_ids": list(seat_ids),
        "expires_at": expires_at,
    }
    return SeatLock(lock_id=lock_id, lock_expires_at=expires_at, seat_ids=list(seat_ids))


def release_seats(
    event_id: str,
    lock_id: str | None = None,
    seat_ids: list[str] | None = None,
) -> SeatLock:
    if event_id not in _SEATS:
        raise ValueError(f"找不到活動座位：{event_id}")

    target_seats = list(seat_ids or [])
    if lock_id and lock_id in _LOCKS:
        lock_info = _LOCKS.pop(lock_id)
        if not target_seats:
            target_seats = lock_info["seat_ids"]

    event_seats = _SEATS[event_id]
    for sid in target_seats:
        if sid in event_seats:
            event_seats[sid] = "AVAILABLE"

    return SeatLock(
        lock_id=lock_id or "released",
        lock_expires_at=datetime.now(timezone.utc),
        seat_ids=target_seats,
    )
