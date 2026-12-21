"""Match signs per part and lane. Store per-measure fragments before engraving."""

from __future__ import annotations

from collections.abc import Iterator
from fractions import Fraction

from ....models.common.messages import msg
from ....models.score import Event, Measure, RangeSegment, TextBlock
from ...notation.jianpu_tokens import RANGE_TOKEN
from ...notation.range_marks import OCTAVES, range_duration, sign_for
from ..notation_types import (
    JianpuSyntaxError,
    ParsedJianpuPart,
    _source_token,
    _TextPositionIndex,
)


def _apply_octaves(measure: Measure, segment: RangeSegment, from_xml: bool) -> None:
    shift = OCTAVES.get(segment.sign, 0)
    if not shift:
        return
    for event in measure.events:
        if not segment.start <= (event.start or 0) < segment.end:
            continue
        if segment.voice and (event.voice or "1") != segment.voice:
            continue
        event.display_octaves = shift
        if not from_xml:
            _shift_event(event, shift)


def _shift_event(event: Event, shift: int) -> None:
    for pitch in [*event.pitches, *event.grace_before, *event.grace_after]:
        pitch.octave += shift
        if pitch.midi is not None:
            pitch.midi += shift * 12


def _span(
    bars: list[Measure],
    opening: tuple[int, TextBlock],
    last: int,
    closing: TextBlock | None,
    from_xml: bool,
) -> bool:
    first, block = opening
    kind = block.direction_kind
    start, end, end_ids = _range_bounds(bars, last, block, closing)
    length = _span_length(bars, first, last, kind, (start, end))
    if length <= 0:
        return False
    sign = sign_for(block)
    above = block.placement == "above" if block.placement else sign.endswith("+")
    cursor = Fraction()
    for i in range(first, last + 1):
        m = bars[i]
        left = start if i == first else Fraction()
        right = end if i == last else range_duration(m, kind)
        if right <= left:
            continue
        seg = RangeSegment(
            sign,
            left,
            right,
            cursor / length,
            (cursor + right - left) / length,
            above,
            block.direction_lane,
            block.direction_sources,
            block.direction_voice,
            end_ids,
        )
        m.ranges.append(seg)
        _apply_octaves(m, seg, from_xml)
        cursor += right - left
    return True


def link_ranges(
    bars: list[Measure], *, from_xml: bool = False
) -> list[tuple[Measure, TextBlock]]:
    active: dict[tuple[int, str | None, str], tuple[int, TextBlock]] = {}
    errors: list[tuple[Measure, TextBlock]] = []
    for i, b, sign, key in _boundaries(bars, errors):
        if not sign.endswith("!"):
            if key in active:
                _unclosed(bars, active[key], errors, from_xml)
            active[key] = (i, b)
            continue
        opening = active.pop(key, None)
        if not opening or not _span(bars, opening, i, b, from_xml):
            errors.append((bars[i], b))
        elif sign == "8!" and not from_xml:
            b.direction_attributes["size"] = opening[1].direction_attributes["size"]
    for opening in active.values():
        _unclosed(bars, opening, errors, from_xml)
    return errors


def _unclosed(
    bars: list[Measure],
    opening: tuple[int, TextBlock],
    errors: list[tuple[Measure, TextBlock]],
    from_xml: bool,
) -> None:
    index, block = opening
    errors.append((bars[index], block))
    _span(bars, opening, index, None, from_xml)


def finish_ranges(
    parts: list[ParsedJianpuPart], sources: dict[int, str], recover: bool
) -> None:
    bars = [m for part in parts for m in part.score.measures]
    errors = link_ranges(bars)
    if errors:
        owners = {id(m): part for part in parts for m in part.score.measures}
        for measure, block in errors:
            part = owners[id(measure)]
            _report_range(part, measure, block, sources[part.page_index], recover)


def _report_range(
    part: ParsedJianpuPart,
    measure: Measure,
    block: TextBlock,
    source: str,
    recover: bool,
) -> None:
    start = _TextPositionIndex(source).codepoint(
        part.body_start_utf16 + (block.mark_offset or 0)
    )
    match = RANGE_TOKEN.match(source, start)
    end = match.end() if match else start + len(block.text) + 1
    token = _source_token(source, start, end)
    token.measure = str(measure.display_number)
    error = JianpuSyntaxError(token, msg("diagnostic.rangePair", value=token.value))
    error.source_page = part.source_page
    if not recover:
        raise error
    measure.syntax_error = error.detail


def _boundaries(
    bars: list[Measure], errors: list[tuple[Measure, TextBlock]]
) -> Iterator[tuple[int, TextBlock, str, tuple[int, str | None, str]]]:
    for i, m in enumerate(bars):
        for b in sorted(m.text_blocks, key=lambda v: v.start or 0):
            sign = sign_for(b)
            if not sign:
                continue
            key = (
                b.direction_lane,
                b.direction_kind,
                b.direction_attributes.get("number", "1"),
            )
            if (b.start or 0) > range_duration(m, b.direction_kind):
                errors.append((m, b))
                continue
            yield i, b, sign, key


def _range_bounds(
    bars: list[Measure], last: int, block: TextBlock, closing: TextBlock | None
) -> tuple[Fraction, Fraction, list[str]]:
    kind = block.direction_kind
    end = (
        range_duration(bars[last], kind)
        if closing is None
        else (closing.start or Fraction())
    )
    end_ids = closing.direction_sources if closing else []
    start = block.start or Fraction()
    return start, end, end_ids


def _span_length(
    bars: list[Measure],
    first: int,
    last: int,
    kind: str,
    bounds: tuple[Fraction, Fraction],
) -> Fraction:
    start, end = bounds
    length = (
        sum((range_duration(m, kind) for m in bars[first:last]), Fraction())
        + end
        - start
    )
    return length
