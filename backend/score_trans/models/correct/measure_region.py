from __future__ import annotations

from pydantic import BaseModel


class MeasureRegion(BaseModel):
    x: int
    y: int
    width: int
    height: int
    part_id: str
    number: str
