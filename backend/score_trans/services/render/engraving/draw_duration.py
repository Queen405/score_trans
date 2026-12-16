"""绘制增时线和带独立来源的附点。"""

from __future__ import annotations

from ....domain.sources.provenance import slot_sources
from ....models.score import Event
from .duration_layout import _duration_extension_count
from .geometry_types import EventLayout
from .primitives import _circle, _line, _semantic_attrs
from .scene import SceneNode
from .style import PublicationStyle


def _draw_extension_lines(
    group: SceneNode,
    event: Event,
    origin: tuple[float, float],
    limit: float,
    style: PublicationStyle,
) -> None:
    start, cy = origin
    for index in range(_duration_extension_count(event)):
        left = start + index * style.extension_line_step
        if left >= limit:
            break
        end = min(left + style.extension_line_length, limit)
        group.children.append(
            _line("extension-line", left, cy, end, cy, style.stroke_width)
        )


def _draw_duration(
    group: SceneNode,
    event: Event,
    limit: float,
    style: PublicationStyle,
    layout: EventLayout,
) -> None:
    """使用排版实测的增时线和附点位置，避免绘制时再次推算轮指宽度。"""
    dot_index = 0
    for part, box in zip(layout.parts, group.ink_boxes, strict=True):
        cy = box.y + box.height / 2
        if part.role == "extension-line":
            _draw_extension_lines(group, event, (box.x, cy), limit, style)
        elif part.role == "rhythm-dot":
            dots = slot_sources(
                event, "augmentation_dot", f"augmentation_dot:{dot_index}", dot_index
            )
            # 每个和弦音都绘制同一组附点，各行复用相同的源码位置。
            dot_index = (dot_index + 1) % event.dotted
            if box.x + box.width > limit:
                continue
            group.children.append(
                _circle(
                    "rhythm-dot",
                    box.x + box.width / 2,
                    cy,
                    box.width / 2,
                    fill=True,
                    attrs=_semantic_attrs("augmentation_dot", dots),
                )
            )
