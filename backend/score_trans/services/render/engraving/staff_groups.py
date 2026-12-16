"""谱表分组与行首括号。连续谱表按来源身份和谱表编号判定归属。"""

from __future__ import annotations

import re

from ....domain.score.voices import (
    split_staff_name,
)
from ....models.score import (
    JianpuScore,
)
from .barlines import _barline_stroke
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _STAFF_BRACE_GAP,
    _STAFF_BRACE_WIDTH,
    _STAFF_BRACKET_HOOK_RISE,
    _PartLayout,
)
from .scene import BBox, PublicationScene, SceneNode
from .style import NOTATION_DOT_SCALE, PublicationStyle


def _bracket_groups(
    parts: list[_PartLayout], groups: list[tuple[int, int]]
) -> list[tuple[int, int]]:
    return [
        (start, end)
        for start, end in groups
        if end - start > 1 or len(parts[start].lanes) > 1
    ]


def _staff_bracket_width(style: PublicationStyle) -> float:
    return max(3.6, style.note_size * 0.16) * NOTATION_DOT_SCALE


def _staff_brace_offset(style: PublicationStyle) -> float:
    return style.stroke_width / 2 + style.note_size * (
        _STAFF_BRACE_WIDTH + _STAFF_BRACE_GAP
    )


def _opening_geometry(
    style: PublicationStyle,
    connected: bool,
    grouped: bool,
    repeat: bool,
    *,
    has_brace: bool = False,
) -> tuple[float, float, float]:
    left = style.margin_left
    half_stroke = style.stroke_width / 2
    repeat_shift = (
        _barline_stroke(style) * _BARLINE_THICK_RATIO / 2 + half_stroke
        if repeat
        else 0.0
    )
    stem_gap = _staff_bracket_width(style) * 1.8 if grouped else 0.0
    minimum_connector = half_stroke + stem_gap
    if has_brace:
        minimum_connector = max(
            minimum_connector, _staff_brace_offset(style) + stem_gap + 0.5
        )
    connector = max(minimum_connector, left - 2.0 - repeat_shift)
    repeat_x = max(left, _barline_stroke(style) * _BARLINE_THICK_RATIO / 2)
    if repeat and connected:
        repeat_x = max(
            repeat_x,
            connector
            + half_stroke
            + 2.0
            + _barline_stroke(style) * _BARLINE_THICK_RATIO / 2,
        )
    return connector, connector - stem_gap, repeat_x


def _draw_staff_bracket(
    scene: PublicationScene,
    left: float,
    top: float,
    bottom: float,
    width: float,
    *,
    tip: float,
) -> None:
    right = left + width
    rise = width * _STAFF_BRACKET_HOOK_RISE
    shoulder = width * 0.25
    reach = tip - right
    path = (
        f"M {left:g} {top:g} "
        f"C {right:g} {top:g} {right + 0.58 * reach:g} {top - 0.23 * rise:g} "
        f"{tip:g} {top - rise:g} "
        f"C {tip - 0.18 * reach:g} {top - 0.35 * rise:g} "
        f"{right + 0.24 * reach:g} {top + 0.12 * shoulder:g} "
        f"{right:g} {top + shoulder:g} "
        f"V {bottom - shoulder:g} "
        f"C {right + 0.24 * reach:g} {bottom - 0.12 * shoulder:g} "
        f"{tip - 0.18 * reach:g} {bottom + 0.35 * rise:g} "
        f"{tip:g} {bottom + rise:g} "
        f"C {right + 0.58 * reach:g} {bottom + 0.23 * rise:g} "
        f"{right:g} {bottom:g} {left:g} {bottom:g} Z"
    )
    scene.add(
        SceneNode(
            "path",
            {"class": "system-bracket group-brace", "d": path, "fill": "#171717"},
            geometry_bbox=BBox(
                left,
                top - rise,
                tip - left,
                bottom - top + 2 * rise,
            ),
            ink_boxes=(
                BBox(left, top, width, bottom - top),
                BBox(left, top - rise, tip - left, rise + shoulder),
                BBox(left, bottom - shoulder, tip - left, rise + shoulder),
            ),
        )
    )


