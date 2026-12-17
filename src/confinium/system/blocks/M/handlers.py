"""M（會員）區塊操作 handler。"""

from __future__ import annotations

from typing import Any

from . import logic
from .models import AuthToken, GetProfileRequest, LoginRequest, Profile


def handle_login(payload: dict[str, Any]) -> dict[str, Any]:
    req = LoginRequest.model_validate(payload)
    token = logic.login(req.user_id, req.email, req.password)
    return token.model_dump(mode="json")


def handle_get_profile(payload: dict[str, Any]) -> dict[str, Any]:
    req = GetProfileRequest.model_validate(payload)
    uid = req.user_id or req.ctx.user.user_id
    profile = logic.get_profile(uid)
    return profile.model_dump(mode="json")


HANDLERS = {
    "m.login": handle_login,
    "m.get_profile": handle_get_profile,
}

EVENT_HANDLERS: dict[str, Any] = {}

OP_SCHEMAS = {
    "m.login": (LoginRequest, AuthToken),
    "m.get_profile": (GetProfileRequest, Profile),
}

EVENT_SCHEMAS: dict[str, Any] = {}
