"""M（會員）區塊資料模型，對應 spec 的 UserRef、Ctx、Profile、AuthToken。"""

from datetime import datetime

from pydantic import BaseModel


class UserRef(BaseModel):
    user_id: str


class Ctx(BaseModel):
    request_id: str
    locale: str = "zh-TW"
    user: UserRef


class Profile(BaseModel):
    user: UserRef
    display_name: str
    email: str


class AuthToken(BaseModel):
    token: str
    expires_at: datetime


class LoginRequest(BaseModel):
    user_id: str | None = None
    email: str | None = None
    password: str


class GetProfileRequest(BaseModel):
    ctx: Ctx
    user_id: str | None = None
