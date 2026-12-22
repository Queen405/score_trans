"""将和声标记写出为分谱内的 /C: 和弦块。"""

from __future__ import annotations

from fractions import Fraction

from ....models.score import JianpuScore, Measure, TextBlock
from ...notation.jianpu_tokens import DURATION_PREFIXES
from .lyric_text import _lyric_timing_tokens

_PREFIX_ORDER = ("w", "h", "", "q", "s", "d", "dd", "ddd", "dddd", "ddddd")
_SIMPLE_DELTA: dict[Fraction, str] = {}
for _prefix in _PREFIX_ORDER:
    _value = DURATION_PREFIXES[_prefix] if _prefix else Fraction(1)
    _SIMPLE_DELTA.setdefault(_value, _prefix)


def _chord_token(delta: Fraction, label: str) -> str:
    prefix = _SIMPLE_DELTA.get(delta)
    if prefix is not None:
        return f"{prefix}{{{label}}}"
    return f"{delta.numerator}/{delta.denominator}${{{label}}}$"


def _measure_blocks(measure: Measure, lane: int) -> list[TextBlock]:
    blocks = [
        block
        for block in measure.text_blocks
        if block.role == "chord"
        and block.bbox is None
        and (block.direction_lane or 1) == lane
        and block.text.strip()
    ]
    return sorted(blocks, key=lambda b: b.start or Fraction(0))


def _lane_text(measure: Measure, lane: int) -> str:
    blocks = _measure_blocks(measure, lane)
    if not blocks:
        return "0"
    tokens: list[str] = []
    cursor = Fraction(0)
    for index, block in enumerate(blocks):
        start = block.start if block.start is not None else Fraction(0)
        if start > cursor:
            tokens.extend(_lyric_timing_tokens(start - cursor))
            cursor = start
        target_next: Fraction | None = None
        if index + 1 < len(blocks):
            candidate = blocks[index + 1].start
            if candidate is not None and candidate > start:
                target_next = candidate
        if target_next is None:
            target_next = (
                measure.duration if measure.duration > start else start + Fraction(1)
            )
        delta = target_next - cursor
        if delta <= 0:
            delta = Fraction(1, 4)
        tokens.append(_chord_token(delta, block.text))
        cursor += delta
    return " ".join(tokens)


def chord_text(score: JianpuScore) -> str:
    lane_numbers = [
        block.direction_lane or 1
        for measure in score.measures
        for block in measure.text_blocks
        if block.role == "chord" and block.bbox is None
    ]
    if not lane_numbers or not score.measures:
        return ""
    lane_count = max(lane_numbers)
    measures_text = [
        " & ".join(_lane_text(measure, lane) for lane in range(1, lane_count + 1))
        for measure in score.measures
    ]
    return f"/C: {' | '.join(measures_text)} /"
