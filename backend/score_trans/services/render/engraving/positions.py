"""在共同的节拍边界上分配同一列音符的位置。"""

from __future__ import annotations

from dataclasses import replace
from fractions import Fraction

from ....models.score import (
    Event,
    Measure,
)
from .cells import _spacing_profile
from .style import PublicationStyle


def _shared_cell_positions(
    measures: list[Measure | None],
    x: float,
    width: float,
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> dict[Fraction, float]:
    profile = _spacing_profile(measures, style, common_shortest=common_shortest)
    return profile.positions(x + style.barline_gutter, x + width - style.barline_gutter)


def _fixed_time_positions(
    events: list[Event],
    left: float,
    right: float,
    measure: Measure,
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> list[float] | None:
    if not events:
        return []
    resolved: list[Event] = []
    cursor = Fraction(0)
    for event in events:
        resolved.append(
            event if event.start is not None else replace(event, start=cursor)
        )
        cursor = (resolved[-1].start or Fraction(0)) + event.duration
    probe = replace(measure, events=resolved)
    profile = _spacing_profile([probe], style, common_shortest=common_shortest)
    positions = profile.positions(left, right)
    return [positions[event.start or Fraction(0)] for event in resolved]


def _event_positions(
    events: list[Event],
    left: float,
    right: float,
    measure: Measure,
    style: PublicationStyle,
    *,
    common_shortest: Fraction | None = None,
) -> list[float]:
    return (
        _fixed_time_positions(
            events, left, right, measure, style, common_shortest=common_shortest
        )
        or []
    )
