"""按各分谱的共同时间位置建立横向小节单元。"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ....models.score import (
    Event,
    JianpuScore,
    Measure,
)
from .attributes import (
    _changed_measure_attributes,
    _measure_attribute_box,
    _tempo_header_min_width,
)
from .barline_insets import bar_insets, set_edges
from .duration_layout import _rhythm_line_count
from .fonts import font_registry
from .geometry import measure_event_layout
from .geometry_types import InkBox, VisualPart
from .incremental import (
    RenderPlanCache,
    spacing_signature,
)
from .lanes import _measure_render_lanes
from .layout_types import _Cell
from .measure_columns import measure_columns
from .measure_numbers import _flatten_measures
from .pitch_layout import pitch_layouts
from .rhythm_grid import _beat_boundaries, _system_common_shortest_duration
from .spacing import (
    MeasureSpacing,
    SpacingItem,
    SpacingLane,
    measure_spacing,
)
from .style import PublicationStyle
from .text_blocks import _measure_text_blocks
from .text_metrics import lyric_text_box
from .visual_events import _visual_events


def _cached_spacing_profile(
    spacing_cache: RenderPlanCache | None,
    measures: list[Measure | None],
    style: PublicationStyle,
    style_key: str,
    common_shortest: Fraction | None,
) -> MeasureSpacing:
    """Memoise ``_spacing_profile``, which dominates cell construction.

    Returns an immutable ``MeasureSpacing``, so a cached result can be shared.
    """
    if spacing_cache is None:
        return _spacing_profile(measures, style, common_shortest=common_shortest)
    signature = spacing_signature(
        measures=measures, style_key=style_key, common_shortest=common_shortest
    )
    cached = spacing_cache.get_spacing(signature)
    if cached is not None:
        return cached
    profile = _spacing_profile(measures, style, common_shortest=common_shortest)
    spacing_cache.put_spacing(signature, profile)
    return profile


def _fit_cell(
    cell: _Cell,
    previous: _Cell | None,
    profile: MeasureSpacing,
    style: PublicationStyle,
) -> None:
    cell.spacing = profile
    gutters = 2 * style.barline_gutter + cell.edge_left + cell.edge_right
    cell.minimum_width = profile.minimum_width + gutters
    if any(m is not None and m.multi_rest_count > 1 for m in cell.measures):
        cell.minimum_width = max(cell.minimum_width, style.note_size * 3.2 + gutters)
    if previous is not None:
        cell.attributes = _changed_measure_attributes(cell.measures, previous.measures)
        for labels in cell.attributes.values():
            for label in labels:
                cell.minimum_width = max(
                    cell.minimum_width, _measure_attribute_box(label, style).right + 4.0
                )
        _reserve_tempo(cell, previous, style)
    cell.width = max(
        style.minimum_measure_width, cell.minimum_width, profile.natural_width + gutters
    )


def _reserve_tempo(cell: _Cell, previous: _Cell, style: PublicationStyle) -> None:
    current, prior = cell.measures[0], previous.measures[0]
    if current is not None and prior is not None:
        cell.tempo_change = current.tempo != prior.tempo
        if cell.tempo_change:
            cell.minimum_width = max(
                cell.minimum_width, _tempo_header_min_width(current, style)
            )


def _build_cells(
    parts: list[list[JianpuScore]],
    style: PublicationStyle,
    spacing_cache: RenderPlanCache | None = None,
    *,
    has_brace: bool = False,
) -> list[_Cell]:
    source_measures = [_flatten_measures(part) for part in parts]
    cells = measure_columns(source_measures, style.minimum_measure_width)
    shortest = _system_common_shortest_duration(cells)
    insets = bar_insets(parts, source_measures, style, has_brace)
    style_key = repr(style) if spacing_cache is not None else ""
    previous = None
    for cell in cells:
        profile = _cached_spacing_profile(
            spacing_cache, cell.measures, style, style_key, shortest
        )
        set_edges(cell, source_measures, insets)
        _fit_cell(cell, previous, profile, style)
        previous = cell
    return cells


def _document_chord_layer_style(
    parts: list[list[JianpuScore]], style: PublicationStyle
) -> PublicationStyle:
    """Align equal-size chord stacks to the largest attachment-safe layer gap."""
    chords = [
        event
        for part in parts
        for score in part
        for measure in score.measures
        for event in measure.events
        if len(event.pitches) >= 2
    ]
    if not chords:
        return style
    gaps = [style.chord_layer_gap] * (max(len(event.pitches) for event in chords) - 1)
    resolved = style
    for _ in range(4):
        resolved = replace(resolved, chord_layer_gaps=tuple(gaps))
        required = _required_chord_gaps(chords, resolved, gaps)
        if required == gaps:
            break
        gaps = required
    return replace(resolved, chord_layer_gaps=tuple(gaps))


def _required_chord_gaps(
    chords: list[Event], style: PublicationStyle, gaps: list[float]
) -> list[float]:
    required = list(gaps)
    for event in chords:
        rows = pitch_layouts(event, style)
        index = len(rows) - 2
        for upper, lower in zip(rows, rows[1:], strict=False):
            required[index] = max(required[index], lower.y - upper.y)
    return required


def _separate_onsets(events: list[Event]) -> list[list[Event]]:
    ordered = sorted(events, key=lambda event: event.start or Fraction(0))
    # A simultaneous event adds ink constraints, not a new time slot.
    # Separate coincident events into independent spacing sequences so
    # no onset dictionary can overwrite another event's requirement.
    sequences: list[list[Event]] = []
    for event in ordered:
        sequence = next(
            (items for items in sequences if items[-1].start != event.start),
            None,
        )
        if sequence is None:
            sequence = []
            sequences.append(sequence)
        sequence.append(event)
    return sequences


def _spacing_lanes(
    measures: list[Measure | None],
) -> list[tuple[Measure, list[Event]]]:
    result: list[tuple[Measure, list[Event]]] = []
    for measure in measures:
        if measure is None:
            continue
        visual = _visual_events(measure)
        groups = _measure_render_lanes(visual) or [visual]
        for events in groups:
            result.extend((measure, items) for items in _separate_onsets(events))
    return result


def _lyric_lanes(
    measures: list[Measure | None], style: PublicationStyle
) -> list[SpacingLane]:
    lanes: list[SpacingLane] = []
    for measure in measures:
        if measure is None:
            continue
        verses: dict[int, list[SpacingItem]] = {}
        for block in _measure_text_blocks(measure):
            if block.role != "lyric" or block.start is None:
                continue
            box = lyric_text_box(block.text, block.font_size or style.lyric_size)
            event = Event("rest", Fraction(0), start=block.start)
            verses.setdefault(block.lyric_verse or 1, []).append(
                SpacingItem(event, (VisualPart("lyric", box),))
            )
        lanes.extend(
            SpacingLane(tuple(items), rhythmic=False) for items in verses.values()
        )
    return lanes


def _spacing_item(event: Event, style: PublicationStyle) -> SpacingItem:
    layout = measure_event_layout(replace(event, lyric=None, lyrics={}), style)
    parts = list(layout.parts)
    if _rhythm_line_count(event):
        extent = (
            style.rhythm_line_break_segment_extent
            if style.break_beams_at_beat
            else style.rhythm_line_side_extent
        )
        parts.append(VisualPart("rhythm-edge", InkBox(-extent, 0, extent, 0)))
    return SpacingItem(event, tuple(parts))


def _chord_lanes(
    measures: list[Measure | None], style: PublicationStyle
) -> list[SpacingLane]:
    lane_ids = sorted(
        {
            block.direction_lane or 1
            for measure in measures
            if measure is not None
            for block in measure.text_blocks
            if block.role == "chord" and block.bbox is None and block.start is not None
        }
    )
    lanes: list[SpacingLane] = []
    registry = font_registry()
    for lane_id in lane_ids:
        items: list[SpacingItem] = []
        for measure in measures:
            if measure is None:
                continue
            for block in measure.text_blocks:
                if (
                    block.role != "chord"
                    or block.bbox is not None
                    or block.start is None
                    or (block.direction_lane or 1) != lane_id
                ):
                    continue
                size = block.font_size or style.annotation_size
                ink_left, ink_top, ink_right, ink_bottom = registry.ink_bounds(
                    block.text, size, 500
                )
                advance = registry.measure(block.text, size, 500)
                box = InkBox(
                    ink_left - advance / 2,
                    ink_top,
                    ink_right - advance / 2,
                    ink_bottom,
                )
                items.append(
                    SpacingItem(
                        Event("rest", Fraction(0), start=block.start),
                        (VisualPart("chord", box),),
                    )
                )
        lanes.append(SpacingLane(tuple(items), rhythmic=False))
    return lanes


def _spacing_profile(
    measures: list[Measure | None],
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> MeasureSpacing:
    lanes: list[SpacingLane] = []
    for measure, events in _spacing_lanes(measures):
        items = [_spacing_item(event, style) for event in events]
        lanes.append(SpacingLane(tuple(items), tuple(_beat_boundaries(measure))))
    lanes.extend(_lyric_lanes(measures, style))
    lanes.extend(_chord_lanes(measures, style))
    duration = max(
        (measure.duration for measure in measures if measure is not None),
        default=Fraction(1),
    )
    return measure_spacing(
        tuple(lanes), duration, style, common_shortest=common_shortest
    )
