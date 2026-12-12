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
from .barlines import _barline_stroke
from .duration_layout import _rhythm_line_count
from .geometry import measure_event_layout
from .geometry_types import InkBox, VisualPart
from .incremental import (
    RenderPlanCache,
    spacing_signature,
)
from .lanes import _measure_render_lanes
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _REPEAT_DOT_RADIUS_RATIO,
    _REPEAT_END_DOT_OFFSET,
    _REPEAT_START_DOT_OFFSET,
    _Cell,
)
from .measure_numbers import _flatten_measures
from .pitch_layout import pitch_layouts
from .rhythm_grid import _beat_boundaries, _system_common_shortest_duration
from .spacing import (
    MeasureSpacing,
    SpacingItem,
    SpacingLane,
    measure_spacing,
)
from .staff_groups import _opening_geometry, _part_groups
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


def _build_cells(
    parts: list[list[JianpuScore]],
    style: PublicationStyle,
    spacing_cache: RenderPlanCache | None = None,
    *,
    has_brace: bool = False,
) -> list[_Cell]:
    source_measures = [_flatten_measures(part) for part in parts]
    source_count = max((len(items) for items in source_measures), default=0)
    cells: list[_Cell] = []
    source_index = 0
    while source_index < source_count:
        measures = [
            items[source_index] if source_index < len(items) else None
            for items in source_measures
        ]
        count = measures[0].multi_rest_count if measures[0] is not None else 1
        if count > 1 and all(
            m is not None
            and m.multi_rest_count == count
            and len(track) >= source_index + count
            and not any(
                child.new_system
                or child.new_page
                or child.source_page_index != m.source_page_index
                for child in track[source_index + 1 : source_index + count]
            )
            for m, track in zip(measures, source_measures, strict=True)
        ):
            measures = [
                replace(
                    m,
                    duration=sum(
                        child.duration
                        for child in track[source_index : source_index + count]
                    ),
                    events=[],
                    beats=[],
                )
                for m, track in zip(measures, source_measures, strict=True)
                if m is not None
            ]
        else:
            count = 1
            measures = [
                replace(m, multi_rest_count=1)
                if m is not None and m.multi_rest_count > 1
                else m
                for m in measures
            ]
        index = len(cells)
        present = [measure for measure in measures if measure is not None]
        cells.append(
            _Cell(
                index,
                measures,
                style.minimum_measure_width,
                forced_system=any(measure.new_system for measure in present),
                forced_page=any(measure.new_page for measure in present),
                collapsed_before=source_index - index,
            )
        )
        source_index += count
    shortest = _system_common_shortest_duration(cells)
    grouped = any(end - start > 1 for start, end in _part_groups(parts))
    if len(parts) == 1 and any(measure.repeat_start for measure in source_measures[0]):
        grouped = any(
            _measure_render_lanes(_visual_events(measure)) is not None
            for measure in source_measures[0]
        )
    repeat_x = _opening_geometry(
        style, len(parts) > 1 or grouped, grouped, True, has_brace=has_brace
    )[2]
    # The style is identical for every cell, so hash it once per layout.
    style_key = repr(style) if spacing_cache is not None else ""
    barline_stroke = _barline_stroke(style)
    # Dense layouts shrink the regular gutter, but the dots retain their size
    # and barline-relative offsets. Reserve both repeat edges before wrapping.
    start_shift = max(0.0, repeat_x - style.margin_left)
    end_shift = max(0.0, barline_stroke * _BARLINE_THICK_RATIO / 2 - style.margin_right)
    start_repeat_inset = (
        start_shift
        + (_REPEAT_START_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
        + style.accidental_clearance
    )
    end_repeat_inset = (
        end_shift
        + (_REPEAT_END_DOT_OFFSET + _REPEAT_DOT_RADIUS_RATIO) * barline_stroke
        + style.accidental_clearance
    )
    for cell in cells:
        profile = _cached_spacing_profile(
            spacing_cache, cell.measures, style, style_key, shortest
        )
        cell.spacing = profile
        if any(m is not None and m.repeat_start for m in cell.measures):
            cell.edge_left = max(0.0, start_repeat_inset - style.barline_gutter)
        if any(m is not None and m.repeat_end for m in cell.measures):
            cell.edge_right = max(0.0, end_repeat_inset - style.barline_gutter)
        elif end_shift > 0 and any(
            cell.source_index + (m.multi_rest_count if m is not None else 1)
            == len(track)
            for m, track in zip(cell.measures, source_measures, strict=True)
        ):
            cell.edge_right = max(
                0.0, end_shift + 4.1 * barline_stroke - style.barline_gutter
            )
        gutters = 2 * style.barline_gutter + cell.edge_left + cell.edge_right
        cell.minimum_width = profile.minimum_width + gutters
        if any(m is not None and m.multi_rest_count > 1 for m in cell.measures):
            cell.minimum_width = max(
                cell.minimum_width, style.note_size * 3.2 + gutters
            )
        if cell.index:
            cell.attributes = _changed_measure_attributes(
                cell.measures, cells[cell.index - 1].measures
            )
            cell.minimum_width = max(
                cell.minimum_width,
                max(
                    (
                        _measure_attribute_box(label, style).right + 4.0
                        for labels in cell.attributes.values()
                        for label in labels
                    ),
                    default=0.0,
                ),
            )
        cell.width = max(
            style.minimum_measure_width,
            cell.minimum_width,
            profile.natural_width + gutters,
        )
        current = cell.measures[0]
        previous = cells[cell.index - 1].measures[0] if cell.index else None
        if current is not None and previous is not None:
            cell.tempo_change = current.tempo != previous.tempo
            if cell.tempo_change:
                header_width = _tempo_header_min_width(current, style)
                cell.minimum_width = max(cell.minimum_width, header_width)
                cell.width = max(cell.width, header_width)
    return cells


def _document_chord_layer_style(
    parts: list[list[JianpuScore]], style: PublicationStyle
) -> PublicationStyle:
    """Align equal-size chord stacks to the largest attachment-safe layer gap."""
    max_layers = max(
        (
            len(event.pitches)
            for part in parts
            for score in part
            for measure in score.measures
            for event in measure.events
        ),
        default=1,
    )
    if max_layers < 2:
        return style
    gaps = [style.chord_layer_gap] * (max_layers - 1)
    resolved = style
    for _ in range(4):
        resolved = replace(resolved, chord_layer_gaps=tuple(gaps))
        required = list(gaps)
        for part in parts:
            for score in part:
                for measure in score.measures:
                    for event in measure.events:
                        if len(event.pitches) < 2:
                            continue
                        rows = pitch_layouts(event, resolved)
                        chord_size_index = len(rows) - 2
                        required[chord_size_index] = max(
                            required[chord_size_index],
                            *(
                                lower.y - upper.y
                                for upper, lower in zip(rows, rows[1:], strict=False)
                            ),
                        )
        if required == gaps:
            break
        gaps = required
    return replace(resolved, chord_layer_gaps=tuple(gaps))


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
            result.extend((measure, items) for items in sequences)
    return result


def _spacing_profile(
    measures: list[Measure | None],
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> MeasureSpacing:
    lanes: list[SpacingLane] = []
    for measure, events in _spacing_lanes(measures):
        items = []
        for event in events:
            layout = measure_event_layout(replace(event, lyric=None, lyrics={}), style)
            parts = list(layout.parts)
            if _rhythm_line_count(event):
                extent = (
                    style.rhythm_line_break_segment_extent
                    if style.break_beams_at_beat
                    else style.rhythm_line_side_extent
                )
                parts.append(VisualPart("rhythm-edge", InkBox(-extent, 0, extent, 0)))
            items.append(SpacingItem(event, tuple(parts)))
        lanes.append(SpacingLane(tuple(items), tuple(_beat_boundaries(measure))))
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
    duration = max(
        (measure.duration for measure in measures if measure is not None),
        default=Fraction(1),
    )
    return measure_spacing(
        tuple(lanes), duration, style, common_shortest=common_shortest
    )
