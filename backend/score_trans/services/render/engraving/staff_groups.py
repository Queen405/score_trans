"""谱表分组与行首括号。连续谱表按来源身份和谱表编号判定归属。"""

from __future__ import annotations

import re

from ....domain.voices import (
    is_grand_staff_name,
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
        minimum_connector = max(minimum_connector, _staff_brace_offset(style) + 0.5)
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
    """Return contiguous groups of staves belonging to the same instrument."""
    count = len(parts)
    if count == 0:
        return []
    groups: list[tuple[int, int]] = []
    start = 0
    previous = _normalized_part_name(_part_name(parts, 0))
    previous_staff = _staff_number(parts[0])
    for index in range(1, count):
        current = _normalized_part_name(_part_name(parts, index))
        staff = _staff_number(parts[index])
        if current != previous or (
            staff == 1
            and previous_staff is not None
            and (previous_staff > 1 or is_grand_staff_name(current))
        ):
            groups.append((start, index))
            start = index
            previous = current
        previous_staff = staff
    groups.append((start, count))
    return groups


def _staff_number(pages: list[JianpuScore]) -> int | None:
    for score in pages:
        staff = score.part_staff or split_staff_name(score.part_name)[1]
        if staff and staff.isdigit():
            return int(staff)
    return None


def _staff_brace_groups(
    parts: list[list[JianpuScore]], groups: list[tuple[int, int]]
) -> set[tuple[int, int]]:
    braces = set()
    for start, end in groups:
        if end - start < 2:
            continue
        source_parts_by_page: dict[int, set[str]] = {}
        for pages in parts[start:end]:
            for score in pages:
                if score.musicxml_part_id:
                    source_parts_by_page.setdefault(score.page_index, set()).add(
                        score.musicxml_part_id
                    )
        if any(len(ids) > 1 for ids in source_parts_by_page.values()):
            continue
        staves = [_staff_number(pages) for pages in parts[start:end]]
        if None not in staves and len(set(staves)) == len(staves):
            braces.add((start, end))
        elif not source_parts_by_page and all(staff is None for staff in staves):
            # Older history stores only the displayed part name.
            if is_grand_staff_name(_part_name(parts, start)):
                braces.add((start, end))
    return braces
