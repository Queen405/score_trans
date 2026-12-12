"""计算力度、歌词、连线相对音符的附着位置。"""

from __future__ import annotations

from ....models.score import Event
from .duration_layout import _rhythm_bottom_from_note_bottom, _rhythm_line_count
from .fonts import DYNAMIC_FONT_WEIGHT, FontFace, font_registry
from .geometry_types import _DYNAMIC_GLYPHS, DynamicLayout, InkBox, PitchLayout
from .mark_layout import _arc_adjacent_mark, mark_layouts
from .pitch_layout import pitch_layouts
from .style import PublicationStyle
from .text_metrics import _centered_text_box


def _event_attachment_bottom(
    event: Event,
    style: PublicationStyle,
    *,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> float:
    rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows
    note_bottom = max((row.note_box.bottom for row in rows), default=0.0)
    attachment_bottom = note_bottom
    for row in rows:
        for box in row.octave_boxes:
            attachment_bottom = max(attachment_bottom, box.bottom)
    rhythm_lines = _rhythm_line_count(event)
    if rhythm_lines:
        attachment_bottom = max(
            attachment_bottom,
            _rhythm_bottom_from_note_bottom(event, note_bottom, style),
        )
    return attachment_bottom


def dynamic_layout(
    event: Event,
    style: PublicationStyle,
    *,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> DynamicLayout | None:
    mark = event.dynamic
    if not mark:
        return None
    glyph = _DYNAMIC_GLYPHS.get(mark)
    font: FontFace = "music" if glyph is not None else "text"
    size = style.annotation_size
    scale_x = 1.0
    if glyph is not None:
        if "f" in mark:
            size *= 1.8
            if all(letter == "f" for letter in mark):
                scale_x = 1.05
        else:
            size *= 2.0
            scale_x = 0.93
    else:
        glyph = mark
    ink = _centered_text_box(glyph, size, DYNAMIC_FONT_WEIGHT, font=font)
    x_offset = -(ink.left + ink.right) * scale_x / 2
    rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows
    digit_bottom = max((row.note_box.bottom for row in rows), default=0.0)
    attachment_bottom = _event_attachment_bottom(event, style, pitch_rows=rows)
    top = attachment_bottom + (
        style.dynamic_clearance
        if attachment_bottom > digit_bottom
        else style.dynamic_digit_clearance
    )
    return DynamicLayout(
        glyph,
        size,
        font,
        scale_x,
        x_offset,
        top - ink.top,
        InkBox(
            ink.left * scale_x + x_offset,
            top,
            ink.right * scale_x + x_offset,
            top + ink.height,
        ),
    )


def _lyric_baseline(
    event: Event,
    style: PublicationStyle,
    *,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> float:
    if not event.lyric:
        return 44.0
    _left, lyric_top, _right, _bottom = font_registry().ink_bounds(
        event.lyric, style.lyric_size
    )
    absolute_gap = style.lyric_baseline_clearance is not None
    gap = 0.0 if absolute_gap else style.lyric_clearance
    baseline = max(
        44.0,
        _event_attachment_bottom(event, style, pitch_rows=pitch_rows) + gap - lyric_top,
    )
    if dynamic := dynamic_layout(event, style, pitch_rows=pitch_rows):
        baseline = max(
            baseline,
            dynamic.ink_box.bottom + gap - lyric_top,
        )
    return baseline + style.lyric_clearance if absolute_gap else baseline


def note_attachment_top(
    event: Event,
    style: PublicationStyle,
    *,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> float:
    """Top of the pitch, accidentals and octave dots."""
    rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows
    top = min((row.note_box.top for row in rows), default=-31.0)
    for row in rows:
        if row.accidental_box is not None:
            top = min(top, row.accidental_box.top)
        for dot in row.octave_boxes:
            top = min(top, dot.top)
    return top


def slur_attachment_top(
    event: Event,
    style: PublicationStyle,
    *,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> float:
    """Top of a slur endpoint, excluding marks that sit outside the slur."""
    rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows
    top = note_attachment_top(event, style, pitch_rows=rows)
    for layout in mark_layouts(event, style, pitch_rows=rows):
        if (
            layout.role == "technical"
            or layout.mark_id == "trill-mark"
            or _arc_adjacent_mark(event, layout.mark_id)
        ):
            continue
        top = min(top, layout.ink_box.top)
    return top
