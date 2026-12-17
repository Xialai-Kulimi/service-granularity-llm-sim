"""M（會員）區塊業務邏輯與記憶體種子資料（2 個會員）。"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from .models import AuthToken, Profile, UserRef

_MEMBERS: dict[str, dict[str, str]] = {}
_TOKENS: dict[str, str] = {}


def reset_state() -> None:
    _MEMBERS.clear()
    _TOKENS.clear()
    _MEMBERS.update({
        "user-1": {
            "user_id": "user-1",
            "display_name": "Alice Chen",
            "email": "alice@example.com",
            "password": "pass123",
        },
        "user-2": {
            "user_id": "user-2",
            "display_name": "Bob Lin",
            "email": "bob@example.com",
            "password": "pass123",
        },
    })


reset_state()


def login(user_id: str | None, email: str | None, password: str) -> AuthToken:
    target = None
    if user_id and user_id in _MEMBERS:
        target = _MEMBERS[user_id]
    elif email:
        for member in _MEMBERS.values():
            if member["email"] == email:
                target = member
                break

    if target is None or target["password"] != password:
        raise ValueError("帳號或密碼錯誤")

    token = f"tok-{target['user_id']}-{uuid.uuid4().hex[:8]}"
    _TOKENS[token] = target["user_id"]
    return AuthToken(
        token=token,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=2),
    )


def get_profile(user_id: str) -> Profile:
    member = _MEMBERS.get(user_id)
    if member is None:
        raise ValueError(f"找不到會員：{user_id}")
    return Profile(
        user=UserRef(user_id=member["user_id"]),
        display_name=member["display_name"],
        email=member["email"],
    )
