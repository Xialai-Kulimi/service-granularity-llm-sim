"""N（通知）區塊資料模型，對應 spec 的 Notification。"""

from pydantic import BaseModel


class UserRef(BaseModel):
    user_id: str


class Ctx(BaseModel):
    request_id: str
    locale: str = "zh-TW"
    user: UserRef


class Notification(BaseModel):
    notification_id: str
    message: str


class ListNotificationsRequest(BaseModel):
    ctx: Ctx


class ListNotificationsResponse(BaseModel):
    notifications: list[Notification]
