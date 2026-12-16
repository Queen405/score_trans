"""按谱行裁剪跳房子区间。续接处保留编号与开口。"""

from __future__ import annotations

from ....domain.notation.endings import (
    EndingSpan,
    ending_display_label,
)
from .layout_types import _System
from .primitives import _line, _text
from .scene import BBox, PublicationScene
from .style import NOTATION_STROKE_SCALE, PublicationStyle


def _draw_ending_brackets(
    scene: PublicationScene,
    style: PublicationStyle,
    system: _System,
    y: float,
    spans_by_part: list[list[EndingSpan]],
) -> None:
    """系统级跳房子括号：跨度在全局预算，这里按系统切片绘制。

    每个声部行各自绘制自己的房子；跨系统的跨度在边界处开口截断，
    下一系统续接并重标编号；discontinue 末端不画右竖钩。
    """
    if not spans_by_part or not system.cells:
        return
    first_index = system.cells[0].index
    last_index = system.cells[-1].index
    lefts: list[float] = []
    left = style.margin_left
    for width in system.widths:
        lefts.append(left)
        left += width
    for part_index, spans in enumerate(spans_by_part):
        if part_index >= len(system.parts):
            break
        bracket_y = (
            y
            + system.parts[part_index].offset
            - system.parts[part_index].ending_bracket_offset
        )
        for span in spans:
            if span.stop < first_index or span.start > last_index:
                continue
            start_cell = max(span.start, first_index) - first_index
            end_cell = min(span.stop, last_index) - first_index
            line_left = lefts[start_cell] + 2
            line_right = lefts[end_cell] + system.widths[end_cell] - 2
            resumed = span.resumed or span.start < first_index

            def add_ending_line(
                cls: str, x1: float, y1: float, x2: float, y2: float
            ) -> None:
                width = 1.4 * NOTATION_STROKE_SCALE
                node = _line(cls, x1, y1, x2, y2, width)
                node.attrs.update(
                    {
                        "data-bbox": BBox(
                            min(x1, x2) - width / 2,
                            min(y1, y2) - width / 2,
                            abs(x2 - x1) + width,
                            abs(y2 - y1) + width,
                        ).as_data(),
                        "data-ending-number": span.number,
                        "data-ending-resumed": int(resumed),
                    }
                )
                scene.add(node)

            add_ending_line("ending-line", line_left, bracket_y, line_right, bracket_y)
            if span.start >= first_index and not span.resumed:
                add_ending_line(
                    "ending-hook",
                    line_left,
                    bracket_y,
                    line_left,
                    bracket_y + style.ending_hook_depth,
                )
            if span.stop <= last_index and not span.discontinue:
                add_ending_line(
                    "ending-hook",
                    line_right,
                    bracket_y,
                    line_right,
                    bracket_y + style.ending_hook_depth,
                )
            scene.add(
                _text(
                    "annotation",
                    lefts[start_cell] + 7,
                    bracket_y - style.ending_label_gap,
                    ending_display_label(span.number),
                    style.annotation_size,
                    attrs={
                        "data-ending-number": span.number,
                        "data-ending-resumed": int(resumed),
                    },
                )
            )
