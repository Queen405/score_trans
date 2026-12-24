"""解析并附着分谱内的 /C: 和弦标记块（非演奏标签）。"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from fractions import Fraction
from typing import TYPE_CHECKING

from ....models.common.messages import msg
from ....models.score import JianpuScore, Measure
from ...notation.harmony import chord_spec_from_label, chord_to_textblock
from ..notation_types import JianpuSyntaxError, _source_token, _Token
from .chord_scope import _chord_search_text
from .chord_words import chord_segment, mask_inline_groups, split_outside

if TYPE_CHECKING:
    from .recovery import _PreviewRecovery

_CHORD_LINE_RE = re.compile(r"(?m)^[ \t]*/C:")
_CHORD_ANY_RE = re.compile(r"/C:")


@dataclass(slots=True)
class _ParsedChords:
    measures: list[list[list[tuple[Fraction, Fraction, str, _Token]]]] = field(
        default_factory=list
    )
    errors: list[tuple[int, JianpuSyntaxError]] = field(default_factory=list)
    segment_tokens: list[_Token] = field(default_factory=list)


def _inline_group_end(text: str, start: int) -> int | None:
    opener = text[start]
    close = "}" if opener == "{" else "$"
    end = text.find(close, start + 1)
    if end == -1 or opener in text[start + 1 : end] or "\n" in text[start:end]:
        return None
    return end + 1


def _is_block_slash(text: str, index: int) -> bool:
    before_ok = index == 0 or text[index - 1] in " \t\r\n"
    after_ok = index + 1 == len(text) or text[index + 1] in " \t\r\n"
    return before_ok and after_ok


def find_chord_block_end(text: str, start: int) -> int | None:
    i = start
    while i < len(text):
        ch = text[i]
        if ch in "{$":
            group_end = _inline_group_end(text, i)
            if group_end is not None:
                i = group_end
                continue
        elif ch == "/" and _is_block_slash(text, i):
            return i
        i += 1
    return None


def mask_chord_span(text: str, start: int, end: int) -> str:
    return (
        text[:start]
        + "".join(c if c in "\r\n" else " " for c in text[start:end])
        + text[end:]
    )


def _raise_or_record(
    parsed: _ParsedChords,
    err: JianpuSyntaxError,
    index: int,
    strict: bool,
) -> None:
    if strict:
        raise err
    parsed.errors.append((index, err))


def _no_line_chord_block(text: str, strict: bool) -> tuple[_ParsedChords, str]:
    parsed = _ParsedChords()
    leftover = _CHORD_ANY_RE.search(text)
    if leftover:
        err = JianpuSyntaxError(
            _source_token(text, leftover.start(), leftover.end(), "/C:"),
            msg("diagnostic.chordBlockLine"),
        )
        _raise_or_record(parsed, err, 0, strict)
    return parsed, text


def _duplicate_chord_block(
    text: str, starts: list[re.Match[str]], strict: bool
) -> tuple[_ParsedChords, str]:
    first = starts[0]
    err = JianpuSyntaxError(
        _source_token(text, first.start(), first.end(), "/C:"),
        msg("diagnostic.chordBlockDuplicate"),
    )
    if strict:
        raise err
    last_close = find_chord_block_end(text, starts[-1].end())
    span_end = (last_close + 1) if last_close is not None else len(text)
    return (
        _ParsedChords(errors=[(0, err)]),
        mask_chord_span(text, first.start(), span_end),
    )


def _chord_tail_error(
    text: str,
    first: re.Match[str],
    close: int | None,
    block_end: int,
) -> JianpuSyntaxError | None:
    header = _source_token(text, first.start(), first.end(), "/C:")
    if close is None:
        return JianpuSyntaxError(header, msg("diagnostic.chordBlockEnd"))
    trailing = text[block_end:].lstrip()
    if not trailing or trailing.startswith("/L:"):
        return None
    trailing_raw = text[block_end:]
    tpos = (
        len(text) - len(trailing_raw) + (len(trailing_raw) - len(trailing_raw.lstrip()))
    )
    return JianpuSyntaxError(
        _source_token(text, tpos, tpos + 1, trailing[:1]),
        msg("diagnostic.chordBlockTail"),
    )


def _segment_token(text: str, raw_seg: str, seg_offset: int, seg_index: int) -> _Token:
    first_token = re.search(r"\S+", raw_seg)
    tok_start = seg_offset + first_token.start() if first_token else seg_offset
    tok_end = (
        seg_offset + first_token.end()
        if first_token
        else max(seg_offset + 1, tok_start)
    )
    seg_token = _source_token(text, tok_start, min(len(text), tok_end))
    seg_token.measure = str(seg_index + 1)
    return seg_token


def _parse_chord_segment(
    text: str,
    raw_seg: str,
    seg_offset: int,
    lane_count: int | None,
) -> tuple[list[list[tuple[Fraction, Fraction, str, _Token]]], int]:
    bad_comment = mask_inline_groups(raw_seg).find("//")
    if bad_comment != -1:
        raise JianpuSyntaxError(
            _source_token(
                text, seg_offset + bad_comment, seg_offset + bad_comment + 2, "//"
            ),
            msg("diagnostic.chordToken", value="//"),
        )
    return chord_segment(text, raw_seg, seg_offset, lane_count)


def _fill_chord_segments(
    text: str,
    body: str,
    body_start: int,
    parsed: _ParsedChords,
    strict: bool,
) -> None:
    raw_measures = split_outside(body, "|", body_start)
    if raw_measures and not raw_measures[-1][0].strip():
        raw_measures.pop()

    lane_count: int | None = None
    for seg_index, (raw_seg, seg_offset) in enumerate(raw_measures):
        parsed.segment_tokens.append(
            _segment_token(text, raw_seg, seg_offset, seg_index)
        )
        try:
            lanes, lane_count = _parse_chord_segment(
                text, raw_seg, seg_offset, lane_count
            )
            parsed.measures.append(lanes)
        except JianpuSyntaxError as exc:
            _raise_or_record(parsed, exc, seg_index, strict)
            parsed.measures.append([[] for _ in range(lane_count or 1)])


def extract_chord_block(text: str, *, strict: bool = True) -> tuple[_ParsedChords, str]:
    search_text = _chord_search_text(text)
    starts = list(_CHORD_LINE_RE.finditer(search_text))
    if not starts:
        parsed, _ = _no_line_chord_block(search_text, strict)
        return parsed, text
    if len(starts) > 1:
        return _duplicate_chord_block(text, starts, strict)

    first = starts[0]
    close = find_chord_block_end(text, first.end())
    block_end = len(text) if close is None else close + 1
    parsed = _ParsedChords()
    tail_error = _chord_tail_error(text, first, close, block_end)
    if tail_error is not None:
        _raise_or_record(parsed, tail_error, 0, strict)
    body_end = close if close is not None else len(text)
    _fill_chord_segments(
        text, text[first.end() : body_end], first.end(), parsed, strict
    )
    return parsed, mask_chord_span(text, first.start(), block_end)


def _apply_chord_entry(
    measure: Measure,
    lane_index: int,
    entry: tuple[Fraction, Fraction, str, _Token],
) -> JianpuSyntaxError | None:
    start, delta, label, token = entry
    if label == "0":
        return None
    if delta <= 0 or start < 0 or start >= measure.duration:
        return JianpuSyntaxError(token, msg("diagnostic.chordOut"))
    try:
        spec = chord_spec_from_label(label)
    except ValueError:
        return JianpuSyntaxError(token, msg("diagnostic.chordToken", value=label))
    measure.text_blocks.append(
        chord_to_textblock(
            spec, start, lane=lane_index, measure_number=measure.display_number
        )
    )
    return None


def _measure_chord_errors(
    measure: Measure,
    lanes: list[list[tuple[Fraction, Fraction, str, _Token]]],
) -> Iterator[JianpuSyntaxError]:
    for lane_index, entries in enumerate(lanes, 1):
        for entry in entries:
            error = _apply_chord_entry(measure, lane_index, entry)
            if error is not None:
                yield error


def apply_chords(
    score: JianpuScore,
    parsed: _ParsedChords,
    recovery: _PreviewRecovery | None,
) -> None:
    if not parsed.measures and not parsed.errors:
        return
    total = len(score.measures)
    for seg_index, exc in parsed.errors:
        _report_chord_error(recovery, seg_index, total, exc)

    for seg_index, lanes in enumerate(parsed.measures):
        if seg_index >= total:
            anchor = (
                parsed.segment_tokens[seg_index]
                if seg_index < len(parsed.segment_tokens)
                else _fallback_token(score)
            )
            err = JianpuSyntaxError(anchor, msg("diagnostic.chordOverflow"))
            _report_chord_error(recovery, max(0, total - 1), total, err)
            break
        for error in _measure_chord_errors(score.measures[seg_index], lanes):
            _report_chord_error(recovery, seg_index, total, error)


def _fallback_token(score: JianpuScore) -> _Token:
    measure = score.measures[-1] if score.measures else None
    number = str(measure.display_number) if measure is not None else "1"
    return _Token("/C:", 1, 1, 0, 0, measure=number)


def _report_chord_error(
    recovery: _PreviewRecovery | None,
    segment_index: int,
    total: int,
    exc: JianpuSyntaxError,
) -> None:
    if recovery is None:
        raise exc
    if recovery.playback:
        return
    index = min(max(0, segment_index), max(0, total - 1))
    recovery.failed(index, exc)
