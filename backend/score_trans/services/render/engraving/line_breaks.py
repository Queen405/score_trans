"""自动与固定小节数分行，共用行宽与跨行代价计算。"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import replace
from typing import Any

from ....domain.notation.endings import (
    EndingSpan,
)
from ....domain.score.voices import (
    LaneKey,
    group_event_lanes,
    lane_key,
)
from ....models.common.errors import RenderError
from .incremental import (
    RenderPlanCache,
    layout_signature,
)
from .lanes import _measure_render_lanes
from .layout_types import _Cell, _PartLayout, _System
from .staff_layout import _pack_system_parts, _system_part_layouts
from .style import PublicationStyle
from .visual_events import _visual_events


def _continuing_spanners_by_cell(
    cells: list[_Cell],
) -> list[set[tuple[int, str]]]:
    """Return active part-level spanners immediately before each cell."""

    states: list[set[tuple[int, str]]] = []
    active: Counter[tuple[int, str]] = Counter()
    for cell in cells:
        states.append({key for key, count in active.items() if count > 0})
        for part_index, measure in enumerate(cell.measures):
            if measure is None:
                continue
            for event in measure.events:
                for kind in ("tie", "slur", "slide", "trill"):
                    key = (part_index, kind)
                    if getattr(event, f"{kind}_stop") and active[key] > 0:
                        active[key] -= 1
                    if getattr(event, f"{kind}_start"):
                        active[key] += 1
    return states


def _cached_system_part_layouts(
    layout_cache: RenderPlanCache | None,
    row: list[_Cell],
    widths: Any,
    style: PublicationStyle,
    part_keys: Any,
    **kwargs: Any,
) -> list[_PartLayout]:
    """Memoise ``_system_part_layouts``, which dominates row planning.

    Pure function of its arguments, so a signature hit is identical to a fresh
    call. Layouts are treated as immutable by the caller.
    """
    if layout_cache is None:
        return _system_part_layouts(row, widths, style, part_keys, **kwargs)
    signature = layout_signature(
        measures=[m for cell in row for m in cell.measures],
        widths=tuple(widths),
        part_keys=part_keys,
        kwargs=kwargs,
    )
    cached = layout_cache.get_layout(signature)
    if cached is not None:
        return cached
    layouts = _system_part_layouts(row, widths, style, part_keys, **kwargs)
    layout_cache.put_layout(signature, layouts)
    return layouts


def _break_systems(
    cells: list[_Cell],
    style: PublicationStyle,
    part_count: int,
    *,
    part_groups: list[tuple[int, int]] | None = None,
    brace_groups: tuple[tuple[int, int], ...] = (),
    part_names: dict[int, str] | None = None,
    ending_spans_by_part: list[list[EndingSpan]] | None = None,
    reserve_number_space: bool = True,
    layout_cache: RenderPlanCache | None = None,
) -> list[_System]:
    if not cells:
        return []
    systems: list[_System] = []
    part_keys: list[list[LaneKey]] = []
    for index in range(part_count):
        events = [
            event
            for cell in cells
            if index < len(cell.measures) and cell.measures[index] is not None
            for event in _visual_events(cell.measures[index])
        ]
        polyphonic = any(
            index < len(cell.measures)
            and cell.measures[index] is not None
            and _measure_render_lanes(_visual_events(cell.measures[index])) is not None
            for cell in cells
        )
        part_keys.append(
            [key for key, _ in group_event_lanes(events)] if polyphonic else []
        )
    continuation_states = _continuing_spanners_by_cell(cells)
    start = 0
    measures_per_system = style.measures_per_system
    fixed_plan = (
        _fixed_system_plan(cells, style, measures_per_system)
        if measures_per_system
        else []
    )
    ends = (
        [end for end, _widths in fixed_plan]
        if measures_per_system
        else _optimal_system_ends(cells, style)
    )
    for row_index, end in enumerate(ends):
        row = cells[start:end]
        widths = (
            fixed_plan[row_index][1]
            if measures_per_system
            else _system_widths(row, style, fill=end != len(cells))
        )
        layouts = _cached_system_part_layouts(
            layout_cache,
            row,
            widths,
            style,
            part_keys,
            part_groups=part_groups or [],
            brace_groups=brace_groups,
            part_names=part_names if row_index == 0 else None,
            ending_spans_by_part=ending_spans_by_part,
            reserve_number_space=reserve_number_space,
        )
        system = _System(
            row,
            widths,
            0.0,
            force_page_before=bool(row and row[0].forced_page),
            parts=[replace(part) for part in layouts],
            continuing_spanners=continuation_states[start],
        )
        _pack_system_parts(
            system, style, part_groups or [], reserve_number_space=reserve_number_space
        )
        systems.append(system)
        start = end
    return systems


def _boundary_penalties(cells: list[_Cell], style: PublicationStyle) -> list[float]:
    """Track spans through every measure, matching the drawing stop/start order."""
    penalties = [0.0]
    active: dict[tuple[int, LaneKey, str], bool] = {}
    for cell in cells:
        penalty = 0.0
        for part, measure in enumerate(cell.measures):
            if measure is None:
                continue
            last_lyric = None
            for event in measure.events:
                for kind in ("slur", "tie", "slide", "trill"):
                    key = (part, lane_key(event), kind)
                    if getattr(event, f"{kind}_stop"):
                        active[key] = False
                    if getattr(event, f"{kind}_start"):
                        active[key] = True
                if event.lyric:
                    last_lyric = event.lyric
            if last_lyric and not last_lyric.rstrip().endswith(
                tuple("。，；！？.,;!?")
            ):
                penalty += style.lyric_break_penalty
        penalty += sum(
            style.slur_break_penalty
            if kind in {"slur", "trill"}
            else style.tie_break_penalty
            for (_, _lane, kind), opened in active.items()
            if opened
        )
        penalties.append(penalty)
    return penalties


def _system_widths(
    row: list[_Cell], style: PublicationStyle, *, fill: bool
) -> list[float]:
    minimum = [cell.minimum_width or cell.width for cell in row]
    natural = [max(low, cell.width) for cell, low in zip(row, minimum, strict=True)]
    total_min = sum(minimum)
    if total_min > style.content_width + 1e-6:
        number = (
            row[0].measures[0].display_number
            if row and row[0].measures and row[0].measures[0]
            else (row[0].index + 1 if row else 1)
        )
        raise RenderError(
            f"第 {number} 小节符号超出页面可用宽度，请缩小音符字号或左右页边距"
        )
    total = sum(natural)
    target = (
        style.content_width
        if fill or total >= style.content_width * style.last_line_fill_threshold
        else total
    )
    return _distribute_widths(minimum, natural, target, style)


def _distribute_widths(
    minimum: list[float], natural: list[float], target: float, style: PublicationStyle
) -> list[float]:
    total_min = sum(minimum)
    total = sum(natural)
    if target < total:
        elasticity = total - total_min
        ratio = (target - total_min) / elasticity if elasticity else 0.0
        return [
            low + ratio * (ideal - low)
            for low, ideal in zip(minimum, natural, strict=True)
        ]
    weights = [max(1.0, ideal - 2 * style.barline_gutter) for ideal in natural]
    return [
        ideal + (target - total) * weight / sum(weights)
        for ideal, weight in zip(natural, weights, strict=True)
    ]


def _initial_fixed_system_ends(
    cells: list[_Cell], style: PublicationStyle, measures_per_system: int
) -> list[int]:
    """Prefer the requested count; fewer bars only when hard widths cannot fit."""
    ends = []
    start = 0
    while start < len(cells):
        end = start
        width = 0.0
        while end < min(start + measures_per_system, len(cells)):
            cell = cells[end]
            if end > start and (cell.forced_system or cell.forced_page):
                break
            minimum = cell.minimum_width or cell.width
            if width + minimum > style.content_width + 1e-6:
                if end == start:
                    _system_widths([cell], style, fill=True)
                break
            width += minimum
            end += 1
        ends.append(end)
        start = end
    return ends


def _fixed_system_plan(
    cells: list[_Cell], style: PublicationStyle, count: int
) -> list[tuple[int, list[float]]]:
    """Align cells to shared columns where that preserves the feasible rows."""
    ends = _initial_fixed_system_ends(cells, style, count)
    columns: list[list[_Cell]] = [[] for _ in range(count)]
    start = 0
    for end in ends:
        for index, cell in enumerate(cells[start:end]):
            columns[index].append(cell)
        start = end
    minimum = [
        max((cell.minimum_width or cell.width for cell in column), default=0.0)
        for column in columns
    ]
    if sum(minimum) <= style.content_width + 1e-6:
        fallback = sum(cell.width for cell in cells) / max(1, len(cells))
        natural = [
            max(
                minimum[index],
                sum(cell.width for cell in column) / len(column)
                if column
                else fallback,
            )
            for index, column in enumerate(columns)
        ]
        template = _distribute_widths(minimum, natural, style.content_width, style)
        result = []
        start = 0
        for end in ends:
            result.append((end, template[: end - start]))
            start = end
        return result

    # A fixed grid can guide alignment but cannot consume an extra column and
    # force a break when the bars fit at their actual widths.
    column_width = style.content_width / count
    result = []
    start = 0
    for end in ends:
        row = cells[start:end]
        natural_end = (
            end == len(cells) or cells[end].forced_system or cells[end].forced_page
        )
        if (len(row) == count or natural_end) and all(
            (cell.minimum_width or cell.width) <= column_width + 1e-6 for cell in row
        ):
            widths = [column_width] * len(row)
        else:
            widths = _system_widths(
                row, style, fill=len(row) == count or not natural_end
            )
        result.append((end, widths))
        start = end
    return result


def _optimal_system_ends(cells: list[_Cell], style: PublicationStyle) -> list[int]:
    """Shortest path over feasible rows; width bounds keep candidates local."""
    count = len(cells)
    penalties = _boundary_penalties(cells, style)
    costs = [math.inf] * (count + 1)
    following = [count] * count
    costs[count] = 0.0
    for start in range(count - 1, -1, -1):
        width = 0.0
        minimum = 0.0
        for end in range(start + 1, count + 1):
            if end > start + 1 and (
                cells[end - 1].forced_system or cells[end - 1].forced_page
            ):
                break
            width += cells[end - 1].width
            minimum += cells[end - 1].minimum_width
            if minimum > style.content_width + 1e-6 and end > start + 1:
                break
            ratio = width / style.content_width
            if ratio > style.max_system_overflow_ratio and end > start + 1:
                break
            ragged_last = end == count and ratio < style.last_line_fill_threshold
            badness = 0.0 if ragged_last else abs(1.0 - ratio) ** 3 * 1000.0
            if end - start == 1 and count > 1 and ratio < 0.6:
                badness += style.singleton_system_penalty
            forced = end < count and (
                cells[end].forced_system or cells[end].forced_page
            )
            if end < count and not forced:
                badness += penalties[end]
            total = badness + costs[end]
            if total < costs[start]:
                costs[start] = total
                following[start] = end
    ends = []
    start = 0
    while start < count:
        start = following[start]
        ends.append(start)
    return ends
