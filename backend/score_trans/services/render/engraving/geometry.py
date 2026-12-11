from __future__ import annotations

import math
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache

from ....domain.jianpu_tokens import dotted_duration, tuplet_normal_notes
from ....domain.performance_marks import event_mark_ids, get_performance_mark
from ....models.score import Event, GracePosition, JianpuPitch
from .fonts import ACCIDENTAL_FONT_WEIGHT, DYNAMIC_FONT_WEIGHT, FontFace, font_registry
from .mark_graphics import ARPEGGIO_RENDERERS, mark_graphic_box
from .style import PublicationStyle


# SMuFL dynamics, drawn with the Bravura face already bundled with the renderer.
_DYNAMIC_GLYPHS = {
    "p": "\ue520",
    "pp": "\ue52b",
    "ppp": "\ue52a",
    "pppp": "\ue529",
    "mp": "\ue52c",
    "mf": "\ue52d",
    "f": "\ue522",
    "ff": "\ue52f",
    "fff": "\ue530",
    "ffff": "\ue531",
    "fp": "\ue534",
    "fz": "\ue535",
    "sf": "\ue536",
    "sfp": "\ue537",
    "sfz": "\ue539",
    "rfz": "\ue53c",
}


@dataclass(frozen=True, slots=True)
class InkBox:
    """A rectangle in coordinates relative to an event anchor."""

    left: float
    top: float
    right: float
    bottom: float

    @property
    def width(self) -> float:
        return max(0.0, self.right - self.left)

    @property
    def height(self) -> float:
        return max(0.0, self.bottom - self.top)

    def union(self, other: InkBox) -> InkBox:
        return InkBox(
            min(self.left, other.left),
            min(self.top, other.top),
            max(self.right, other.right),
            max(self.bottom, other.bottom),
        )


@dataclass(frozen=True, slots=True)
class VisualPart:
    role: str
    ink_box: InkBox


@dataclass(frozen=True, slots=True)
class EventLayout:
    ink_box: InkBox
    parts: tuple[VisualPart, ...]


@dataclass(frozen=True, slots=True)
class DynamicLayout:
    glyph: str
    size: float
    font: FontFace
    scale_x: float
    x_offset: float
    baseline: float
    ink_box: InkBox


@dataclass(frozen=True, slots=True)
class PitchLayout:
    pitch: JianpuPitch
    y: float
    note_box: InkBox
    accidental_box: InkBox | None
    octave_boxes: tuple[InkBox, ...]
    chorded: bool = False


def _chord_box(box: InkBox, style: PublicationStyle) -> InkBox:
    """Apply the publication chord profile to a regular relative ink box."""
    return InkBox(
        box.left * style.chord_scale_x,
        box.top * style.chord_scale_y,
        box.right * style.chord_scale_x,
        box.bottom * style.chord_scale_y,
    )


def _chorded(event: Event) -> bool:
    return len(event.pitches) > 1


def _chord_rhythm_scale(event: Event, style: PublicationStyle) -> float:
    return style.chord_rhythm_scale if _chorded(event) else 1.0


@dataclass(frozen=True, slots=True)
class MarkLayout:
    mark_id: str
    role: str
    x: float
    y: float
    ink_box: InkBox
    content_height: float | None = None


@dataclass(frozen=True, slots=True)
class GraceNoteLayout:
    event: Event
    row: PitchLayout
    x: float


@dataclass(frozen=True, slots=True)
class GraceLayout:
    notes: tuple[GraceNoteLayout, ...]
    style: PublicationStyle
    offset_x: float
    baseline: float
    rhythm_box: InkBox
    connector_points: tuple[
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
        tuple[float, float],
    ]
    connector_stroke_width: float
    ink_box: InkBox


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


def grace_layout(
    event: Event, style: PublicationStyle, position: GracePosition
) -> GraceLayout | None:
    pitches = event.grace_before if position == "before" else event.grace_after
    if not pitches or event.kind != "note":
        return None
    small_style = grace_style(style)
    em = small_style.note_size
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
    baseline = shoulder - em * 0.18 - group_box.bottom
    start_x = offset_x + (notes[-1] if is_before else notes[0]).x
    start_y = baseline + group_box.bottom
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


