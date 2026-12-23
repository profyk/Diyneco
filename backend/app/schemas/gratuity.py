"""Tip and service rules (D119)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.common import StrictModel

Area = Literal["room_service", "restaurant", "extras"]
Mode = Literal["included", "ask", "off"]
Percent = Annotated[int, Field(ge=0, le=3000, strict=True)]


class GratuityIn(StrictModel):
    mode: Mode
    percent_bp: Percent = 0  # 1000 = 10%
    suggested_bp: Annotated[list[Annotated[int, Field(ge=1, le=5000)]], Field(max_length=4)] = Field(
        default_factory=list
    )


class GratuityOut(BaseModel):
    area: Area
    mode: Mode
    percent_bp: int
    suggested_bp: list[int]
    own: bool


class GratuityList(BaseModel):
    data: list[GratuityOut]
