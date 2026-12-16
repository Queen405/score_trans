from __future__ import annotations
from ....domain.score.voices import (
    LaneKey,
    lane_key,
)
from .layout_types import (
    _System,
    _SystemVerticalMetrics,
)
from .staff_groups import _opening_geometry, _staff_brace_offset, _opening_edges
from .style import PublicationStyle
from .visual_events import _visual_events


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


def _label_edges(
    style: PublicationStyle,
    part_keys: list[list[LaneKey]],
    part_groups: list[tuple[int, int]],
    brace_groups: tuple[tuple[int, int], ...],
    starts_with_repeat: bool,
) -> tuple[float, list[float]]:
    bracketed = {
        start
        for start, end in part_groups or ()
        if end - start > 1 or len(part_keys[start]) > 1
    }
    brace_starts = {a for a, _ in brace_groups}
    nested = set(brace_groups).difference(part_groups or ())
    connector, stem_x, _ = _opening_geometry(
        style,
        len(part_keys) > 1 or bool(bracketed),
        bool(bracketed),
        starts_with_repeat,
        has_brace=bool(brace_starts),
    )
    label_left = max(1.0, style.margin_left, connector + style.stroke_width / 2 + 2.0)
    brace_left = (stem_x if nested else connector) - _staff_brace_offset(style)
    brackets = [pair for pair in part_groups if pair[0] in bracketed]
    return label_left, _opening_edges(
        len(part_keys), set(brace_groups), brackets, (brace_left, stem_x, connector)
    )
