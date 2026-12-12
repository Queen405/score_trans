"""和弦各音高、临时变音和八度点的相对坐标。"""

from __future__ import annotations

import math

from ....models.score import Event, JianpuPitch
from .duration_layout import _low_octave_first_center, _rhythm_line_count
from .fonts import ACCIDENTAL_FONT_WEIGHT, FontFace
from .geometry_types import InkBox, PitchLayout, _chord_box, _chord_rhythm_scale
from .style import PublicationStyle
from .text_metrics import _centered_text_box, _note_box, _translated


def _accidental_glyph(
    accidental: str, style: PublicationStyle, *, chorded: bool
) -> tuple[InkBox, float, FontFace]:
    # Bravura's flat has a clearer stem. Its glyph is shorter per em,
    # so match its ink height to the other accidentals.
    size = style.accidental_size
    face: FontFace = "text"
    if accidental == "♭":
        size *= 1.45
        face = "music"
    box = _centered_text_box(accidental, size, ACCIDENTAL_FONT_WEIGHT, font=face)
    if chorded:
        box = _chord_box(box, style)
    scale = style.accidental_width_scale
    return InkBox(box.left * scale, box.top, box.right * scale, box.bottom), size, face


def pitch_layouts(event: Event, style: PublicationStyle) -> tuple[PitchLayout, ...]:
    """Return pitch rows with attachment-aware vertical spacing."""

    pitches = sorted(event.pitches, key=lambda pitch: pitch.rank, reverse=True)
    if not pitches:
        return ()

    # Align the lowest chord tone with the event baseline; stack higher tones
    # above it. Centering the whole chord moved its bottom tone below other
    # notes at the same rhythmic position.
    chorded = len(pitches) > 1
    layer_gap = (
        style.chord_layer_gaps[len(pitches) - 2]
        if chorded and len(pitches) - 2 < len(style.chord_layer_gaps)
        else style.chord_layer_gap
        if chorded
        else style.chord_gap
    )
    dot_scale = style.chord_octave_dot_scale if chorded else 1.0
    clearance = style.chord_attachment_clearance if chorded else style.event_clearance
    offsets = [-(len(pitches) - index - 1) * layer_gap for index in range(len(pitches))]

    def build(row_offsets: list[float]) -> list[PitchLayout]:
        note_boxes = []
        for pitch, row_y in zip(pitches, row_offsets, strict=True):
            box = _note_box(str(max(0, min(7, pitch.degree))), style)
            if chorded:
                box = _chord_box(box, style)
            note_boxes.append(_translated(box, 0.0, row_y))
        note_bottom = max(box.bottom for box in note_boxes)
        layouts: list[PitchLayout] = []
        for pitch, row_y, note_box in zip(
            pitches, row_offsets, note_boxes, strict=True
        ):
            accidental_box = None
            accidental = _accidental_text(pitch)
            if accidental:
                glyph_box, _, _ = _accidental_glyph(accidental, style, chorded=chorded)
                accidental_box = _translated(
                    glyph_box,
                    note_box.left - style.accidental_clearance - glyph_box.right,
                    note_box.top + note_box.height * 0.55 - glyph_box.bottom,
                )
            octave_boxes: list[InkBox] = []
            if pitch.octave:
                direction = -1 if pitch.octave > 0 else 1
                if direction < 0:
                    first_center = (
                        note_box.top - clearance - style.octave_dot_radius * dot_scale
                    )
                else:
                    first_center = _low_octave_first_center(
                        event,
                        note_box.bottom,
                        note_bottom if len(layouts) == len(pitches) - 1 else None,
                        style,
                    )
                for dot_index in range(abs(pitch.octave)):
                    cy = (
                        first_center
                        + direction * dot_index * style.rhythm_dot_step * dot_scale
                    )
                    radius = style.octave_dot_radius * dot_scale
                    octave_boxes.append(
                        InkBox(-radius, cy - radius, radius, cy + radius)
                    )
            layouts.append(
                PitchLayout(
                    pitch, row_y, note_box, accidental_box, tuple(octave_boxes), chorded
                )
            )
        low_octave_rows = sorted(
            enumerate(layouts),
            key=lambda item: item[1].y,
        )
        previous_bottom = -math.inf
        for layout_index, layout in low_octave_rows:
            if layout.pitch.octave >= 0:
                continue
            boxes = list(layout.octave_boxes)
            if not boxes:
                continue
            first_center = (boxes[0].top + boxes[0].bottom) / 2
            shift = max(
                0.0,
                previous_bottom + style.rhythm_dot_step * dot_scale - first_center,
            )
            if shift:
                boxes = [
                    InkBox(box.left, box.top + shift, box.right, box.bottom + shift)
                    for box in boxes
                ]
            previous_bottom = max(box.bottom for box in boxes)
            layouts[layout_index] = PitchLayout(
                layout.pitch,
                layout.y,
                layout.note_box,
                layout.accidental_box,
                tuple(boxes),
                layout.chorded,
            )
        return layouts

    for index in range(1, len(pitches)):
        current = build(offsets)
        previous_bottom = current[index - 1].note_box.bottom
        for box in (
            current[index - 1].accidental_box,
            *current[index - 1].octave_boxes,
        ):
            if box is not None:
                previous_bottom = max(previous_bottom, box.bottom)
        current_top = current[index].note_box.top
        accidental_box = current[index].accidental_box
        if accidental_box is not None:
            current_top = min(current_top, accidental_box.top)
        for box in current[index].octave_boxes:
            current_top = min(current_top, box.top)
        required = previous_bottom + clearance - current_top
        if required > 0:
            for shift_index in range(index):
                offsets[shift_index] -= required

    layouts = list(build(offsets))
    if not _rhythm_line_count(event):
        for index in range(1, len(layouts)):
            previous = layouts[index - 1]
            previous_bottom = previous.note_box.bottom
            for box in (previous.accidental_box, *previous.octave_boxes):
                if box is not None:
                    previous_bottom = max(previous_bottom, box.bottom)
            current = layouts[index]
            current_top = current.note_box.top
            if current.accidental_box is not None:
                current_top = min(current_top, current.accidental_box.top)
            for box in current.octave_boxes:
                current_top = min(current_top, box.top)
            required = previous_bottom + clearance - current_top
            if required <= 0:
                continue
            for shift_index in range(index):
                shifted = layouts[shift_index]
                layouts[shift_index] = PitchLayout(
                    shifted.pitch,
                    shifted.y - required,
                    _translated(shifted.note_box, 0.0, -required),
                    (
                        _translated(shifted.accidental_box, 0.0, -required)
                        if shifted.accidental_box is not None
                        else None
                    ),
                    tuple(
                        _translated(box, 0.0, -required) for box in shifted.octave_boxes
                    ),
                    shifted.chorded,
                )
    return tuple(layouts)


