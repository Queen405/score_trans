"""按页眉与页脚保护区分页。固定行距和均衡分配在页内结算。"""

from __future__ import annotations

from ....models.common.errors import SystemHeightError
from .duration_layout import _rhythm_line_count
from .fonts import (
    font_registry,
)
from .layout_types import _System
from .staff_layout import _vertical_metrics
from .style import PublicationStyle
from .text_blocks import _measure_text_blocks


def _page_layout_features(
    systems: list[_System], *, fixed_layout: bool
) -> tuple[str, ...]:
    features: set[str] = set()
    if len(systems) > 1:
        features.add("systems")
    for system in systems:
        if len(system.parts) > 1:
            features.add("parts")
        if any(len(part.lanes) > 1 for part in system.parts):
            features.add("voices")
        for cell, width in zip(system.cells, system.widths, strict=True):
            if cell.spacing is not None:
                has_room = width > cell.minimum_width + 1e-6
                # Automatic layout can allocate a larger measure at another setting.
                if cell.spacing.has_short_note_gaps and (has_room or not fixed_layout):
                    features.add("short-notes")
                if cell.spacing.has_beat_gaps and has_room:
                    features.add("beat-gaps")
            for measure in cell.measures:
                if measure is None:
                    continue
                if any(_rhythm_line_count(event) for event in measure.events):
                    features.add("beams")
                for block in _measure_text_blocks(measure):
                    if block.role == "lyric":
                        features.add("lyrics")
                        if (block.lyric_verse or 1) > 1:
                            features.add("lyric-verses")
    return tuple(sorted(features))


def _pagination_limits(style: PublicationStyle) -> tuple[float, float]:
    # Page number baseline is shared with _page_chrome. Use actual ink height,
    # not the baseline, and never spend the tolerance inside the footer band.
    _, ink_top, _, _ = font_registry().ink_bounds("0123456789", style.annotation_size)
    footer_top = style.page_height - 24 + ink_top - style.footer_clearance
    return (
        style.content_bottom + max(0.0, style.pagination_bottom_allowance),
        min(style.page_height - style.footer_reserved, footer_top),
    )


def _pagination_bottom(style: PublicationStyle) -> float:
    return min(_pagination_limits(style))


def _fixed_systems_height(
    page_systems: list[_System],
    style: PublicationStyle,
    pitch: float,
) -> float:
    if not page_systems:
        return 0.0
    first = _vertical_metrics(page_systems[0], style)
    last = _vertical_metrics(page_systems[-1], style)
    return (
        first.above + sum(_fixed_page_pitches(page_systems, style, pitch)) + last.below
    )


def _fixed_pair_pitch(
    left: _System, right: _System, style: PublicationStyle, minimum: float
) -> float:
    return max(
        minimum,
        _vertical_metrics(left, style).below
        + style.system_clearance
        + _vertical_metrics(right, style).above,
    )


def _row_heights(
    systems: list[_System],
    style: PublicationStyle,
    fixed_pitch: float | None,
    compact: bool,
) -> tuple[list[float], list[float], list[float]]:
    reserves: list[float] = []
    if fixed_pitch is None:
        heights = [system.height for system in systems]
        added_heights = [style.system_clearance + height for height in heights[1:]]
    else:
        metrics = [_vertical_metrics(system, style) for system in systems]
        pitches = _fixed_page_pitches(systems, style, fixed_pitch)
        heights = [metric.above + metric.below for metric in metrics]
        # Appending a row replaces the previous last row's descent.
        added_heights = [
            pitch + right.below - left.below
            for pitch, left, right in zip(
                pitches, metrics[:-1], metrics[1:], strict=True
            )
        ]
        if compact:
            reserves = _fixed_gap_reserves(systems, style, pitches)

    return heights, added_heights, reserves


def _paginate(
    systems: list[_System],
    style: PublicationStyle,
    *,
    show_title: bool,
    fixed_pitch: float | None = None,
    compact: bool = False,
) -> list[list[_System]]:
    """Minimize page count, breaking ties at the latest feasible row."""
    if not systems:
        return [[]]

    heights, added_heights, reserves = _row_heights(
        systems, style, fixed_pitch, compact
    )
    count = len(systems)
    bottom = _pagination_bottom(style)
    page_counts = [count + 1] * count + [0]
    next_breaks = [0] * count
    for start in range(count - 1, -1, -1):
        available = bottom - _page_system_top(
            style, first_page=start == 0 and show_title
        )
        height = heights[start]
        reserve = 0.0
        for last in range(start, count):
            if last > start:
                if systems[last].force_page_before:
                    break
                height += added_heights[last - 1]
                if reserves:
                    reserve += reserves[last - 1]
            # Only the existing optical spacing reserve can be reclaimed.
            if height - min(reserve, 0.5 * style.note_size) > available + 1e-6:
                if last != start or not style.page_fill_ratio:
                    break
            end = last + 1
            candidate_count = 1 + page_counts[end]
            if candidate_count <= page_counts[start]:
                page_counts[start] = candidate_count
                next_breaks[start] = end

    if page_counts[0] > count:
        raise SystemHeightError("单个谱表系统超出页面可用高度，请缩小谱面或增大页面")
    pages = []
    start = 0
    while start < count:
        end = next_breaks[start]
        pages.append(systems[start:end])
        start = end
    return pages


def _minimum_system_pitch(style: PublicationStyle) -> float:
    return 0.0 if style.system_gap_is_absolute else style.note_size * 1.8


