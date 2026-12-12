from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from ....models.common.errors import RenderError
from ....models.score import Event
from .geometry_types import VisualPart
from .spacing_constraints import Edges, SpacingGrid
from .style import PublicationStyle


@dataclass(frozen=True, slots=True)
class SpacingItem:
    event: Event
    parts: tuple[VisualPart, ...]

    @property
    def start(self) -> Fraction:
        return self.event.start or Fraction(0)


@dataclass(frozen=True, slots=True)
class SpacingLane:
    items: tuple[SpacingItem, ...]
    boundaries: tuple[Fraction, ...] = ()
    rhythmic: bool = True


@dataclass(frozen=True, slots=True)
class MeasureSpacing:
    """One feasible hard/natural profile used by measurement and every renderer."""

    times: tuple[Fraction, ...]
    hard: tuple[float, ...]
    natural: tuple[float, ...]
    weights: tuple[float, ...]
    max_extension: float = 56.0
    has_short_note_gaps: bool = False
    has_beat_gaps: bool = False
    short_note_tail_limit: float = 0.0

    @property
    def minimum_width(self) -> float:
        return self.hard[-1]

    @property
    def natural_width(self) -> float:
        return self.natural[-1]

    def positions(self, left: float, right: float) -> dict[Fraction, float]:
        available = right - left
        if available < self.minimum_width - 1e-6:
            raise RenderError("小节符号超出可用宽度；请减少每行小节数或调整字号")
        if available < self.natural_width:
            elastic = self.natural_width - self.minimum_width
            scale = (available - self.minimum_width) / elastic if elastic > 0 else 0.0
            coordinates = [
                hard + scale * (natural - hard)
                for hard, natural in zip(self.hard, self.natural, strict=True)
            ]
        else:
            spare = available - self.natural_width
            weight_sum = sum(self.weights) or 1.0
            extensions = [spare * weight / weight_sum for weight in self.weights]
            # Do not let full-system justification create a huge hole between
            # mixed-duration notes. Scale all extensions together so tuplet and
            # rhythmic weight ratios remain intact; unused slack stays at the end.
            largest_extension = max(extensions, default=0.0)
            extension_scale = (
                min(1.0, self.max_extension / largest_extension)
                if (largest_extension > 0 and len(self.times) > 3)
                else 1.0
            )
            if self.short_note_tail_limit > 0:
                distributed = spare * extension_scale
                limit = self.short_note_tail_limit
                # Keep a bounded share of justification at the end of the measure
                # so it cannot fully cancel changes to the uniform short-note gaps.
                extension_scale *= 1 - limit / (4 * limit + distributed)
            cumulative = 0.0
            coordinates = [0.0]
            for index, extension in enumerate(extensions, 1):
                cumulative += extension * extension_scale
                coordinates.append(self.natural[index] + cumulative)
        # Index zero is the left boundary; the final time is the right boundary.
        return {
            time: left + coordinates[index + 1]
            for index, time in enumerate(self.times[:-1])
        }


def duration_spring(
    duration: Fraction, shortest: Fraction, style: PublicationStyle
) -> float:
    if duration <= 0 or shortest <= 0:
        return 0.0
    ratio = float(duration / shortest)
    if ratio >= 1:
        return style.minimum_event_gap + style.spacing_increment * math.log2(ratio)
    return max(0.0, style.minimum_event_gap * ratio)


def _collision_distance(
    left: SpacingItem, right: SpacingItem, clearance: float
) -> float:
    return max(
        (
            a.ink_box.right - b.ink_box.left + clearance
            for a in left.parts
            for b in right.parts
            if a.role != "rhythm-edge"
            and b.role != "rhythm-edge"
            and a.ink_box.top < b.ink_box.bottom + clearance
            and b.ink_box.top < a.ink_box.bottom + clearance
        ),
        default=0.0,
    )


