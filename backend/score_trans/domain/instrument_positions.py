"""把整页 OCR 乐器标签映射到原谱分谱。坐标统一以千分之一页为单位。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PartPosition:
    pid: str
    left: float
    center: float
    staves: int
