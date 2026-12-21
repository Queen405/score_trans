"""符杠高度、附点和增时线对数字墨迹边界的影响。"""

from __future__ import annotations

import math
from fractions import Fraction

from ....domain.notation.jianpu_tokens import dotted_duration, tuplet_normal_notes
from ....models.score import Event
from .geometry_types import (
    InkBox,
    MarkLayout,
    PitchLayout,
    _chord_rhythm_scale,
    _chorded,
)
from .mark_graphics import mark_graphic_box, mark_style
from .style import PublicationStyle
from .text_metrics import _note_box, _translated


def triplet_fragment(event: Event) -> bool:
    """只将可精确表示成单个三连音成员的分数音显示为局部三连音。"""
    if (
        event.tuplet_id
        or event.tuplet_count
        or event.tuplet_spans
        or event.kind != "note"
    ):
        return False
    duration = event.duration
    return (duration.numerator == 1 and duration.denominator in (3, 6, 12, 24)) or (
        duration.denominator == 3 and duration.numerator in (2, 4)
    )


def _rhythm_line_count(event: Event) -> int:
    if event.kind == "extension" or event.measure_rest:
        return 0
    duration = event.duration
    if triplet_fragment(event):
        duration *= Fraction(3, 2)
    elif event.tuplet_count:
        normal_count = event.tuplet_normal_count or tuplet_normal_notes(
            event.tuplet_count
        )
        if normal_count != event.tuplet_count:
            duration *= Fraction(event.tuplet_count, normal_count)
    count = 0
    unit = Fraction(1)
    while duration > 0 and duration < unit and count < 4:
        count += 1
        unit /= 2
    return count


def _rhythm_bottom_from_note_bottom(
    event: Event, note_bottom: float, style: PublicationStyle
) -> float:
    rhythm_lines = _rhythm_line_count(event)
    if not rhythm_lines:
        return note_bottom
    return (
        note_bottom
        + style.rhythm_line_gap
        + (rhythm_lines - 1) * style.rhythm_line_level_step
        + style.rhythm_line_stroke_width / 2
    )


def _low_octave_first_center(
    event: Event,
    row_note_bottom: float,
    beam_note_bottom: float | None,
    style: PublicationStyle,
) -> float:
    """Place low-octave dots below their note or the shared rhythm lines."""
    dot_scale = style.chord_octave_dot_scale if _chorded(event) else 1.0
    dot_radius = style.octave_dot_radius * dot_scale
    base = row_note_bottom
    if beam_note_bottom is not None and _rhythm_line_count(event):
        base = _rhythm_bottom_from_note_bottom(event, beam_note_bottom, style)
    clearance = (
        style.chord_attachment_clearance if _chorded(event) else style.event_clearance
    )
    return base + clearance + dot_radius


def _is_dotted_quarter_rest(event: Event) -> bool:
    return (
        event.kind == "rest"
        and not event.measure_rest
        and event.dotted > 0
        and event.duration == dotted_duration(Fraction(1), event.dotted)
    )


def _duration_extension_count(event: Event) -> int:
    if event.measure_rest:
        return 0
    return (
        0 if _is_dotted_quarter_rest(event) else max(0, math.ceil(event.duration) - 1)
    )


def dotted_right(
    event: Event, style: PublicationStyle, horizontal_right: float
) -> float:
    rhythm_scale = _chord_rhythm_scale(event, style)
    if event.dotted:
        horizontal_right = max(
            horizontal_right,
            style.duration_mark_offset * rhythm_scale
            + (event.dotted - 1) * style.rhythm_dot_step * rhythm_scale
            + style.rhythm_dot_radius * rhythm_scale,
        )
    return horizontal_right


def tremolo_layouts(
    event: Event, rows: tuple[PitchLayout, ...], style: PublicationStyle, role: str
) -> list[MarkLayout]:
    """所有轮指共用数字和附点的右边界，纵向只跟随各自数字。"""
    boxes = [row.note_box for row in rows] or [_note_box("0", style)]
    right = dotted_right(event, style, max(box.right for box in boxes))
    drawing = mark_style("tremolo", style, chord=len(rows) > 1)
    size = drawing.note_size
    bounds = mark_graphic_box("tremolo", drawing)
    x = right + size * 0.10
    ink = InkBox(bounds.x, bounds.y, bounds.x + bounds.width, bounds.y + bounds.height)
    layouts = []
    for box in boxes:
        y = (box.top + box.bottom) / 2 + 0.14 * size
        layouts.append(MarkLayout("tremolo", role, x, y, _translated(ink, x, y)))
    return layouts


def _duration_extension_start(
    event: Event, style: PublicationStyle, rows: tuple[PitchLayout, ...]
) -> float:
    start = _after_dots(event, style)
    if "tremolo" in (
        *event.ornaments,
        *event.technical,
        *event.articulations,
        event.articulation,
    ):
        # 连音组内的增时线与数字共用一个排版槽，需让出轮指宽度。
        right = tremolo_layouts(event, rows, style, "ornament")[0].ink_box.right
        start = max(
            start, right + style.duration_dot_clearance + style.stroke_width / 2
        )
    return start


def _after_dots(event: Event, style: PublicationStyle) -> float:
    scale = style.chord_rhythm_scale if _chorded(event) else 1.0
    if not event.dotted:
        return style.duration_mark_offset
    return (
        style.duration_mark_offset * scale
        + max(0, event.dotted - 1) * style.rhythm_dot_step * scale
        + style.rhythm_dot_radius * scale
        + style.duration_dot_clearance * scale
    )


def duration_extension_y(style: PublicationStyle) -> float:
    """Centre sustain dashes on the ink band of a regular score digit."""
    digit = _note_box("0", style)
    return (digit.top + digit.bottom) / 2
