"""测量谱表上方的小节号、反复、速度、跳房子和声部名称。"""

from __future__ import annotations

import math
from collections.abc import Iterator

from ....domain.notation.endings import (
    EndingSpan,
    ending_display_label,
)
from ....domain.score.voices import (
    LaneKey,
    lane_key,
)
from ....models.score import Event, Measure
from .attributes import _measure_number_baseline
from .barlines import _barline_stroke
from .fonts import font_registry
from .geometry import measure_event_ink
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _Cell,
    _PartLabel,
)
from .page_headers import _wrap_title
from .rest_bar import rest_ink
from .spanners import _slide_above_reserve
from .style import PublicationStyle
from .tuplets import _event_tuplet_spans, _tuplet_layer_gap, _tuplet_reserve


def slur_reserve(event: Event, depth: int, style: PublicationStyle) -> float:
    """Bound the rise plus clearance above intervening ink before row placement."""
    if event.slur_start or event.slur_stop:
        extra = (
            _tuplet_layer_gap(event.tuplet_count or 3, style)
            if _event_tuplet_spans(event)
            else 0.0
        )
        return style.spanner_base_clearance + style.note_size * 1.2 + 1.0 + extra
    if not depth:
        return 0.0
    return style.note_size * (1.1 + 0.2 * (depth - 1))


def _first_part_events(cells: list[_Cell]) -> Iterator[tuple[int, Event]]:
    for index, cell in enumerate(cells):
        if cell.measures and (measure := cell.measures[0]) is not None:
            for event in measure.events:
                yield index, event


def _slur_bar_tops(cells: list[_Cell], style: PublicationStyle) -> dict[int, float]:
    """Reserve label space only at barlines crossed by a first-part slur."""
    tops: dict[int, float] = {}
    active: dict[LaneKey, list[tuple[int, float]]] = {}

    def reserve(first: int, stop: int, top: float) -> None:
        ceiling = top - 0.65 * style.note_size
        for cell in cells[first + 1 : stop]:
            tops[cell.index] = min(tops.get(cell.index, math.inf), ceiling)

    for index, event in _first_part_events(cells):
        stack = active.setdefault(lane_key(event), [])
        if not stack and not event.slur_start:
            continue
        ink = style.event_baseline + measure_event_ink(event, style).top
        if event.slur_stop and stack:
            first, top = stack.pop()
            ink = min(top, ink)
            reserve(first, index + 1, ink)
        if stack:
            stack[-1] = (stack[-1][0], min(stack[-1][1], ink))
        if event.slur_start:
            stack.append((index, ink))
    for stack in active.values():
        for first, top in stack:
            reserve(first, len(cells), top)
    return tops


def _number_positions(
    cells: list[_Cell], style: PublicationStyle, bar_top: float
) -> tuple[float, dict[int, float]]:
    annotation_top = math.inf
    baselines: dict[int, float] = {}
    slur_tops = _slur_bar_tops(cells, style)
    previous_repeat_end = False
    for cell in cells:
        if not cell.measures or (measure := cell.measures[0]) is None:
            previous_repeat_end = False
            continue
        _, ink_top, _, ink_bottom = font_registry().ink_bounds(
            str(measure.display_number),
            style.measure_number_size,
            style.score_label_weight,
        )
        ceiling = slur_tops.get(cell.index, math.inf)
        if previous_repeat_end or measure.repeat_start:
            ceiling = min(
                ceiling, bar_top - _barline_stroke(style) * _BARLINE_THICK_RATIO / 2
            )
        baseline = min(
            _measure_number_baseline(style),
            ceiling - style.event_clearance - ink_bottom,
        )
        if math.isfinite(ceiling):
            baselines[cell.index] = baseline
        previous_repeat_end = measure.repeat_end
        annotation_top = min(annotation_top, baseline + ink_top)
    return annotation_top, baselines


def staff_annotations(
    cells: list[_Cell],
    measures: list[Measure],
    style: PublicationStyle,
    bar_top: float,
    *,
    first_part: bool,
    reserve_number_space: bool,
) -> tuple[float, dict[int, float]]:
    annotation_top, repeat_number_baselines = (
        _number_positions(cells, style, bar_top)
        if reserve_number_space and first_part
        else (math.inf, {})
    )
    annotation_labels: list[tuple[str, float]] = []
    annotation_labels.extend(
        (
            f"*{max(1, int(getattr(measure, 'repeat_count', 1) or 1))}",
            style.measure_number_size,
        )
        for measure in measures
        if max(1, int(getattr(measure, "repeat_count", 1) or 1)) > 1
    )
    if first_part:
        annotation_labels.extend(
            (f"♩={measure.tempo}", style.annotation_size)
            for measure in measures
            if measure.tempo is not None
        )
    for label, font_size in annotation_labels:
        _left, ink_top, _right, _bottom = font_registry().ink_bounds(
            label, font_size, style.score_label_weight
        )
        annotation_top = min(annotation_top, -9.0 + ink_top)

    return annotation_top, repeat_number_baselines


