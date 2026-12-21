"""按上下方可用空间布置演奏记号，并为跨音符连线留出端点。"""

from __future__ import annotations

from ....domain.notation.performance_marks import event_mark_ids, get_performance_mark
from ....models.score import Event
from .duration_layout import (
    _duration_extension_count,
    _duration_extension_start,
    dotted_right,
    tremolo_layouts,
)
from .geometry_types import InkBox, MarkLayout, PitchLayout
from .mark_graphics import ARPEGGIO_RENDERERS, MarkContext, mark_graphic_box
from .mark_paths import STRAIGHT_SLIDES, FLOWER
from .pitch_layout import pitch_layouts
from .style import PublicationStyle
from .text_metrics import _translated

_ARC_MARK_INSET_RATIO = 0.10


_ARC_ADJACENT_MARKS = frozenset({"accent", "staccato", "fermata", "trill-mark"})


_OUTSIDE_SLUR = frozenset(
    {
        "accent",
        "marcato",
        "staccato",
        "fermata",
        "trill-mark",
        "upper-trill",
        "lower-trill",
        "turn",
        "inverted-turn",
    }
)


def has_staccato(event: Event) -> bool:
    return "staccato" in event.articulations or event.articulation == "staccato"


def outside_slur(event: Event, mark_id: str) -> bool:
    return (event.slur_start or event.slur_stop) and (
        mark_id in _OUTSIDE_SLUR or mark_id in event.technical
    )


def _arc_adjacent_mark(event: Event, mark_id: str) -> bool:
    if event.slur_start or event.slur_stop:
        return False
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


def _mark_limits(
    event: Event, rows: tuple[PitchLayout, ...], style: PublicationStyle
) -> tuple[float, float, float]:
    """计算音符、八度点、附点和延长线占据的范围，供记号沿边界排布。"""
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

    horizontal_right = dotted_right(event, style, horizontal_right)
    extensions = _duration_extension_count(event)
    if extensions:
        extension_start = _duration_extension_start(event, style, rows)
        horizontal_right = max(
            horizontal_right,
            extension_start
            + (extensions - 1) * style.extension_line_step
            + style.extension_line_length,
        )

    return attachment_top, horizontal_left, horizontal_right


def _ordered_marks(event: Event) -> tuple[list[str], dict[str, int]]:
    """Place inner marks first, retaining source order for hit testing."""
    mark_ids = list(
        dict.fromkeys([*event.articulations, *event.ornaments, *event.technical])
    )
    if event.articulation and event.articulation not in mark_ids:
        mark_ids.insert(0, event.articulation)

    mark_order = {mark: index for index, mark in enumerate(mark_ids)}
    mark_ids.sort(key=lambda mark: outside_slur(event, mark))
    return mark_ids, mark_order


_SIDE_MARKS = STRAIGHT_SLIDES | {FLOWER, "finger-pad-slide", "guzheng-on-beat-flower"}


def _side_center(
    mark_id: str, digit: InkBox, style: PublicationStyle, zheng: bool
) -> float:
    if mark_id == FLOWER:
        return digit.top - style.note_size * 0.22
    if zheng and mark_id != "guzheng-on-beat-flower":
        return digit.top + style.note_size * 0.03
    return (digit.top + digit.bottom) / 2


def _chord_bounds(rows: tuple[PitchLayout, ...], arpeggio: bool) -> tuple[float, float]:
    chord_boxes = [row.note_box for row in rows]
    if arpeggio:
        chord_boxes.extend(box for row in rows for box in row.octave_boxes)
    chord_top = min((box.top for box in chord_boxes), default=-31.0)
    chord_bottom = max((box.bottom for box in chord_boxes), default=0.0)
    return chord_top, chord_bottom


def _mark_box(
    mark_id: str, rows: tuple[PitchLayout, ...], style: PublicationStyle, zheng: bool
) -> tuple[InkBox, float | None, float, bool]:
    spec = get_performance_mark(mark_id)
    content_height = None
    chord_center_y = -2.0
    renderer = spec.renderer if spec else None
    arpeggio = renderer in ARPEGGIO_RENDERERS
    if arpeggio or renderer == "string-sweep":
        chord_top, chord_bottom = _chord_bounds(rows, arpeggio)
        content_height = chord_bottom - chord_top
        chord_center_y = (chord_top + chord_bottom) / 2
    mark_box = mark_graphic_box(
        mark_id,
        style,
        context=MarkContext("guzheng" if zheng else "general", content_height),
    )
    base_box = InkBox(
        mark_box.x,
        mark_box.y,
        mark_box.x + mark_box.width,
        mark_box.y + mark_box.height,
    )
    return base_box, content_height, chord_center_y, arpeggio


def _mark_role(event: Event, mark_id: str) -> str:
    if mark_id in event.articulations or mark_id == event.articulation:
        return "articulation"
    return "ornament" if mark_id in event.ornaments else "technical"


def mark_layouts(
    event: Event,
    style: PublicationStyle,
    *,
    pitch_rows: tuple[PitchLayout, ...] | None = None,
) -> tuple[MarkLayout, ...]:
    rows = pitch_layouts(event, style) if pitch_rows is None else pitch_rows

    attachment_top, horizontal_left, horizontal_right = _mark_limits(event, rows, style)
    mark_ids, mark_order = _ordered_marks(event)
    # 右侧滑音等记号需要避开轮指，与记号的输入顺序无关。
    layouts = (
        tremolo_layouts(event, rows, style, _mark_role(event, "tremolo"))
        if "tremolo" in mark_ids
        else []
    )
    if layouts:
        horizontal_right = max(horizontal_right, layouts[0].ink_box.right)
        mark_ids.remove("tremolo")
    placement_counts: dict[str, int] = {}
    above_cursor = attachment_top - style.event_clearance
    slur_band_reserved = False
    arc_starts, arc_stops = _arc_sides(event)
    for mark_id in mark_ids:
        role = _mark_role(event, mark_id)
        spec = get_performance_mark(mark_id)
        placement = spec.placement if spec else "above"
        if mark_id == "scoop" and event.guzheng_slides:
            placement = "right"
        placement_index = placement_counts.get(placement, 0)
        placement_counts[placement] = placement_index + 1
        base_box, content_height, chord_center_y, arpeggio = _mark_box(
            mark_id, rows, style, event.guzheng_slides
        )
        if (
            placement == "above"
            and not slur_band_reserved
            and outside_slur(event, mark_id)
        ):
            above_cursor -= style.note_size * (
                0.95 if event.tie_start or event.tie_stop else 0.52
            )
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
        if rows and mark_id in _SIDE_MARKS:
            center = _side_center(
                mark_id, rows[0].note_box, style, event.guzheng_slides
            )
            y = center - (base_box.top + base_box.bottom) / 2
        ink_box = _translated(base_box, x, y)
        layouts.append(
            MarkLayout(mark_id, role, x, y, ink_box, content_height=content_height)
        )
    layouts.sort(key=lambda layout: mark_order[layout.mark_id])
    return tuple(layouts)