def _time_grid(
    lanes: tuple[SpacingLane, ...], items: list[SpacingItem], duration: Fraction
) -> SpacingGrid:
    end = max([duration, *(item.start + item.event.duration for item in items)])
    end = max(end, Fraction(1, 64))
    times = sorted({Fraction(0), end, *(item.start for item in items)})
    indices = {time: index + 1 for index, time in enumerate(times)}
    end_index = indices[end]
    tuplet_ranges: set[tuple[int, int]] = set()
    for lane in lanes:
        groups: dict[str, list[int]] = {}
        for item in lane.items:
            if item.event.tuplet_id:
                groups.setdefault(item.event.tuplet_id, []).append(indices[item.start])
        tuplet_ranges.update(
            (min(group), max(group)) for group in groups.values() if len(group) > 1
        )

    return SpacingGrid(times, indices, end_index, tuplet_ranges)


def _hard_edges(
    lanes: tuple[SpacingLane, ...],
    items: list[SpacingItem],
    grid: SpacingGrid,
    style: PublicationStyle,
) -> Edges:
    edges: dict[tuple[int, int], float] = {}

    def constrain(start: int, stop: int, distance: float) -> None:
        if stop > start:
            key = (start, stop)
            edges[key] = max(edges.get(key, 0.0), distance)

    for index in range(grid.end_index):
        constrain(index, index + 1, 0.0)
    for item in items:
        index = grid.indices[item.start]
        left_ink = min((part.ink_box.left for part in item.parts), default=0.0)
        right_ink = max((part.ink_box.right for part in item.parts), default=0.0)
        constrain(0, index, style.event_clearance - left_ink)
        constrain(index, grid.end_index, right_ink + style.event_clearance)
    for lane in lanes:
        ordered = sorted(lane.items, key=lambda item: item.start)
        for index, first in enumerate(ordered):
            for second in ordered[index + 1 :]:
                constrain(
                    grid.indices[first.start],
                    grid.indices[second.start],
                    _collision_distance(first, second, style.event_clearance),
                )

    return edges


def _common_duration(lanes: tuple[SpacingLane, ...]) -> Fraction:
    durations = [
        item.event.duration
        for lane in lanes
        if lane.rhythmic
        for item in lane.items
        if item.event.duration > 0
    ]
    counts = Counter(durations)
    return (
        min(min(counts, key=lambda value: (-counts[value], value)), Fraction(1, 2))
        if counts
        else Fraction(1, 2)
    )


def _beat_crossings(lanes: tuple[SpacingLane, ...]) -> set[Fraction]:
    beat_crossings: set[Fraction] = set()
    for lane in lanes:
        if not lane.rhythmic:
            continue
        for boundary, following in zip(lane.boundaries, lane.boundaries[1:]):
            group = [item for item in lane.items if boundary <= item.start < following]
            if len(group) > 1:
                beat_crossings.add(following)

    return beat_crossings


@dataclass(frozen=True, slots=True)
class _GapRule:
    shortest: Fraction
    mixed_subdivisions: bool
    uniform_beat_groups: bool
    beat_crossings: set[Fraction]
    beat_gap_scale: float


@dataclass(frozen=True, slots=True)
class _Gap:
    width: float
    weight: float
    short: bool
    beat: bool