_ACCIDENTAL_RENDER_GLYPH = {"#": "♯", "b": "♭", "n": "♮"}


def _accidental_text(pitch: JianpuPitch) -> str:
    if pitch.accidental_text:
        return _ACCIDENTAL_RENDER_GLYPH.get(
            pitch.accidental_text, pitch.accidental_text
        )
    value = pitch.accidental
    values = {
        2: "𝄪",
        1: "♯",
        0.5: "↑",
        -0.5: "↓",
        -1: "♭",
        -2: "𝄫",
    }
    return values.get(float(value), "" if value == 0 else f"{float(value):+g}")


def duration_dot_boxes(event: Event, style: PublicationStyle) -> tuple[InkBox, ...]:
    scale = _chord_rhythm_scale(event, style)
    radius = style.rhythm_dot_radius * scale
    rows = pitch_layouts(event, style)
    centres = (
        [(row.note_box.top + row.note_box.bottom) / 2 for row in rows]
        if len(rows) > 1
        else [-style.note_size * (7 / 30)]
    )
    return tuple(
        InkBox(cx - radius, cy - radius, cx + radius, cy + radius)
        for cy in centres
        for index in range(event.dotted)
        for cx in [
            style.duration_mark_offset * scale + index * style.rhythm_dot_step * scale
        ]
    )
