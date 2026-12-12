"""合并声线、歌词和跨行记号的上下边界，再决定谱表的垂直位置。"""

from __future__ import annotations

import math
from dataclasses import replace

from ....domain.endings import (
    EndingSpan,
    ending_display_label,
)
from ....domain.voices import (
    LaneKey,
    lane_key,
)
from .attributes import _measure_number_baseline, _system_measure_attribute_rows
from .barlines import (
    _active_lane_offset,
    _barline_stroke,
    _measure_bar_offsets,
    _ordinary_bar_span,
    _voice_bar_sections,
)
from .beams import _rhythm_line_offset
from .duration_layout import _rhythm_line_count
from .fonts import (
    font_registry,
)
from .geometry import measure_event_ink
from .lanes import _lane_probe
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _Cell,
    _PartLabel,
    _PartLayout,
    _System,
    _SystemVerticalMetrics,
)
from .measure_text import _measure_text_layout
from .page_headers import _wrap_title
from .pitch_offsets import _event_pitch_override, _measure_low_octave_positions
from .spanners import _slide_above_reserve
from .staff_groups import _opening_geometry, _staff_brace_offset
from .style import PublicationStyle
from .tuplets import _event_tuplet_spans, _tuplet_layer_gap, _tuplet_reserve
from .visual_events import _multi_rest_axis, _visual_events