def _gap(
    start: Fraction,
    stop: Fraction,
    grid: SpacingGrid,
    style: PublicationStyle,
    rule: _GapRule,
    hard_gap: float,
) -> _Gap:
    fixed_layout = bool(style.measures_per_system)
    has_short_note_gaps = False
    delta = stop - start
    reference_spring = duration_spring(delta, rule.shortest, style)
    spring = reference_spring
    # 休止符和音符按相同时值分配空间。
    short = delta <= Fraction(1, 2)
    same_tuplet = any(
        first <= grid.indices[start] < grid.indices[stop] <= last
        for first, last in grid.tuplet_ranges
    )
    short_extra = 0.0
    if same_tuplet:
        spring = max(18.0, style.minimum_event_gap * 0.72)
    elif fixed_layout and short:
        if rule.mixed_subdivisions:
            has_short_note_gaps = True
            short_extra = spring * max(
                0.0, style.short_note_gap_scale - style.uniform_short_note_gap_scale
            )
        spring *= style.uniform_short_note_gap_scale
    elif short:
        has_short_note_gaps = True
        spring *= style.short_note_gap_scale
    # 只调整弹性间距，保留密集小节的最小宽度。
    beat_boundary = (
        (rule.mixed_subdivisions or rule.uniform_beat_groups)
        and stop in rule.beat_crossings
        and stop != grid.times[-1]
        and not same_tuplet
    )
    natural_gap = max(hard_gap, spring)
    extra = 0.0
    if beat_boundary:
        beat_spring = reference_spring if fixed_layout else spring
        ratio = 0.08 if rule.uniform_beat_groups else style.beat_boundary_ratio
        extra = min(style.beat_boundary_gap, beat_spring * ratio) * rule.beat_gap_scale
        # Keep the regular beat accent independent of short-note compaction.
        natural_gap += (
            min(style.beat_boundary_gap, max(hard_gap, reference_spring) * ratio)
            * rule.beat_gap_scale
            if rule.uniform_beat_groups
            else extra
        )
    elif rule.uniform_beat_groups and stop != grid.times[-1]:
        reduction = (
            min(style.beat_boundary_gap * 0.5, spring * 0.04) * rule.beat_gap_scale
        )
        natural_gap -= min(reduction, (natural_gap - hard_gap) * 0.2)
        spring -= reduction
    weight = (
        spring
        + short_extra
        + (extra if fixed_layout or rule.uniform_beat_groups else 0.0)
    )
    if same_tuplet:
        # The minimum engraving gap keeps tuplet symbols clear. Use elapsed
        # musical time, rather than that gap, to distribute spare width.
        weight = reference_spring
        if short:
            if fixed_layout and not rule.mixed_subdivisions:
                weight *= style.uniform_short_note_gap_scale
            else:
                weight *= style.short_note_gap_scale
                has_short_note_gaps = True

    return _Gap(
        natural_gap + short_extra, max(1e-6, weight), has_short_note_gaps, beat_boundary
    )


def measure_spacing(
    lanes: tuple[SpacingLane, ...],
    duration: Fraction,
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> MeasureSpacing:
    items = [item for lane in lanes for item in lane.items]

    grid = _time_grid(lanes, items, duration)
    times, tuplet_ranges = grid.times, grid.tuplet_ranges
    edges = _hard_edges(lanes, items, grid, style)
    hard = grid.solve(edges)
    natural_edges = dict(edges)
    beat_crossings = _beat_crossings(lanes)
    weights = [0.0]
    mixed_subdivisions = len({b - a for a, b in zip(times, times[1:])}) > 1
    fixed_layout = bool(style.measures_per_system)
    uniform_beat_groups = (
        not mixed_subdivisions
        and not tuplet_ranges
        and style.break_beams_at_beat
        and times[1] <= Fraction(1, 2)
        and any(stop in beat_crossings for stop in times[1:-1])
    )
    beat_gap_scale = (
        style.fixed_beat_gap_ratio if fixed_layout else style.automatic_beat_gap_scale
    )

    rule = _GapRule(
        common_shortest or _common_duration(lanes),
        mixed_subdivisions,
        uniform_beat_groups,
        beat_crossings,
        beat_gap_scale,
    )
    has_short_note_gaps = False
    has_beat_gaps = False
    for start, stop in zip(times, times[1:]):
        key = (grid.indices[start], grid.indices[stop])
        gap = _gap(start, stop, grid, style, rule, edges.get(key, 0.0))
        natural_edges[key] = gap.width
        weights.append(gap.weight)
        has_short_note_gaps |= gap.short
        has_beat_gaps |= gap.beat
    natural = grid.solve(natural_edges)
    grid.stretch_tuplets(weights)
    uniform_short_notes = (
        not fixed_layout
        and not mixed_subdivisions
        and not tuplet_ranges
        and has_short_note_gaps
        and len({item.start for lane in lanes if lane.rhythmic for item in lane.items})
        >= 2
    )
    # The first beat stays put. Unallocated justification remains at the end.
    return MeasureSpacing(
        tuple(times),
        hard,
        natural,
        tuple(weights),
        style.max_event_gap,
        has_short_note_gaps=has_short_note_gaps,
        has_beat_gaps=has_beat_gaps,
        short_note_tail_limit=style.minimum_event_gap if uniform_short_notes else 0.0,
    )
