from __future__ import annotations
from fractions import Fraction
from math import gcd, lcm
from ....models.score import Event
from ...notation.jianpu_tokens import (
    duration_affixes,
    tuplet_normal_notes,
)


def _can_write_weight(event: Event, weight: Fraction) -> bool:
    try:
        duration_affixes(weight, allow_whole=event.kind != "rest")
    except ValueError:
        return False
    return True


def _tuplet_weights(
    events: list[Event], total: Fraction, actual_count: int, normal_count: int
) -> list[Fraction]:
    equal_default = (
        len(events) == actual_count
        and normal_count == tuplet_normal_notes(actual_count)
        and all(event.duration == total / actual_count for event in events)
    )
    weights = [
        Fraction(1)
        if equal_default
        else event.duration * Fraction(actual_count, normal_count)
        for event in events
    ]
    return weights


def _integer_weights(events: list[Event], weights: list[Fraction]) -> list[Fraction]:
    if any(
        not _can_write_weight(event, weight)
        for event, weight in zip(events, weights, strict=True)
    ):
        denominator = lcm(*(weight.denominator for weight in weights))
        integers = [int(weight * denominator) for weight in weights]
        common = gcd(*integers)
        weights = [Fraction(weight // common) for weight in integers]
    return weights
