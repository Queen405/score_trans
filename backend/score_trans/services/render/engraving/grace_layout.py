"""在主音两侧测量倚音。组内音符共用同一缩放比例。"""

from __future__ import annotations

import math
from dataclasses import replace
from fractions import Fraction

from ....models.score import Event, GracePosition
from .geometry_types import GraceLayout, GraceNoteLayout, InkBox
from .pitch_layout import pitch_layouts
from .style import PublicationStyle
from .text_metrics import _translated


def grace_style(style: PublicationStyle) -> PublicationStyle:
    scale = 0.7
    size = style.note_size * scale
    return replace(
        style,
        note_size=size,
        accidental_size=style.accidental_size * scale,
        accidental_clearance=style.accidental_clearance * scale,
        octave_dot_radius=style.octave_dot_radius * scale,
        rhythm_dot_step=style.rhythm_dot_step * scale,
        event_clearance=style.event_clearance * scale,
        rhythm_line_gap=size * 0.12,
        rhythm_line_stroke_width=max(0.8, size * 0.08),
    )


def _host_edges(event: Event, style: PublicationStyle) -> tuple[float, float, float]:
    main_rows = pitch_layouts(event, style)
    main_left = min(
        (
            box.left
            for row in main_rows
            for box in (row.note_box, row.accidental_box)
            if box is not None
        ),
        default=-style.note_size / 2,
    )
    main_right = max((row.note_box.right for row in main_rows), default=0.0)
    shoulder = min((row.note_box.top for row in main_rows), default=-style.note_size)
    return main_left, main_right, shoulder


def grace_layout(
    event: Event, style: PublicationStyle, position: GracePosition
) -> GraceLayout | None:
    pitches = event.grace_before if position == "before" else event.grace_after
    if not pitches or event.kind != "note":
        return None
    small_style = grace_style(style)
    em = small_style.note_size
    main_left, main_right, shoulder = _host_edges(event, style)
    grace_events = [
        Event(kind="note", duration=Fraction(1, 2), pitches=[pitch])
        for pitch in pitches
    ]
    rows = [pitch_layouts(grace_event, small_style)[0] for grace_event in grace_events]
    beam_top = max(row.note_box.bottom for row in rows) + small_style.rhythm_line_gap
    beam_bottom = beam_top + small_style.rhythm_line_stroke_width

    cursor = 0.0
    notes: list[GraceNoteLayout] = []
    group_box: InkBox | None = None
    note_left = math.inf
    note_right = -math.inf
    for grace_event, row in zip(grace_events, rows, strict=True):
        # Low octave dots belong below the shared line, even when the lowest
        # digit edge in the group came from a different grace note.
        if row.pitch.octave < 0 and row.octave_boxes:
            shift = max(
                0.0, beam_bottom + small_style.event_clearance - row.octave_boxes[0].top
            )
            row = replace(
                row,
                octave_boxes=tuple(
                    _translated(box, 0.0, shift) for box in row.octave_boxes
                ),
            )
        box = row.note_box
        if row.accidental_box is not None:
            box = box.union(row.accidental_box)
        for dot in row.octave_boxes:
            box = box.union(dot)
        x = cursor - box.left
        placed = _translated(box, x, 0.0)
        notes.append(GraceNoteLayout(grace_event, row, x))
        group_box = placed if group_box is None else group_box.union(placed)
        note_left = min(note_left, x + row.note_box.left, x - em * 0.28)
        note_right = max(note_right, x + row.note_box.right, x + em * 0.28)
        cursor += box.width + em * 0.12
    assert group_box is not None
    beam = InkBox(note_left, beam_top, note_right, beam_bottom)
    group_box = group_box.union(beam)
    is_before = position == "before"
    side_gap = em * 0.2
    offset_x = (
        main_left - side_gap - group_box.right
        if is_before
        else main_right + side_gap - group_box.left
    )
    nearest = notes[-1] if is_before else notes[0]
    dot_gap = em * 0.16 if nearest.row.pitch.octave < 0 else 0.0
    baseline = shoulder - em * 0.18 - group_box.bottom - dot_gap
    start_x = offset_x + nearest.x
    start_y = baseline + group_box.bottom + dot_gap
    direction = 1.0 if is_before else -1.0
    connector_points = (
        (start_x, start_y),
        (start_x, start_y + em * 0.21),
        (start_x + em * 0.17 * direction, start_y + em * 0.38),
        (start_x + em * 0.38 * direction, start_y + em * 0.38),
    )
    connector_width = max(0.8, em * 0.07)
    xs = [point[0] for point in connector_points]
    ys = [point[1] for point in connector_points]
    half_stroke = connector_width / 2
    connector_box = InkBox(
        min(xs) - half_stroke,
        min(ys) - half_stroke,
        max(xs) + half_stroke,
        max(ys) + half_stroke,
    )
    return GraceLayout(
        tuple(notes),
        small_style,
        offset_x,
        baseline,
        _translated(beam, offset_x, baseline),
        connector_points,
        connector_width,
        _translated(group_box, offset_x, baseline).union(connector_box),
    )
