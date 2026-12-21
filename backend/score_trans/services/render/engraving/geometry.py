"""汇总单个事件的可见图元和占用范围。"""

from __future__ import annotations

from ....models.score import Event
from .attachments import _lyric_baseline, dynamic_layout
from .duration_layout import (
    _duration_extension_count,
    _duration_extension_start,
    _rhythm_bottom_from_note_bottom,
    _rhythm_line_count,
    duration_extension_y,
)
from .geometry_types import EventLayout, InkBox, PitchLayout, VisualPart
from .grace_layout import grace_layout
from .mark_layout import mark_layouts
from .pitch_layout import duration_dot_boxes, pitch_layouts
from .scene import BBox
from .style import PublicationStyle
from .text_metrics import _empty_box, _note_box, _translated, lyric_text_box


def _main_glyphs(
    style: PublicationStyle,
    pitch_rows: tuple[PitchLayout, ...],
) -> list[VisualPart]:
    if pitch_rows:
        return [VisualPart("note", row.note_box) for row in pitch_rows]
    return [VisualPart("note", _note_box("0", style))]


def measure_event_layout(
    event: Event,
    style: PublicationStyle,
    *,
    subtext_offset: float = 0.0,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> EventLayout:
    """Measure every visible event component with one conservative geometry pass."""

    if event.kind == "extension":
        cy = duration_extension_y(style)
        half_width = style.extension_line_length / 2
        half_height = style.stroke_width / 2
        box = InkBox(-half_width, cy - half_height, half_width, cy + half_height)
        return EventLayout(box, (VisualPart("extension-line", box),))

    if pitch_rows is None:
        pitch_rows = pitch_layouts(event, style)
    parts = _main_glyphs(style, pitch_rows)

    box = _empty_box()
    for part in parts:
        box = box.union(part.ink_box)

    for row in pitch_rows:
        if row.accidental_box is not None:
            parts.append(VisualPart("accidental", row.accidental_box))
            box = box.union(row.accidental_box)
        for dot_box in row.octave_boxes:
            parts.append(VisualPart("octave-dot", dot_box))
            box = box.union(dot_box)

    if len(pitch_rows) > 1 and (event.tie_start or event.tie_stop):
        # Independent short arcs above each chord tone; reserve their outer
        # top envelope without treating the whole span as one wide event.
        top = min(row.note_box.top for row in pitch_rows)
        box = box.union(InkBox(0, top - 5.0, 0, top))

    extensions = _duration_extension_count(event)
    if extensions:
        left = _duration_extension_start(event, style, pitch_rows)
        right = (
            left
            + (extensions - 1) * style.extension_line_step
            + style.extension_line_length
        )
        cy = duration_extension_y(style)
        half_height = style.stroke_width / 2
        dash = InkBox(left, cy - half_height, right, cy + half_height)
        box = box.union(dash)
        parts.append(VisualPart("extension-line", dash))
    for dot_box in duration_dot_boxes(event, style):
        box = box.union(dot_box)
        parts.append(VisualPart("rhythm-dot", dot_box))

    chord_bottom = max((row.note_box.bottom for row in pitch_rows), default=0.0)
    attachment_bottom = chord_bottom
    for row in pitch_rows:
        for dot_box in row.octave_boxes:
            attachment_bottom = max(attachment_bottom, dot_box.bottom)
    rhythm_lines = _rhythm_line_count(event)
    if rhythm_lines:
        rhythm_bottom = _rhythm_bottom_from_note_bottom(event, chord_bottom, style)
        # A rhythm line is a span shared across a run of events, not the ink of
        # a single event. Reserving its side extent as per-event horizontal width
        # would double-count the span and inflate the minimum gap between two
        # beamed notes; the horizontal floor comes from the digit ink plus
        # event_clearance instead. Only the vertical reservation is kept here so
        # lyrics, dynamics and low octave dots still clear the lines.
        box = InkBox(box.left, box.top, box.right, max(box.bottom, rhythm_bottom))
    if event.lyric:
        lyric_baseline = (
            _lyric_baseline(event, style, pitch_rows=pitch_rows) + subtext_offset
        )
        lyric_box = _translated(
            lyric_text_box(event.lyric, style.lyric_size, melisma=event.tie_start),
            0.0,
            lyric_baseline,
        )
        parts.append(VisualPart("lyric", lyric_box))
        box = box.union(lyric_box)
    # Other verses' lyrics are rendered as text blocks (not event lyric
    # parts), but their horizontal extent must still participate in
    # collision detection so that wide multi-verse lyrics (e.g. English
    # verse 2 alongside Chinese verse 1) get enough note spacing.
    for verse, text in (event.lyrics or {}).items():
        if verse == 1 or not text:
            continue
        box = box.union(lyric_text_box(text, style.lyric_size, melisma=event.tie_start))
    if dynamic := dynamic_layout(event, style, pitch_rows=pitch_rows):
        parts.append(VisualPart("dynamic", dynamic.ink_box))
        box = box.union(dynamic.ink_box)

    for position in ("before", "after"):
        grace = grace_layout(event, style, position)
        if grace is not None:
            parts.append(VisualPart("grace", grace.ink_box))
            box = box.union(grace.ink_box)

    for mark in mark_layouts(event, style, pitch_rows=pitch_rows):
        parts.append(VisualPart("mark", mark.ink_box))
        box = box.union(mark.ink_box)
    return EventLayout(box, tuple(parts))


def measure_event_ink(
    event: Event,
    style: PublicationStyle,
    *,
    subtext_offset: float = 0.0,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> InkBox:
    return measure_event_layout(
        event, style, subtext_offset=subtext_offset, pitch_rows=pitch_rows
    ).ink_box


def notation_ink(layout: EventLayout, boxes: tuple[BBox, ...]) -> tuple[BBox, ...]:
    """Exclude below-staff text from the obstacles for upper arcs."""
    return tuple(
        box
        for part, box in zip(layout.parts, boxes, strict=True)
        if part.role not in {"dynamic", "lyric"}
    )
