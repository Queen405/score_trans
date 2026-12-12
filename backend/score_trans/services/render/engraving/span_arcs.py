"""从音符和和弦的实际边界取得连线端点，延音线还需避开演奏记号。"""

from __future__ import annotations

from dataclasses import dataclass, replace

from .arc_geometry import TIE_BOW_RISE_RATIO, note_arc
from .attachments import note_attachment_top, slur_attachment_top
from .geometry_types import InkBox
from .layout_types import _Anchor
from .mark_layout import arc_endpoint_inset, mark_layouts
from .pitch_layout import pitch_layouts
from .scene import BBox
from .style import PublicationStyle


def _tie_marks_at_endpoint(anchor: _Anchor, style: PublicationStyle) -> list[InkBox]:
    event = anchor.event
    if not (
        event.articulation or event.articulations or event.ornaments or event.technical
    ):
        return []
    return [
        InkBox(
            anchor.x + mark.ink_box.left,
            anchor.y + mark.ink_box.top,
            anchor.x + mark.ink_box.right,
            anchor.y + mark.ink_box.bottom,
        )
        for mark in mark_layouts(event, style, pitch_rows=anchor.pitch_rows)
    ]


def _endpoint_y(
    anchor: _Anchor, index: int | None, kind: str, style: PublicationStyle
) -> float:
    if index is None and kind == "tie":
        top = note_attachment_top(anchor.event, style, pitch_rows=anchor.pitch_rows)
    elif index is None:
        top = (
            anchor.attachment_top
            if anchor.attachment_top is not None
            else slur_attachment_top(anchor.event, style, pitch_rows=anchor.pitch_rows)
        )
    else:
        rows = anchor.pitch_rows or pitch_layouts(anchor.event, style)
        row = rows[index]
        top = min(
            row.note_box.top,
            min((dot.top for dot in row.octave_boxes), default=row.note_box.top),
        )
        if row.accidental_box is not None:
            top = min(top, row.accidental_box.top)
    return anchor.y + top - style.note_size * 0.1


@dataclass(frozen=True, slots=True)
class _ArcEnd:
    anchor: _Anchor
    y: float
    inset: float
    continued: bool


def _clear_tie(
    first: _ArcEnd, last: _ArcEnd, style: PublicationStyle
) -> tuple[_ArcEnd, _ArcEnd]:
    start, end = first.anchor, last.anchor
    start_y, end_y = first.y, last.y
    start_inset, end_inset = first.inset, last.inset
    continuation_start, continuation = first.continued, last.continued
    highest_endpoint = (
        start_y
        if continuation
        else end_y
        if continuation_start
        else min(start_y, end_y)
    )
    band_top = highest_endpoint - style.note_size * TIE_BOW_RISE_RATIO
    gap = style.note_size * 0.035
    start_marks = [] if continuation_start else _tie_marks_at_endpoint(start, style)
    end_marks = [] if continuation else _tie_marks_at_endpoint(end, style)
    left = start.x + start_inset
    right = end.x - end_inset
    safe_left = max(
        (
            box.right + gap
            for box in start_marks
            if box.top <= start_y + gap and box.bottom >= band_top - gap
        ),
        default=left,
    )
    safe_right = min(
        (
            box.left - gap
            for box in end_marks
            if box.top <= end_y + gap and box.bottom >= band_top - gap
        ),
        default=right,
    )
    safe_left, safe_right = max(left, safe_left), min(right, safe_right)
    minimum_span = min(right - left, style.note_size * 0.40)
    if safe_right - safe_left >= minimum_span:
        start_inset, end_inset = safe_left - start.x, end.x - safe_right
    else:
        # 剩余宽度太窄时整体抬高延音线，保留可辨认的弧长。
        clear_y = min(
            (
                box.top - gap
                for boxes, endpoint in (
                    (start_marks, start_y),
                    (end_marks, end_y),
                )
                for box in boxes
                if box.top <= endpoint + gap and box.left < right and box.right > left
            ),
            default=highest_endpoint,
        )
        start_y = min(start_y, clear_y)
        end_y = min(end_y, clear_y)

    return replace(first, y=start_y, inset=start_inset), replace(
        last, y=end_y, inset=end_inset
    )


def arc_path(
    kind: str,
    start: _Anchor,
    end: _Anchor,
    style: PublicationStyle,
    *,
    continuation: bool,
    continuation_start: bool,
    chord_tone: tuple[int, int] | None,
    row_top: float | None,
) -> tuple[str, BBox]:
    if continuation and continuation_start:
        start_y = (
            row_top - style.note_size * 0.1
            if row_top is not None
            else _endpoint_y(start, None, kind, style)
        )
        end_y = start_y
    else:
        start_y = (
            0.0
            if continuation_start
            else _endpoint_y(start, chord_tone[0] if chord_tone else None, kind, style)
        )
        end_y = (
            0.0
            if continuation
            else _endpoint_y(end, chord_tone[1] if chord_tone else None, kind, style)
        )
    start_inset = 0.0 if continuation_start else arc_endpoint_inset(start.event, style)
    end_inset = 0.0 if continuation else arc_endpoint_inset(end.event, style)

    first = _ArcEnd(start, start_y, start_inset, continuation_start)
    last = _ArcEnd(end, end_y, end_inset, continuation)
    if kind == "tie":
        first, last = _clear_tie(first, last, style)
    return note_arc(
        start.x + first.inset,
        first.y,
        end.x - last.inset,
        last.y,
        style.note_size,
        from_previous_row=continuation_start,
        to_next_row=continuation,
        bow=kind == "tie",
    )