def _solve_fixed_pagination(
    systems: list[_System], style: PublicationStyle, *, show_title: bool
) -> tuple[float, list[list[_System]]]:
    """Paginate with the same local pair distances used by drawing."""
    minimum = _minimum_system_pitch(style)
    pages = _paginate(systems, style, show_title=show_title, fixed_pitch=minimum)
    if style.balance_systems and not style.system_gap_is_absolute and len(pages) > 1:
        compact_pages = _paginate(
            systems, style, show_title=show_title, fixed_pitch=minimum, compact=True
        )
        if len(compact_pages) < len(pages):
            return minimum, compact_pages
    return minimum, pages


def _fixed_page_pitches(
    page_systems: list[_System], style: PublicationStyle, base_pitch: float
) -> list[float]:
    return [
        _fixed_pair_pitch(left, right, style, base_pitch)
        for left, right in zip(page_systems, page_systems[1:])
    ]


def _fixed_gap_reserves(
    systems: list[_System], style: PublicationStyle, distances: list[float]
) -> list[float]:
    # Only the automatic baseline/optical reserve may yield. Preserve both ink
    # envelopes and the complete user gap, even on the most compressed page.
    return [
        min(
            style.note_size * 0.2,
            max(
                0.0,
                distance
                - _vertical_metrics(left, style).below
                - _vertical_metrics(right, style).above
                - style.system_clearance,
            ),
        )
        for left, right, distance in zip(
            systems[:-1], systems[1:], distances, strict=True
        )
    ]


def _balanced_extra(used: float, available: float, gaps: int, cap: float) -> float:
    if gaps < 2 or available <= 0 or used >= available:
        return 0.0
    fullness = min(1.0, max(0.0, (used / available - 0.35) / 0.25))
    # Leave some slack unallocated so increasing the requested gap still moves rows.
    return min(cap, 0.75 * fullness * (available - used) / gaps)


def _fixed_draw_pitches(
    systems: list[_System],
    style: PublicationStyle,
    pitch: float,
    *,
    first_page: bool,
    fit_content_height: bool,
) -> list[float]:
    distances = _fixed_page_pitches(systems, style, pitch)
    if (
        not distances
        or not style.balance_systems
        or style.max_system_fill_extra == 0
        or fit_content_height
    ):
        return distances
    available = _pagination_bottom(style) - _page_system_top(
        style, first_page=first_page
    )
    used = (
        _vertical_metrics(systems[0], style).above
        + sum(distances)
        + _vertical_metrics(systems[-1], style).below
    )
    cap = min(style.max_system_fill_extra, 0.55 * min(distances))
    slack = available - used
    page_reserve = 0.5 * style.note_size
    if slack < page_reserve:
        reserves = _fixed_gap_reserves(systems, style, distances)
        total = sum(reserves)
        reserve = min(total, page_reserve)
        if reserve and slack < reserve:
            # Blend the usual page fill into the maximum safe compression.
            # Drawing every near-full page flush would cancel slider changes.
            edge_extra = _balanced_extra(
                available - reserve, available, len(distances), cap
            )
            edge_slack = reserve - len(distances) * edge_extra
            remaining = edge_slack * max(0.0, (slack + reserve) / (2 * reserve))
            adjustment = slack - remaining
            if adjustment < 0:
                fraction = min(reserve, -adjustment) / total
                return [
                    d - fraction * r for d, r in zip(distances, reserves, strict=True)
                ]
            return [d + adjustment / len(distances) for d in distances]
    extra = _balanced_extra(used, available, len(distances), cap)
    return [d + extra for d in distances]


def _page_system_gap(
    page_systems: list[_System],
    style: PublicationStyle,
    *,
    page_index: int,
    page_count: int,
    show_title: bool,
    fit_content_height: bool,
) -> float:
    """Return one justified gap for this page without changing system content."""
    base_gap = style.system_clearance
    if fit_content_height or not style.balance_systems or len(page_systems) <= 1:
        return base_gap
    available = _pagination_bottom(style) - _page_system_top(
        style, first_page=page_index == 0 and show_title
    )
    used = sum(system.height for system in page_systems)
    used += (len(page_systems) - 1) * base_gap
    return base_gap + _balanced_extra(
        used, available, len(page_systems) - 1, style.max_system_fill_extra
    )


def _page_system_top(style: PublicationStyle, *, first_page: bool) -> float:
    header = (
        style.first_system_header_height
        if first_page
        else style.continuation_system_header_height
    )
    return style.margin_top + header


def _page_system_positions(
    systems: list[_System],
    style: PublicationStyle,
    *,
    page_index: int,
    page_count: int,
    show_title: bool,
    fixed_pitch: float | None,
    fit_content_height: bool = False,
) -> tuple[list[float], float]:
    """Return the drawing origins and the bottom of the last system's envelope."""
    first_page = page_index == 0 and show_title
    top = _page_system_top(style, first_page=first_page)
    if not systems:
        return [], top

    origins: list[float] = []
    if fixed_pitch is not None:
        metrics = [_vertical_metrics(system, style) for system in systems]
        baseline = top + metrics[0].above
        pitches = _fixed_draw_pitches(
            systems,
            style,
            fixed_pitch,
            first_page=first_page,
            fit_content_height=fit_content_height,
        )
        for metric, pitch in zip(metrics, [*pitches, 0.0], strict=True):
            origins.append(baseline - metric.baseline_offset)
            baseline += pitch
        return origins, baseline + metrics[-1].below

    gap = _page_system_gap(
        systems,
        style,
        page_index=page_index,
        page_count=page_count,
        show_title=show_title,
        fit_content_height=fit_content_height,
    )
    for system in systems:
        origins.append(top)
        top += system.height + gap
    return origins, origins[-1] + systems[-1].height