def _empty_box() -> InkBox:
    return InkBox(0.0, 0.0, 0.0, 0.0)


@lru_cache(maxsize=4096)
def _centered_text_box(
    value: str, size: float, weight: int = 400, *, font: FontFace = "text"
) -> InkBox:
    """Centred text ink box.

    Memoised: a real 561-measure score calls this 72k times with only 14
    distinct arguments. The cache is cleared alongside the font registry, since
    the result depends entirely on it.
    """
    registry = font_registry()
    left, top, right, bottom = registry.ink_bounds(value, size, weight, font=font)
    advance = registry.measure(value, size, weight, font=font)
    return InkBox(left - advance / 2, top, right - advance / 2, bottom)


def _note_box(value: str, style: PublicationStyle) -> InkBox:
    box = _centered_text_box(
        value, style.note_size, style.note_font_weight, font=style.note_font_face
    )
    width_scale = style.note_width_scale
    return InkBox(box.left * width_scale, box.top, box.right * width_scale, box.bottom)


@lru_cache(maxsize=4096)
def _left_aligned_text_box(value: str, size: float, weight: int = 500) -> InkBox:
    """Text ink box starting at the origin and extending rightward by advance.

    Used for left-aligned lyrics whose left edge sits at the note centre
    rather than being centred on it.
    """
    registry = font_registry()
    left, top, _right, bottom = registry.ink_bounds(value, size, weight)
    advance = registry.measure(value, size, weight)
    return InkBox(left, top, advance, bottom)


_EAST_ASIAN_RANGES = (
    (0x2E80, 0x9FFF),
    (0xF900, 0xFAFF),
    (0x20000, 0x2FA1F),
)
_LYRIC_PREFIX_PUNCTUATION = "([{（《〈「『【“‘"
_LYRIC_SUFFIX_PUNCTUATION = ",.!?;:!?！？；：，。、)]}）》〉」』】”’…—~"


def lyric_text_box(text: str, size: float, *, melisma: bool = False) -> InkBox:
    """Return a lyric's full ink box relative to its musical note anchor."""
    if melisma:
        return _left_aligned_text_box(text, size)
    registry = font_registry()
    if any(
        any(start <= ord(char) <= end for start, end in _EAST_ASIAN_RANGES)
        for char in text
    ):
        prefix = 0
        while prefix < len(text) and text[prefix] in _LYRIC_PREFIX_PUNCTUATION:
            prefix += 1
        suffix = len(text)
        while suffix > prefix and text[suffix - 1] in _LYRIC_SUFFIX_PUNCTUATION:
            suffix -= 1
        prefix_width = registry.measure(text[:prefix], size, 500)
        core_width = registry.measure(text[prefix:suffix], size, 500)
        left = -prefix_width - core_width / 2
        _ink_left, top, _ink_right, bottom = registry.ink_bounds(text, size, 500)
        advance = registry.measure(text, size, 500)
        return InkBox(left, top, left + advance, bottom)
    return _centered_text_box(text, size, 500)


def _translated(box: InkBox, x: float, y: float) -> InkBox:
    return InkBox(box.left + x, box.top + y, box.right + x, box.bottom + y)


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


def _below_right_anchors(
    event: Event, rows: tuple[PitchLayout, ...], style: PublicationStyle
) -> list[tuple[float, float]]:
    """Per-note (right, bottom) anchors for below-right marks.

    Every chord tone gets its own anchor at its note's bottom-right corner
    (octave dots below the note extend the bottom).
    """

    if not rows:
        rest_box = _note_box("0", style)
        anchors = [(rest_box.right, rest_box.bottom)]
    else:
        anchors = []
        for row in rows:
            bottom = row.note_box.bottom
            for dot_box in row.octave_boxes:
                bottom = max(bottom, dot_box.bottom)
            anchors.append((row.note_box.right, bottom))
    return anchors


_ARC_MARK_INSET_RATIO = 0.10
_ARC_ADJACENT_MARKS = frozenset({"accent", "staccato", "fermata", "trill-mark"})


def _arc_adjacent_mark(event: Event, mark_id: str) -> bool:
    return mark_id in _ARC_ADJACENT_MARKS and not (
        mark_id == "trill-mark" and (event.trill_start or event.trill_stop)
    )


