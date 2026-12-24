"""Traveller notifications (D123)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from app.schemas.common import StrictModel

PushToken = Annotated[
    str, StringConstraints(pattern=r"^Expo(nent)?PushToken\[[A-Za-z0-9_-]+\]$", min_length=20, max_length=200)
]


class DeviceIn(StrictModel):
    token: PushToken
    platform: Literal["ios", "android"]


class DeviceRemove(StrictModel):
    token: PushToken


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    body: str
    link: str | None
    created_at: datetime
    read_at: datetime | None


class NotificationList(BaseModel):
    data: list[NotificationOut]
    unread: int