def _draw_staff_brace(
    scene: PublicationScene, left: float, top: float, bottom: float, width: float
) -> None:
    """Draw a pointed flower brace facing the common vertical system line."""
    if width <= 0 or bottom <= top:
        return
    h = bottom - top

    def point(x: float, y: float) -> str:
        return f"{left + x * width:g} {top + y * h:g}"

    path = (
        f"M {point(1, 0)} "
        f"C {point(0.37, 0.035)} {point(0, 0.09)} {point(0, 0.15)} "
        f"C {point(0, 0.23)} {point(0.59, 0.33)} {point(0.59, 0.41)} "
        f"C {point(0.59, 0.45)} {point(0.28, 0.48)} {point(0, 0.50)} "
        f"C {point(0.28, 0.52)} {point(0.59, 0.55)} {point(0.59, 0.59)} "
        f"C {point(0.59, 0.67)} {point(0, 0.77)} {point(0, 0.85)} "
        f"C {point(0, 0.91)} {point(0.37, 0.965)} {point(1, 1)} "
        f"C {point(0.65, 0.965)} {point(0.36, 0.913)} {point(0.36, 0.875)} "
        f"C {point(0.36, 0.813)} {point(1, 0.72)} {point(1, 0.63)} "
        f"C {point(1, 0.57)} {point(0.49, 0.52)} {point(0.16, 0.50)} "
        f"C {point(0.49, 0.48)} {point(1, 0.43)} {point(1, 0.37)} "
        f"C {point(1, 0.28)} {point(0.36, 0.187)} {point(0.36, 0.125)} "
        f"C {point(0.36, 0.087)} {point(0.65, 0.035)} {point(1, 0)} Z"
    )
    scene.add(
        SceneNode(
            "path",
            {"class": "system-brace", "d": path, "fill": "#171717"},
            geometry_bbox=BBox(left, top, width, h),
        )
    )


def _part_name(parts: list[list[JianpuScore]], index: int) -> str:
    return next(
        (score.part_name for score in parts[index] if score.part_name),
        f"声部 {index + 1}",
    )


def _normalized_part_name(name: str) -> str:
    """Normalize common multi-staff suffixes before automatic grouping."""
    normalized, _ = split_staff_name(name)
    return re.sub(r"\s+", " ", normalized).strip().casefold()


def _part_groups(parts: list[list[JianpuScore]]) -> list[tuple[int, int]]:
    """Explicit IDs take precedence over names. Zero always breaks a group."""
    groups: list[tuple[int, int]] = []
    previous = None
    for i, pages in enumerate(parts):
        group = pages[0].part_group
        key = (
            group if group is not None else _normalized_part_name(_part_name(parts, i))
        )
        if group == 0 or key == "voice":
            previous = None
            continue
        if key == previous:
            groups[-1] = (groups[-1][0], i + 1)
        else:
            groups.append((i, i + 1))
        previous = key
    return groups


def _staff_brace_groups(
    parts: list[list[JianpuScore]], groups: list[tuple[int, int]]
) -> set[tuple[int, int]]:
    """A mixed group has a square bracket plus a brace for each repeated label."""
    braces = set()
    for start, end in groups:
        first = start
        for i in range(start + 1, end + 1):
            if i == end or _normalized_part_name(
                _part_name(parts, i)
            ) != _normalized_part_name(_part_name(parts, first)):
                if i - first > 1:
                    braces.add((first, i))
                first = i
    return braces


def _opening_edges(
    part_count: int,
    brace_groups: set[tuple[int, int]],
    brackets: list[tuple[int, int]],
    positions: tuple[float, float, float],
) -> list[float]:
    brace_left, stem_x, connector_x = positions
    edges = [
        brace_left
        if any(first == i for first, _ in brace_groups)
        else stem_x
        if any(first <= i < end for first, end in brackets)
        else connector_x
        for i in range(part_count)
    ]
    return edges
