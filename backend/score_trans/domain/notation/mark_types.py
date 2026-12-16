"""演奏记号目录。一个记号只声明一次，乐器差异保存在标签和适用范围里。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ...models.common.types import InstrumentProfile

MarkCategory = Literal["articulation", "ornament", "technical", "spanner"]


MarkPlacement = Literal["above", "left", "right", "below-right"]


MarkTarget = Literal["pitched", "chord"]


@dataclass(frozen=True, slots=True)
class PerformanceMark:
    id: str
    token: str
    category: MarkCategory
    renderer: str
    labels: tuple[tuple[InstrumentProfile, str], ...]
    description: str
    profiles: tuple[InstrumentProfile, ...] = (
        "general",
        "erhu",
        "ruan",
        "guzheng",
    )
    aliases: tuple[str, ...] = ()
    musicxml_section: str | None = None
    musicxml_name: str | None = None
    custom_musicxml: str | None = None
    placement: MarkPlacement = "above"
    measure_scope: bool = False
    recommended_in_general: bool = True
    syntax: str | None = None
    visual_width: float = 18.0
    visual_height: float = 16.0
    stack_gap: float = 2.0
    target: MarkTarget = "pitched"

    def label_for(self, profile: InstrumentProfile) -> str:
        labels = dict(self.labels)
        return labels.get(profile) or labels.get("general") or self.id
