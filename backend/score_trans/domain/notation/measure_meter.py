"""计算写出时不完全小节的等值拍号，不改变源模型声明。"""

from __future__ import annotations

from fractions import Fraction

from ...models.score import Measure


def effective_meter(measure: Measure) -> tuple[int, int]:
    full_duration = Fraction(measure.beats_per_measure * 4, measure.beat_type)
    if (
        not measure.implicit
        or measure.duration <= 0
        or measure.duration >= full_duration
    ):
        return measure.beats_per_measure, measure.beat_type
    beat_units = measure.duration * measure.beat_type / 4
    return beat_units.numerator, measure.beat_type * beat_units.denominator
