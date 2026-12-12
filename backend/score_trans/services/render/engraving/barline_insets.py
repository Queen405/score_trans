"""换行之前为反复点、终止线预留左右空间，避免压缩时遮挡音符。"""

from __future__ import annotations

from dataclasses import dataclass

from ....models.score import JianpuScore, Measure
from .barlines import _barline_stroke
from .lanes import _measure_render_lanes
from .layout_types import (
    _BARLINE_THICK_RATIO,
    _REPEAT_DOT_RADIUS_RATIO,
    _REPEAT_END_DOT_OFFSET,
    _REPEAT_START_DOT_OFFSET,
    _Cell,
)
from .staff_groups import _opening_geometry, _part_groups
from .style import PublicationStyle
from .visual_events import _visual_events


@dataclass(frozen=True, slots=True)
class _BarInsets:
    repeat_start: float
    repeat_end: float
    final: float


def bar_insets(
    parts: list[list[JianpuScore]],
    source_measures: list[list[Measure]],
    style: PublicationStyle,
    has_brace: bool,
) -> _BarInsets:
    grouped = any(end - start > 1 for start, end in _part_groups(parts))
    if len(parts) == 1 and any(measure.repeat_start for measure in source_measures[0]):
        grouped = any(
            _measure_render_lanes(_visual_events(measure)) is not None
            for measure in source_measures[0]
        )
    repeat_x = _opening_geometry(
        style, len(parts) > 1 or grouped, grouped, True, has_brace=has_brace
    )[2]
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
    return _BarInsets(
        max(0.0, start_repeat_inset - style.barline_gutter),
        max(0.0, end_repeat_inset - style.barline_gutter),
        max(0.0, end_shift + 4.1 * barline_stroke - style.barline_gutter)
        if end_shift > 0
        else 0.0,
    )


def set_edges(cell: _Cell, tracks: list[list[Measure]], insets: _BarInsets) -> None:
    present = [m for m in cell.measures if m is not None]
    if any(m.repeat_start for m in present):
        cell.edge_left = insets.repeat_start
    if any(m.repeat_end for m in present):
        cell.edge_right = insets.repeat_end
    elif insets.final and any(
        cell.source_index + (m.multi_rest_count if m is not None else 1) == len(track)
        for m, track in zip(cell.measures, tracks, strict=True)
    ):
        cell.edge_right = insets.final