def _system_part_layouts(
    cells: list[_Cell],
    widths: list[float],
    style: PublicationStyle,
    part_keys: list[list[LaneKey]],
    *,
    part_groups: list[tuple[int, int]] | None = None,
    brace_starts: tuple[int, ...] = (),
    part_names: dict[int, str] | None = None,
    ending_spans_by_part: list[list[EndingSpan]] | None = None,
    show_measure_numbers: bool = True,
) -> list[_PartLayout]:
    layouts: list[_PartLayout] = []
    starts_with_repeat = any(
        m is not None and m.repeat_start for m in cells[0].measures
    )
    bracketed = {
        start
        for start, end in part_groups or ()
        if end - start > 1 or len(part_keys[start]) > 1
    }
    connector, stem_x, _ = _opening_geometry(
        style,
        len(part_keys) > 1 or bool(bracketed),
        bool(bracketed),
        starts_with_repeat,
        has_brace=bool(brace_starts),
    )
    label_left = max(1.0, style.margin_left, connector + style.stroke_width / 2 + 2.0)
    for index, keys in enumerate(part_keys):
        measures = [
            (cell.measures[index], width)
            for cell, width in zip(cells, widths, strict=True)
            if index < len(cell.measures) and cell.measures[index] is not None
        ]
        pitch_overrides = {
            cell.index: overrides
            for cell, width in zip(cells, widths, strict=True)
            if (
                overrides := _measure_low_octave_positions(
                    cell, index, width, style, keys
                )
            )
        }
        visual = []
        adjusted_pitches = {}
        for cell in cells:
            if index >= len(cell.measures) or (measure := cell.measures[index]) is None:
                continue
            events = _visual_events(measure)
            visual.extend(events)
            for event in events:
                rows = _event_pitch_override(pitch_overrides.get(cell.index), event)
                if rows is not None:
                    adjusted_pitches[id(event)] = rows
        offsets: dict[LaneKey, float] = {}
        previous_bottom = 0.0
        baseline = 0.0
        for rank, key in enumerate(keys):
            events = [event for event in visual if lane_key(event) == key]
            boxes = [
                measure_event_ink(
                    replace(event, lyric=None),
                    style,
                    pitch_rows=adjusted_pitches.get(id(event)),
                )
                for event in events
            ]
            top = min((box.top for box in boxes), default=-29.0)
            bottom = max((box.bottom for box in boxes), default=14.0)
            if any(event.slur_start or event.slur_stop for event in events):
                top -= max(30.0, style.slur_height) + style.spanner_base_clearance
            if any(
                event.slide_start
                or event.slide_stop
                or event.trill_start
                or event.trill_stop
                for event in events
            ):
                top -= _slide_above_reserve(style)
            if any(event.tie_start or event.tie_stop for event in events):
                top -= style.note_size * 0.60
            rhythm = [
                event for event in events if _rhythm_line_count(event) or event.beams
            ]
            if rhythm:
                levels = max(
                    max(
                        _rhythm_line_count(event),
                        max(
                            (int(b.number) for b in event.beams if b.number.isdigit()),
                            default=0,
                        ),
                    )
                    for event in rhythm
                )
                bottom = max(
                    bottom,
                    max(_rhythm_line_offset(event, style) for event in rhythm)
                    + max(0, levels - 1) * style.rhythm_line_level_step
                    + style.stroke_width,
                )
            top -= max((_tuplet_reserve(event, style) for event in events), default=0.0)
            if rank:
                safe_distance = previous_bottom - top + style.voice_clearance
                baseline += (
                    max(0.0, safe_distance) + style.voice_row_gap
                    if style.measures_per_system or style.voice_gap_is_absolute
                    else max(style.voice_row_gap, safe_distance)
                )
            offsets[key] = baseline
            previous_bottom = bottom
        text_offset = max(offsets.values(), default=0.0)
        compact = len(part_keys) > 1
        bar_top = 14.0
        bar_bottom = style.event_baseline + style.note_size * 0.4 if compact else 69.0
        for measure, _ in measures:
            groups = (
                [
                    [e for e in _visual_events(measure) if lane_key(e) == key]
                    for key in keys
                ]
                if keys
                else [_visual_events(measure)]
            )
            for events in groups:
                if not events:
                    continue
                offset = offsets.get(lane_key(events[0]), 0.0)
                top, bottom = _measure_bar_offsets(
                    _lane_probe(measure, events), style, compact=compact
                )
                bar_top = min(bar_top, top + offset)
                bar_bottom = max(bar_bottom, bottom + offset)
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
        annotation_top = math.inf
        repeat_number_baselines: dict[int, float] = {}
        if show_measure_numbers and index == 0:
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
                baseline = _measure_number_baseline(style)
                if previous_repeat_end or measure.repeat_start:
                    baseline = min(
                        baseline,
                        bar_top
                        - _barline_stroke(style) * _BARLINE_THICK_RATIO / 2
                        - style.event_clearance
                        - ink_bottom,
                    )
                    repeat_number_baselines[cell.index] = baseline
                previous_repeat_end = measure.repeat_end
                annotation_top = min(annotation_top, baseline + ink_top)
        annotation_labels: list[tuple[str, float]] = []
        annotation_labels.extend(
            (
                f"*{max(1, int(getattr(measure, 'repeat_count', 1) or 1))}",
                style.measure_number_size,
            )
            for measure, _width in measures
            if max(1, int(getattr(measure, "repeat_count", 1) or 1)) > 1
        )
        if index == 0:
            annotation_labels.extend(
                (f"♩={measure.tempo}", style.annotation_size)
                for measure, _width in measures
                if measure.tempo is not None
            )
        for label, font_size in annotation_labels:
            _left, ink_top, _right, _bottom = font_registry().ink_bounds(
                label, font_size, style.score_label_weight
            )
            annotation_top = min(annotation_top, -9.0 + ink_top)
        for measure, _width in measures:
            if measure.multi_rest_count > 1:
                _, ink_top, _, _ = font_registry().ink_bounds(
                    str(measure.multi_rest_count),
                    style.note_size,
                    style.note_font_weight,
                    font=style.note_font_face,
                )
                top_ink = min(
                    top_ink, _multi_rest_axis(style) - style.note_size * 0.395 + ink_top
                )
        if style.measures_per_system:
            top_ink = min(top_ink, annotation_top)
        ending_bracket_offset = 22.0
        first_index = cells[0].index
        last_index = cells[-1].index
        part_spans = (
            [
                span
                for span in ending_spans_by_part[index]
                if span.stop >= first_index and span.start <= last_index
            ]
            if ending_spans_by_part is not None and index < len(ending_spans_by_part)
            else []
        )
        if part_spans:
            content_top = top_ink
            for event in visual:
                event_top = (
                    style.event_baseline
                    + offsets.get(lane_key(event), 0.0)
                    + measure_event_ink(event, style).top
                )
                if event.slur_start or event.slur_stop:
                    event_top -= (
                        max(30.0, style.slur_height) + style.spanner_base_clearance
                    )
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
                for span in part_spans
            )
            ending_top = -ending_bracket_offset - style.ending_label_gap + label_ink_top
            top_ink = min(top_ink, ending_top)
        label = None
        if (
            (len(part_keys) > 1 or len(offsets) > 1)
            and part_names
            and (name := part_names.get(index))
        ):
            label_edge = (
                connector - _staff_brace_offset(style)
                if index in brace_starts
                else stem_x
                if index in bracketed
                else connector
            )
            name_x = label_edge - 6.0
            advance = font_registry().measure(
                name, style.part_name_size, 500, font="sans"
            )
            size = style.part_name_size * min(
                1.0, max(0.0, name_x - 4.0) / max(1.0, advance)
            )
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
                    label_bottom -= (
                        max(30.0, style.slur_height) + style.spanner_base_clearance
                    )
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
        ordinary_sections = _voice_bar_sections(offsets, visual, style)
        ordinary_span = (
            (ordinary_sections[0][0], ordinary_sections[-1][1])
            if ordinary_sections
            else _ordinary_bar_span(bar_top, bar_bottom, style.event_baseline, style)
        )
        layouts.append(
            _PartLayout(
                lanes=offsets,
                bar_top=bar_top,
                bar_bottom=bar_bottom,
                text_offset=text_offset,
                top_ink=top_ink,
                ending_bracket_offset=ending_bracket_offset,
                repeat_number_baselines=repeat_number_baselines,
                pitch_overrides=pitch_overrides,
                name=label,
                end_bar_sections=ordinary_sections,
                ordinary_bar_span=ordinary_span,
            )
        )
    return layouts


