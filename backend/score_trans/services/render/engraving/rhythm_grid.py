"""分谱共享的最短时值与拍组边界。"""

from __future__ import annotations

from collections import Counter
from fractions import Fraction

from ....models.score import (
    Measure,
)
from .layout_types import _Cell
from .rhythm import beat_group_boundaries
from .visual_events import _visual_events


def _system_common_shortest_duration(cells: list[_Cell]) -> Fraction:
    """Return the prevailing shortest duration across the measures in a system."""
    shortest_per_cell: list[Fraction] = []
    for cell in cells:
        durations = [
            event.duration
            for measure in cell.measures
            if measure is not None
            for event in _visual_events(measure)
            if event.duration > 0
        ]
        if durations:
            shortest_per_cell.append(min(durations))
    if not shortest_per_cell:
        return Fraction(1, 2)
    counts = Counter(shortest_per_cell)
    prevailing = min(counts, key=lambda value: (-counts[value], value))
    return min(prevailing, Fraction(1, 2))


def _beat_boundaries(measure: Measure) -> list[Fraction]:
    return beat_group_boundaries(measure)