def staff_content_top(
    measures: list[Measure],
    visual: list[Event],
    offsets: dict[LaneKey, float],
    style: PublicationStyle,
    annotation_top: float,
) -> float:
    top_ink = min(
        (
            style.event_baseline
            + offsets.get(lane_key(e), 0.0)
            + measure_event_ink(e, style).top
            - _tuplet_reserve(e, style)
            for e in visual
        ),
        default=14.0,
    )
    for measure in measures:
        if measure.multi_rest_count > 1:
            ink = rest_ink(style, measure.multi_rest_count)
            top_ink = min(top_ink, style.event_baseline + ink.top)
    if style.measures_per_system:
        top_ink = min(top_ink, annotation_top)

    return top_ink


def ending_space(
    spans: list[EndingSpan],
    visual: list[Event],
    offsets: dict[LaneKey, float],
    style: PublicationStyle,
    top_ink: float,
    annotation_top: float,
) -> tuple[float, float]:
    if not spans:
        return top_ink, 22.0
    content_top = top_ink
    for event in visual:
        event_top = (
            style.event_baseline
            + offsets.get(lane_key(event), 0.0)
            + measure_event_ink(event, style).top
        )
        if event.slur_start or event.slur_stop:
            event_top -= max(30.0, style.slur_height) + style.spanner_base_clearance
        elif event.tie_start or event.tie_stop:
            event_top -= style.note_size * 0.60
        if (
            event.slide_start
            or event.slide_stop
            or event.trill_start
            or event.trill_stop
        ):
            event_top -= _slide_above_reserve(style)
        event_top -= _tuplet_reserve(event, style)
        content_top = min(content_top, event_top)
    content_top = min(content_top, annotation_top)
    ending_bracket_offset = max(
        22.0,
        style.ending_hook_depth + style.ending_clearance - content_top,
    )
    label_ink_top = min(
        font_registry().ink_bounds(
            ending_display_label(span.number), style.annotation_size
        )[1]
        for span in spans
    )
    ending_top = -ending_bracket_offset - style.ending_label_gap + label_ink_top
    top_ink = min(top_ink, ending_top)

    return top_ink, ending_bracket_offset


def staff_name(
    name: str,
    style: PublicationStyle,
    visual: list[Event],
    *,
    label_edge: float,
    label_left: float,
    bar_top: float,
    annotation_top: float,
    top_ink: float,
) -> tuple[_PartLabel, float]:
    name_x = label_edge - 6.0
    advance = font_registry().measure(name, style.part_name_size, 500, font="sans")
    size = style.part_name_size * min(1.0, max(0.0, name_x - 4.0) / max(1.0, advance))
    if size >= 0.6 * style.part_name_size:
        label = _PartLabel(name, size)
    else:
        available = (
            min(style.page_width - 1.0, style.page_width - style.margin_right)
            - label_left
        )
        lines = _wrap_title(name, available, style.part_name_size, "part-name")
        label_bottom = min(
            top_ink,
            annotation_top,
            bar_top
            - max(
                style.stroke_width,
                _barline_stroke(style) * _BARLINE_THICK_RATIO,
            )
            / 2,
        )
        if any(e.slur_start or e.slur_stop for e in visual):
            label_bottom -= max(30.0, style.slur_height) + style.spanner_base_clearance
        if any(
            e.slide_start or e.slide_stop or e.trill_start or e.trill_stop
            for e in visual
        ):
            label_bottom -= _slide_above_reserve(style)
        level = []
        for line in reversed(lines):
            _, ink_top, _, ink_bottom = font_registry().ink_bounds(
                line, style.part_name_size, 500, font="sans"
            )
            baseline = label_bottom - style.event_clearance - ink_bottom
            level.append((line, baseline))
            label_bottom = baseline + ink_top
        top_ink = min(top_ink, label_bottom)
        label = _PartLabel(
            name, style.part_name_size, tuple(reversed(level)), label_left
        )

    return label, top_ink