def _pack_system_parts(
    system: _System,
    style: PublicationStyle,
    groups: list[tuple[int, int]],
    *,
    show_measure_numbers: bool,
) -> None:
    """Pack the parts and the system around the same visible envelopes."""
    bounds = [
        _part_vertical_envelope(
            system, index, style, show_measure_numbers=show_measure_numbers
        )
        for index in range(len(system.parts))
    ]
    if not bounds:
        return
    for index, part in enumerate(system.parts):
        top, bottom = bounds[index]
        part.attributes, top = _system_measure_attribute_rows(system, index, style, top)
        bounds[index] = (top, bottom)
        part.offset = 0.0
        if index:
            previous = system.parts[index - 1]
            same_group = any(start <= index - 1 < end - 1 for start, end in groups)
            clearance = style.stroke_width * 2 if same_group else style.note_size * 0.25
            gap = style.part_gap
            if (
                same_group
                and not style.part_gap_is_absolute
                and not style.measures_per_system
            ):
                gap = min(gap, 8.0)
            part.offset = (
                previous.offset + max(0.0, bounds[index - 1][1] - top) + clearance + gap
            )
        part.top_ink = top
        part.height = max(0.0, bottom)
    top = min(
        part.offset + box[0] for part, box in zip(system.parts, bounds, strict=True)
    )
    bottom = max(
        part.offset + box[1] for part, box in zip(system.parts, bounds, strict=True)
    )
    system.top_reserve = -top
    system.height = bottom - top
    system.vertical = _system_vertical_metrics(system, style, top, bottom)


