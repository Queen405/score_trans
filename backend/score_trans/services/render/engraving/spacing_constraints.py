"""求满足最小间距的时间列位置，连音组内各列按时值同比例伸展。"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ....models.common.errors import RenderError

Edges = dict[tuple[int, int], float]


@dataclass(frozen=True, slots=True)
class SpacingGrid:
    times: list[Fraction]
    indices: dict[Fraction, int]
    end_index: int
    tuplet_ranges: set[tuple[int, int]]

    def solve(self, requirements: Edges) -> tuple[float, ...]:
        requirements = dict(requirements)
        for _ in range(max(1, self.end_index * (len(self.tuplet_ranges) + 1))):
            incoming: list[list[tuple[int, float]]] = [
                [] for _ in range(self.end_index + 1)
            ]
            for (start, stop), distance in requirements.items():
                incoming[stop].append((start, distance))
            positions = [0.0] * (self.end_index + 1)
            for stop in range(1, self.end_index + 1):
                positions[stop] = max(
                    (positions[start] + distance for start, distance in incoming[stop]),
                    default=0.0,
                )
            changed = False
            for first, last in sorted(self.tuplet_ranges):
                slope = max(
                    (positions[index + 1] - positions[index])
                    / float(self.times[index] - self.times[index - 1])
                    for index in range(first, last)
                )
                for index in range(first, last):
                    distance = slope * float(self.times[index] - self.times[index - 1])
                    key = (index, index + 1)
                    if distance > requirements.get(key, 0.0) + 1e-6:
                        requirements[key] = distance
                        changed = True
            if not changed:
                return tuple(positions)
        raise RenderError("连音组间距约束无法收敛，请检查连音时值")

    def stretch_tuplets(self, weights: list[float]) -> None:
        """另一声部插入时间列时，延展后的连音组仍需保持时值比例。"""
        for _ in range(len(self.tuplet_ranges) + 1):
            changed = False
            for first, last in sorted(self.tuplet_ranges):
                slope = max(
                    weights[index] / float(self.times[index] - self.times[index - 1])
                    for index in range(first, last)
                )
                for index in range(first, last):
                    weight = slope * float(self.times[index] - self.times[index - 1])
                    if weight > weights[index] + 1e-6:
                        weights[index] = weight
                        changed = True
            if not changed:
                break
