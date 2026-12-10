from __future__ import annotations

import math
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache

from ....domain.jianpu_tokens import tuplet_normal_notes
from ....domain.performance_marks import get_performance_mark
from ....models.score import Event, JianpuPitch
from .fonts import ACCIDENTAL_FONT_WEIGHT, DYNAMIC_FONT_WEIGHT, FontFace, font_registry
from .mark_graphics import mark_graphic_box
from .style import PublicationStyle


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


def chord_needs_layered_rhythm(event: Event) -> bool:
    """Upper chord tones with low-octave dots need their own rhythm lines."""
    pitches = sorted(event.pitches, key=lambda pitch: pitch.rank, reverse=True)
    return len(pitches) > 1 and any(pitch.octave < 0 for pitch in pitches[:-1])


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
    style: PublicationStyle
    x: float
    y: float
    ink_box: InkBox
    note_box: InkBox


@dataclass(frozen=True, slots=True)
class GraceLayout:
    notes: tuple[GraceNoteLayout, ...]
    rhythm_boxes: tuple[InkBox, InkBox]
    connector_points: tuple[
        tuple[float, float], tuple[float, float], tuple[float, float]
    ]
    ink_box: InkBox


def grace_style(style: PublicationStyle) -> PublicationStyle:
    return replace(
        style,
        note_size=style.note_size * 0.55,
        accidental_size=style.accidental_size * 0.55,
        octave_dot_radius=max(1.0, style.octave_dot_radius * 0.55),
    )