def _part_vertical_envelope(
    system: _System,
    part_index: int,
    style: PublicationStyle,
    *,
    show_measure_numbers: bool,
) -> tuple[float, float]:
    """Visible staff envelope, relative to its origin; no legacy row reserves."""
    part = system.parts[part_index]
    top = math.inf
    bottom = -math.inf
    bar_stroke = (
        max(style.stroke_width, _barline_stroke(style) * _BARLINE_THICK_RATIO) / 2
    )
    staff_y = 0.0
    arc_continues = any(
        (part_index, kind) in system.continuing_spanners for kind in ("slur", "tie")
    )
    if (part_index, "slur") in system.continuing_spanners:
        top = min(
            top,
            staff_y
            + style.event_baseline
            - 20.0
            - max(30.0, style.slur_height)
            - style.spanner_base_clearance,
        )
    if (part_index, "slide") in system.continuing_spanners:
        top = min(
            top,
            staff_y + style.event_baseline - 20.0 - _slide_above_reserve(style),
        )
    if (part_index, "trill") in system.continuing_spanners:
        top = min(
            top,
            staff_y + style.event_baseline - 20.0 - _slide_above_reserve(style),
        )
    if (part_index, "tie") in system.continuing_spanners:
        top = min(top, staff_y + style.event_baseline - 20.0 - style.note_size * 0.60)
    top = min(
        top,
        staff_y + part.top_ink,
        staff_y + part.bar_top - bar_stroke,
    )
    bottom = max(bottom, staff_y + part.bar_bottom + bar_stroke)

    if part.name is not None and not part.name.above:
        _left, ink_top, _right, ink_bottom = font_registry().ink_bounds(
            part.name.text, part.name.size, 500, font="sans"
        )
        baseline = staff_y + part.bar_top + part.name.size * 0.78
        top = min(top, baseline + ink_top)
        bottom = max(bottom, baseline + ink_bottom)

    for cell, width in zip(system.cells, system.widths, strict=True):
        if part_index >= len(cell.measures):
            continue
        measure = cell.measures[part_index]
        if measure is None:
            continue
        pitch_overrides = part.pitch_overrides.get(cell.index)

        annotation_labels: list[tuple[str, float]] = []
        if show_measure_numbers and part_index == 0:
            annotation_labels.append(
                (str(measure.display_number), style.measure_number_size)
            )
        repeat_count = max(1, int(getattr(measure, "repeat_count", 1) or 1))
        if repeat_count > 1:
            annotation_labels.append((f"*{repeat_count}", style.measure_number_size))
        if part_index == 0 and measure.tempo is not None:
            annotation_labels.append((f"♩={measure.tempo}", style.annotation_size))
        for label, font_size in annotation_labels:
            _left, ink_top, _right, ink_bottom = font_registry().ink_bounds(
                label, font_size, style.score_label_weight
            )
            baseline = (
                -9.0
                if label.startswith(("*", "♩"))
                else part.repeat_number_baselines.get(
                    cell.index, _measure_number_baseline(style)
                )
            )
            top = min(top, staff_y + baseline + ink_top)
            bottom = max(bottom, staff_y + baseline + ink_bottom)

        visual_events = _visual_events(measure)
        active_text_offset = _active_lane_offset(visual_events, part.lanes)
        for event in visual_events:
            lane_offset = part.lanes.get(lane_key(event), 0.0)
            subtext_offset = max(0.0, active_text_offset - lane_offset)
            event_baseline = staff_y + style.event_baseline + lane_offset
            pitch_rows = _event_pitch_override(pitch_overrides, event)
            box = measure_event_ink(
                event, style, subtext_offset=subtext_offset, pitch_rows=pitch_rows
            )
            top = min(top, event_baseline + box.top - _tuplet_reserve(event, style))
            bottom = max(bottom, event_baseline + box.bottom)
            if event.slur_start or event.slur_stop:
                top = min(
                    top,
                    event_baseline
                    + box.top
                    - style.spanner_base_clearance
                    - style.note_size * 1.2
                    - 1.0
                    - (
                        _tuplet_layer_gap(event.tuplet_count or 3, style)
                        if _event_tuplet_spans(event)
                        else 0.0
                    ),
                )
            if (
                event.slide_start
                or event.slide_stop
                or event.trill_start
                or event.trill_stop
            ):
                top = min(
                    top,
                    event_baseline + box.top - _slide_above_reserve(style) - 1.0,
                )
            if arc_continues or event.tie_start or event.tie_stop:
                top = min(top, event_baseline + box.top - style.note_size * 0.60)

        text_y = staff_y + part.text_offset
        for layout in _measure_text_layout(
            measure, 0.0, width, text_y, style, pitch_overrides=pitch_overrides
        ):
            top = min(top, layout.bbox.y)
            bottom = max(bottom, layout.bbox.y + layout.bbox.height)
    return top, bottom


def _system_vertical_metrics(
    system: _System, style: PublicationStyle, top: float, bottom: float
) -> _SystemVerticalMetrics:
    first_part = system.parts[0]
    active_lanes = {
        lane_key(event)
        for cell in system.cells
        if cell.measures and cell.measures[0] is not None
        for event in _visual_events(cell.measures[0])
    }
    first_lane_offset = next(
        (offset for key, offset in first_part.lanes.items() if key in active_lanes),
        0.0,
    )
    baseline = first_part.offset + style.event_baseline + first_lane_offset
    return _SystemVerticalMetrics(baseline - top, baseline - top, bottom - baseline)


def _vertical_metrics(
    system: _System, style: PublicationStyle
) -> _SystemVerticalMetrics:
    if system.vertical is not None:
        return system.vertical
    baseline_offset = min(style.event_baseline, system.height)
    return _SystemVerticalMetrics(
        baseline_offset,
        baseline_offset,
        max(0.0, system.height - baseline_offset),
    )
