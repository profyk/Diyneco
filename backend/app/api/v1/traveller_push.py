"""/customer/notifications and /customer/push-devices (D123)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response

from app.api.deps import Uow
from app.api.v1.marketplace import Me
from app.schemas.traveller_push import DeviceIn, DeviceRemove, NotificationList
from app.services.traveller_push import inbox

router = APIRouter(prefix="/customer", tags=["customer notifications"])


@router.get("/notifications", response_model=NotificationList)
async def notifications(uow: Uow, me: Me) -> dict[str, Any]:
    return await inbox.newest(uow.session, me.id)


@router.post("/notifications/read", status_code=204)
async def read_all(uow: Uow, me: Me) -> Response:
    await inbox.mark_read(uow.session, me.id)
    return Response(status_code=204)


@router.put("/push-devices", status_code=204)
async def register_device(body: DeviceIn, uow: Uow, me: Me) -> Response:
    """Sends this phone notifications until the traveller signs out on it."""
    await inbox.register_device(uow.session, me.id, me.session_id, body.token, body.platform)
    return Response(status_code=204)


@router.post("/push-devices/remove", status_code=204)
async def remove_device(body: DeviceRemove, uow: Uow, me: Me) -> Response:
    await inbox.remove_device(uow.session, me.id, body.token)
    return Response(status_code=204)