def grace_layout(event: Event, style: PublicationStyle) -> GraceLayout | None:
    if not event.grace_pitches or event.kind != "note":
        return None
    small_style = grace_style(style)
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
    baseline = min((row.note_box.top for row in main_rows), default=-25.0)
    baseline += small_style.note_size * 0.75

    prototypes: list[tuple[Event, InkBox, InkBox]] = []
    for pitch in event.grace_pitches:
        grace_event = Event(kind="note", duration=Fraction(1), pitches=[pitch])
        row = pitch_layouts(grace_event, small_style)[0]
        boxes = [row.note_box, *row.octave_boxes]
        if row.accidental_box is not None:
            boxes.append(row.accidental_box)
        left = min(box.left for box in boxes)
        top = min(box.top for box in boxes)
        right = max(box.right for box in boxes)
        bottom = max(box.bottom for box in boxes)
        prototypes.append((grace_event, InkBox(left, top, right, bottom), row.note_box))

    gap = max(2.0, small_style.note_size * 0.18)
    total_width = sum(box.width for _event, box, _note in prototypes)
    total_width += gap * max(0, len(prototypes) - 1)
    cursor = (
        main_left - style.mark_clearance - total_width
        if event.grace_position != "after"
        else main_right + style.mark_clearance
    )
    notes: list[GraceNoteLayout] = []
    group_box: InkBox | None = None
    note_left = math.inf
    note_right = -math.inf
    note_bottom = -math.inf
    for grace_event, box, raw_note_box in prototypes:
        x = cursor - box.left
        placed = _translated(box, x, baseline)
        placed_note = _translated(raw_note_box, x, baseline)
        notes.append(
            GraceNoteLayout(grace_event, small_style, x, baseline, placed, placed_note)
        )
        group_box = placed if group_box is None else group_box.union(placed)
        note_left = min(note_left, placed_note.left)
        note_right = max(note_right, placed_note.right)
        note_bottom = max(note_bottom, placed.bottom)
        cursor += box.width + gap
    assert group_box is not None
    line_width = max(0.9, style.stroke_width * 0.65)
    first_y = note_bottom + 2.0
    rhythm_boxes = (
        InkBox(note_left, first_y, note_right, first_y + line_width),
        InkBox(note_left, first_y + 3.5, note_right, first_y + 3.5 + line_width),
    )
    for rhythm in rhythm_boxes:
        group_box = group_box.union(rhythm)
    start_x = (note_left + note_right) / 2
    start_y = rhythm_boxes[1].bottom
    end_x = main_left - 1.0 if event.grace_position != "after" else main_right + 1.0
    main_bottom = max((row.note_box.bottom for row in main_rows), default=0.0)
    end_y = max(start_y + 3.0, main_bottom - 2.0)
    connector_points = ((start_x, start_y), (start_x, end_y), (end_x, end_y))
    xs = [point[0] for point in connector_points]
    ys = [point[1] for point in connector_points]
    connector_box = InkBox(min(xs) - 1, min(ys) - 1, max(xs) + 1, max(ys) + 1)
    group_box = group_box.union(connector_box)
    return GraceLayout(tuple(notes), rhythm_boxes, connector_points, group_box)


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
            value = str(max(0, min(7, pitch.degree)))
            accidental_box = None
            accidental = _accidental_text(pitch)
            if accidental:
                accidental_rel = _centered_text_box(accidental, style.accidental_size)
                if chorded:
                    accidental_rel = _chord_box(accidental_rel, style)
                note_advance = font_registry().measure(
                    value, style.note_size, style.note_font_weight, font=style.note_font_face
                ) * style.note_width_scale * (style.chord_scale_x if chorded else 1.0)
                accidental_advance = font_registry().measure(
                    accidental, style.accidental_size
                ) * (style.chord_scale_x if chorded else 1.0)
                accidental_x = min(
                    note_box.left - style.accidental_clearance - accidental_rel.right,
                    -note_advance / 2
                    - style.accidental_clearance
                    - accidental_advance / 2,
                )
                accidental_y = note_box.top + 3.0 - accidental_rel.bottom
                accidental_box = _translated(accidental_rel, accidental_x, accidental_y)
            octave_boxes: list[InkBox] = []
            if pitch.octave:
                direction = -1 if pitch.octave > 0 else 1
                if direction < 0:
                    first_center = (
                        note_box.top - clearance - style.octave_dot_radius * dot_scale
                    )
                else:
                    first_center = _low_octave_first_center(
                        event, row_y, note_box.bottom, note_bottom, style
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


_ACCIDENTAL_RENDER_GLYPH = {"n": "♮"}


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
    if event.duration > 1:
        extensions = max(0, math.ceil(float(event.duration)) - 1)
        if extensions:
            extension_start = _duration_extension_start(event, style)
            horizontal_right = max(
                horizontal_right,
                extension_start
                + (
                    (extensions - 1) * style.extension_line_step
                    + style.extension_line_length
                )
                * rhythm_scale,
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
        if spec is not None and spec.renderer in {
            "arpeggio",
            "reverse-arpeggio",
            "string-sweep",
        }:
            chord_top = min((row.note_box.top for row in rows), default=-31.0)
            chord_bottom = max((row.note_box.bottom for row in rows), default=0.0)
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
            and not slur_band_reserved
        ):
            above_cursor -= max(30.0, style.slur_height) + style.spanner_base_clearance
            slur_band_reserved = True
        if placement == "left":
            x = (
                horizontal_left
                - style.mark_clearance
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
    scale = _chord_rhythm_scale(event, style)
    gap = style.chord_rhythm_line_gap if _chorded(event) else style.rhythm_line_gap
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
        return max(gap * scale, mark_depth + style.rhythm_line_stroke_width * scale)
    return gap * scale


def _rhythm_bottom_from_note_bottom(
    event: Event, note_bottom: float, style: PublicationStyle
) -> float:
    rhythm_lines = _rhythm_line_count(event)
    if not rhythm_lines:
        return note_bottom
    return (
        note_bottom
        + _rhythm_line_gap(event, style)
        + (rhythm_lines - 1)
        * style.rhythm_line_level_step
        * _chord_rhythm_scale(event, style)
        + style.rhythm_line_stroke_width / 2 * _chord_rhythm_scale(event, style)
    )


def _low_octave_first_center(
    event: Event,
    row_y: float,
    row_note_bottom: float,
    note_bottom: float,
    style: PublicationStyle,
) -> float:
    """Place low-octave dots below their note or the shared rhythm lines."""
    dot_scale = style.chord_octave_dot_scale if _chorded(event) else 1.0
    dot_radius = style.octave_dot_radius * dot_scale
    if _rhythm_line_count(event):
        base = (
            (_rhythm_bottom_from_note_bottom(event, row_note_bottom, style))
            if chord_needs_layered_rhythm(event)
            else _rhythm_bottom_from_note_bottom(event, note_bottom, style)
        )
    else:
        base = row_note_bottom
    # Both note_bottom values and octave boxes are event-relative coordinates.
    # Do not subtract row_y here: drawing converts the event-relative box back
    # to the pitch-row origin exactly once.
    clearance = (
        style.chord_attachment_clearance if _chorded(event) else style.event_clearance
    )
    return base + clearance + dot_radius


def _duration_extension_start(event: Event, style: PublicationStyle) -> float:
    scale = style.chord_rhythm_scale if _chorded(event) else 1.0
    if not event.dotted:
        return style.duration_mark_offset * scale
    return (
        style.duration_mark_offset * scale
        + max(0, event.dotted - 1) * style.rhythm_dot_step * scale
        + style.rhythm_dot_radius * scale
        + style.duration_dot_clearance * scale
    )


def duration_extension_y(event: Event, style: PublicationStyle) -> float:
    """Shared chord dashes sit at the stack centre, independently of its anchor."""
    rows = pitch_layouts(event, style)
    if len(rows) > 1:
        return (
            min(row.note_box.top for row in rows)
            + max(row.note_box.bottom for row in rows)
        ) / 2
    return -style.note_size * 0.2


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


def _dynamic_baseline(
    event: Event,
    style: PublicationStyle,
    *,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> float:
    if not event.dynamic:
        return style.dynamic_baseline_floor
    _left, ink_top, _right, _bottom = font_registry().ink_bounds(
        event.dynamic, style.annotation_size, DYNAMIC_FONT_WEIGHT
    )
    return max(
        style.dynamic_baseline_floor,
        _event_attachment_bottom(event, style, pitch_rows=pitch_rows)
        + style.dynamic_clearance
        - ink_top,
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
    if event.dynamic:
        dynamic_box = _centered_text_box(
            event.dynamic, style.annotation_size, DYNAMIC_FONT_WEIGHT
        )
        dynamic_bottom = (
            _dynamic_baseline(event, style, pitch_rows=pitch_rows) + dynamic_box.bottom
        )
        baseline = max(
            baseline,
            dynamic_bottom + gap - lyric_top,
        )
    return baseline + style.lyric_clearance if absolute_gap else baseline


def slur_attachment_top(event: Event, style: PublicationStyle) -> float:
    """Top below which endpoint slurs stay, excluding above-slur techniques."""
    rows = pitch_layouts(event, style)
    top = min((row.note_box.top for row in rows), default=-31.0)
    for row in rows:
        if row.accidental_box is not None:
            top = min(top, row.accidental_box.top)
        for dot in row.octave_boxes:
            top = min(top, dot.top)
    for layout in mark_layouts(event, style):
        if layout.role == "technical" or layout.mark_id == "trill-mark":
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
        scale = style.chord_rhythm_scale if event.chorded_extension else 1.0
        cy = duration_extension_y(event, style)
        half_width = style.extension_line_length * scale / 2
        half_height = style.stroke_width * scale / 2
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

    if event.duration > 1:
        extensions = max(0, math.ceil(float(event.duration)) - 1)
        if extensions:
            left = _duration_extension_start(event, style)
            scale = _chord_rhythm_scale(event, style)
            right = (
                left
                + (
                    (extensions - 1) * style.extension_line_step
                    + style.extension_line_length
                )
                * scale
            )
            cy = duration_extension_y(event, style)
            dash = InkBox(left, cy - scale, right, cy + scale)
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
    if event.dynamic:
        dynamic_baseline = (
            _dynamic_baseline(event, style, pitch_rows=pitch_rows) + subtext_offset
        )
        dynamic_box = _translated(
            _centered_text_box(
                event.dynamic, style.annotation_size, DYNAMIC_FONT_WEIGHT
            ),
            0.0,
            dynamic_baseline,
        )
        parts.append(VisualPart("dynamic", dynamic_box))
        box = box.union(dynamic_box)

    grace = grace_layout(event, style)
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
