"""连线、滑音和颤音共用路径与包围框的返回约定。路径本身不分配来源标记。"""

from __future__ import annotations

import math

from .layout_types import _SPANNER_STROKE, _Anchor
from .mark_graphics import mark_graphic_box
from .mark_layout import mark_layouts
from .scene import BBox
from .style import PublicationStyle
from .wave_outlines import trill_tail_path


def _bounds(points: list[tuple[float, float]], stroke: float) -> BBox:
    xs, ys = zip(*points)
    return BBox(
        min(xs) - stroke / 2,
        min(ys) - stroke / 2,
        max(xs) - min(xs) + stroke,
        max(ys) - min(ys) + stroke,
    )


def trill_path(
    start: _Anchor, end: _Anchor, style: PublicationStyle, continuation_start: bool
) -> tuple[str, BBox]:
    trill_mark = (
        next(
            (
                mark
                for mark in mark_layouts(start.event, style)
                if mark.mark_id == "trill-mark"
            ),
            None,
        )
        if not continuation_start
        else None
    )
    if trill_mark is not None:
        sx = start.x + trill_mark.ink_box.right + 2.0
        base = start.y + (trill_mark.ink_box.top + trill_mark.ink_box.bottom) / 2
    else:
        sx = start.x + 4.0
        base = min(start.bbox.y, end.bbox.y) + style.annotation_size / 2
    ex = max(sx + 6.0, end.x - style.note_size * 0.35)
    mark_height = (
        trill_mark.ink_box.bottom - trill_mark.ink_box.top
        if trill_mark is not None
        else mark_graphic_box("trill-mark", style).height
    )
    tail_height = mark_height * 0.43
    d = trill_tail_path(sx, ex, base, tail_height)

    return d, _bounds([(sx, base - tail_height / 2), (ex, base + tail_height / 2)], 0.0)


def _slide_wings(
    ex: float, ey: float, cx: float, cy: float
) -> tuple[tuple[float, float], tuple[float, float]]:
    tangent_x = ex - cx
    tangent_y = ey - cy
    tangent_length = max(0.001, math.hypot(tangent_x, tangent_y))
    ux = tangent_x / tangent_length
    uy = tangent_y / tangent_length
    head = 4.5
    wing = 2.5
    left = (
        ex - ux * head + uy * wing,
        ey - uy * head - ux * wing,
    )
    right = (
        ex - ux * head - uy * wing,
        ey - uy * head + ux * wing,
    )
    return left, right


def slide_path(
    start: _Anchor, end: _Anchor, style: PublicationStyle, continuation: bool
) -> tuple[str, BBox]:
    direction = start.event.slide_direction or "up"
    distance = max(0.0, end.x - start.x)
    inset = min(
        style.slide_endpoint_offset,
        max(4.0, distance * 0.20),
    )
    sx = start.x + inset
    ex = end.x - inset
    if ex <= sx + 4:
        sx = start.x + 2
        ex = max(sx + 4, end.x - 2)
    span = ex - sx
    base = min(start.bbox.y, end.bbox.y) - style.spanner_base_clearance
    sy = base + (2.0 if direction == "up" else -1.0)
    ey = base + (-2.0 if direction == "up" else 3.0)
    cx = (sx + ex) / 2
    cy = min(sy, ey) - max(6.0, min(14.0, span * 0.16))
    if start.event.guzheng_slides:
        sy = ey = base
        cy = base - min(style.note_size * 0.86, span * 0.8)
        if direction == "down":
            sx, ex = ex, sx
            continuation = start.continuation_start
    commands = [f"M {sx:g} {sy:g} Q {cx:g} {cy:g} {ex:g} {ey:g}"]
    slide_points = [(sx, sy), (cx, cy), (ex, ey)]
    if not continuation:
        left, right = _slide_wings(ex, ey, cx, cy)
        commands.append(
            f"M {left[0]:g} {left[1]:g} L {ex:g} {ey:g} L {right[0]:g} {right[1]:g}"
        )
        slide_points.extend((left, right))

    return " ".join(commands), _bounds(slide_points, _SPANNER_STROKE)