def _arc_sides(event: Event) -> tuple[bool, bool]:
    return event.slur_start or event.tie_start, event.slur_stop or event.tie_stop


def arc_endpoint_inset(event: Event, style: PublicationStyle) -> float:
    """Move an arc endpoint slightly toward its span when a mark sits beside it."""
    starts, stops = _arc_sides(event)
    if starts == stops:
        return 0.0
    marks = event_mark_ids(
        [*event.articulations, *([event.articulation] if event.articulation else [])],
        event.ornaments,
        event.technical,
    )
    return (
        style.note_size * _ARC_MARK_INSET_RATIO
        if any(_arc_adjacent_mark(event, mark) for mark in marks)
        else 0.0
    )


def mark_layouts(
    event: Event,
    style: PublicationStyle,
    *,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> tuple[MarkLayout, ...]:
    rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows
    attachment_top = min((row.note_box.top for row in rows), default=-31.0)
    horizontal_left = min((row.note_box.left for row in rows), default=-7.0)
    horizontal_right = max((row.note_box.right for row in rows), default=7.0)
    for row in rows:
        if row.accidental_box is not None:
            attachment_top = min(attachment_top, row.accidental_box.top)
            horizontal_left = min(horizontal_left, row.accidental_box.left)
            horizontal_right = max(horizontal_right, row.accidental_box.right)
        for dot_box in row.octave_boxes:
            attachment_top = min(attachment_top, dot_box.top)

    rhythm_scale = _chord_rhythm_scale(event, style)
    if event.dotted:
        horizontal_right = max(
            horizontal_right,
            style.duration_mark_offset * rhythm_scale
            + (event.dotted - 1) * style.rhythm_dot_step * rhythm_scale
            + style.rhythm_dot_radius * rhythm_scale,
        )
    extensions = _duration_extension_count(event)
    if extensions:
        extension_start = _duration_extension_start(event, style)
        horizontal_right = max(
            horizontal_right,
            extension_start
            + (extensions - 1) * style.extension_line_step
            + style.extension_line_length,
        )

    mark_ids = list(
        dict.fromkeys([*event.articulations, *event.ornaments, *event.technical])
    )
    if event.articulation and event.articulation not in mark_ids:
        mark_ids.insert(0, event.articulation)

    placement_counts: dict[str, int] = {}
    above_cursor = attachment_top - style.event_clearance
    below_right_anchors = _below_right_anchors(event, rows, style)
    below_right_cursors: dict[int, float] = {}
    layouts: list[MarkLayout] = []
    slur_band_reserved = False
    arc_starts, arc_stops = _arc_sides(event)
    for mark_id in mark_ids:
        if mark_id in event.articulations or mark_id == event.articulation:
            role = "articulation"
        elif mark_id in event.ornaments:
            role = "ornament"
        else:
            role = "technical"
        spec = get_performance_mark(mark_id)
        placement = spec.placement if spec else "above"
        placement_index = placement_counts.get(placement, 0)
        placement_counts[placement] = placement_index + 1
        content_height = None
        chord_center_y = -2.0
        arpeggio = spec is not None and spec.renderer in ARPEGGIO_RENDERERS
        if arpeggio or (spec is not None and spec.renderer == "string-sweep"):
            chord_boxes = [row.note_box for row in rows]
            if arpeggio:
                chord_boxes.extend(box for row in rows for box in row.octave_boxes)
            chord_top = min((box.top for box in chord_boxes), default=-31.0)
            chord_bottom = max((box.bottom for box in chord_boxes), default=0.0)
            content_height = chord_bottom - chord_top
            chord_center_y = (chord_top + chord_bottom) / 2
        mark_box = mark_graphic_box(mark_id, style, content_height=content_height)
        base_box = InkBox(
            mark_box.x,
            mark_box.y,
            mark_box.x + mark_box.width,
            mark_box.y + mark_box.height,
        )
        if (
            placement == "above"
            and (event.slur_start or event.slur_stop)
            and (role == "technical" or mark_id == "trill-mark")
            and not _arc_adjacent_mark(event, mark_id)
            and not slur_band_reserved
        ):
            above_cursor -= max(30.0, style.slur_height) + style.spanner_base_clearance
            slur_band_reserved = True
        if placement == "left":
            clearance = style.note_size * 0.09 if arpeggio else style.mark_clearance
            x = (
                horizontal_left
                - clearance
                - base_box.right
                - placement_index * (base_box.width + style.mark_stack_gap)
            )
            y = chord_center_y - (base_box.top + base_box.bottom) / 2
        elif placement == "right":
            x = (
                horizontal_right
                + style.mark_clearance
                - base_box.left
                + placement_index * (base_box.width + style.mark_stack_gap)
            )
            y = (
                chord_center_y - (base_box.top + base_box.bottom) / 2
                if spec is not None
                and spec.renderer == "string-sweep"
                and len(rows) > 1
                else -2.0
            )
        elif placement == "below-right":
            for anchor_index, (anchor_right, anchor_bottom) in enumerate(
                below_right_anchors
            ):
                cursor = below_right_cursors.get(
                    anchor_index, anchor_bottom - base_box.height / 2
                )
                mark_x = anchor_right + style.mark_clearance
                mark_y = cursor - base_box.top
                below_right_cursors[anchor_index] = (
                    mark_y + base_box.bottom + style.mark_stack_gap
                )
                layouts.append(
                    MarkLayout(
                        mark_id,
                        role,
                        mark_x,
                        mark_y,
                        _translated(base_box, mark_x, mark_y),
                    )
                )
            continue
        else:
            x = 0.0
            if (arc_starts or arc_stops) and _arc_adjacent_mark(event, mark_id):
                # Keep the mark outside the arc's horizontal run at a one-sided
                # endpoint. With arcs on both sides, stack the mark above them.
                limit = style.note_size * (_ARC_MARK_INSET_RATIO - 0.035)
                if arc_starts and arc_stops:
                    above_cursor = min(
                        above_cursor, attachment_top - style.note_size * 0.65
                    )
                elif arc_starts:
                    x = min(0.0, limit - base_box.right)
                else:
                    x = max(0.0, -limit - base_box.left)
            y = above_cursor - base_box.bottom
            above_cursor = y + base_box.top - style.mark_stack_gap
        ink_box = _translated(base_box, x, y)
        layouts.append(
            MarkLayout(mark_id, role, x, y, ink_box, content_height=content_height)
        )
    return tuple(layouts)


def _rhythm_line_count(event: Event) -> int:
    if event.kind == "extension":
        return 0
    duration = event.duration
    if event.tuplet_count:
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


def _rhythm_line_gap(event: Event, style: PublicationStyle) -> float:
    gap = style.rhythm_line_gap
    # A below-right mark is centred on the digit's lower edge. Reserve room
    # for its lower half when a beam continues horizontally past that edge.
    mark_depth = max(
        (
            mark_graphic_box(mark_id, style).height / 2
            for mark_id in (
                *event.articulations,
                *event.ornaments,
                *event.technical,
                event.articulation,
            )
            if mark_id
            and (spec := get_performance_mark(mark_id))
            and spec.placement == "below-right"
        ),
        default=0.0,
    )
    if mark_depth:
        return max(gap, mark_depth + style.rhythm_line_stroke_width)
    return gap


def _rhythm_bottom_from_note_bottom(
    event: Event, note_bottom: float, style: PublicationStyle
) -> float:
    rhythm_lines = _rhythm_line_count(event)
    if not rhythm_lines:
        return note_bottom
    return (
        note_bottom
        + _rhythm_line_gap(event, style)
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
    return (
        0 if _is_dotted_quarter_rest(event) else max(0, math.ceil(event.duration) - 1)
    )


def _duration_extension_start(event: Event, style: PublicationStyle) -> float:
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

    parts: list[VisualPart] = []
    if pitch_rows is None:
        pitch_rows = pitch_layouts(event, style)
    if pitch_rows:
        for row in pitch_rows:
            parts.append(VisualPart("note", row.note_box))
    else:
        parts.append(
            VisualPart(
                "note",
                _note_box("0", style),
            )
        )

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
        left = _duration_extension_start(event, style)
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
