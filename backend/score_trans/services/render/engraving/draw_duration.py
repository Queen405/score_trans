"""绘制增时线和带独立来源的附点。"""

from __future__ import annotations

from ....domain.provenance import slot_sources
from ....models.score import Event
from .duration_layout import (
    _duration_extension_count,
    _duration_extension_start,
    duration_extension_y,
)
from .pitch_layout import duration_dot_boxes
from .primitives import _circle, _line, _semantic_attrs
from .scene import SceneNode
from .style import PublicationStyle


def _draw_duration(
    group: SceneNode,
    event: Event,
    origin: tuple[float, float],
    style: PublicationStyle,
    *,
    right_limit: float | None = None,
) -> None:
    x, y = origin
    extensions = _duration_extension_count(event)
    extension_y = y + duration_extension_y(style)
    if extensions:
        extension_start = _duration_extension_start(event, style)
        for index in range(extensions):
            ex1 = x + extension_start + index * style.extension_line_step
            ex2 = ex1 + style.extension_line_length
            if right_limit is not None:
                ex2 = min(ex2, right_limit)
            if ex2 <= ex1:
                continue
            line = _line(
                "extension-line", ex1, extension_y, ex2, extension_y, style.stroke_width
            )
            group.children.append(line)
    _draw_dots(group, event, origin, style, right_limit)


def _draw_dots(
    group: SceneNode,
    event: Event,
    origin: tuple[float, float],
    style: PublicationStyle,
    right_limit: float | None,
) -> None:
    x, y = origin
    for index, box in enumerate(duration_dot_boxes(event, style)):
        dots = slot_sources(
            event, "augmentation_dot", f"augmentation_dot:{index}", index
        )
        dot_x = x + (box.left + box.right) / 2
        radius = box.width / 2
        if right_limit is not None and dot_x + radius > right_limit:
            continue
        group.children.append(
            _circle(
                "rhythm-dot",
                dot_x,
                y + (box.top + box.bottom) / 2,
                radius,
                fill=True,
                attrs=_semantic_attrs("augmentation_dot", dots),
            )
        )
