from __future__ import annotations
import re
from fractions import Fraction
from ....models.common.messages import msg
from ...notation.jianpu_tokens import (
    consume_duration_prefix,
    duration_prefix,
)
from ..notation_types import (
    _BRACE_LYRIC_PATTERN,
    _FRACTIONAL_LYRIC_PATTERN,
    _FRACTIONAL_LYRIC_PREFIX,
    _MALFORMED_BRACE_LYRIC_PATTERN,
    JianpuSyntaxError,
    _source_token,
    _Token,
)
from .recovery import _PreviewRecovery


_LyricLane = list[tuple[Fraction, Fraction, str, _Token]]


def _lyric_word(text: str, raw_word: str, word_start: int) -> tuple[Fraction, str]:
    word_end = word_start + len(raw_word)
    # 显式时值花括号语法：h{Twinkle}、q{star} 等。
    # 花括号明确分隔时值前缀和歌词正文，绕过英文保护规则。
    brace_match = _BRACE_LYRIC_PATTERN.match(raw_word)
    if re.match(_FRACTIONAL_LYRIC_PREFIX, raw_word):
        duration, word = _fractional_word(text, raw_word, word_start, word_end)
    elif brace_match:
        prefix, content = brace_match.group("prefix", "content")
        if duration_prefix(prefix) != prefix:
            raise JianpuSyntaxError(
                _source_token(text, word_start, word_end, raw_word),
                msg("diagnostic.lyricPrefix", prefix=prefix),
            )
        duration, _ = consume_duration_prefix(prefix)
        word = content
    elif _MALFORMED_BRACE_LYRIC_PATTERN.match(raw_word):
        raise JianpuSyntaxError(
            _source_token(text, word_start, word_end, raw_word),
            msg("diagnostic.lyricBraces"),
        )
    else:
        duration, word = consume_duration_prefix(raw_word)

        # do 和 we 等英文单词的首字母也可能是时值前缀，保留完整的英文单词。
        if word and word[0].isascii() and word[0].isalpha() and raw_word[0] in "whqsd":
            duration, word = Fraction(1), raw_word
    if not word:
        raise JianpuSyntaxError(
            _source_token(text, word_start, word_end, raw_word),
            msg("diagnostic.missingLyric"),
        )

    return duration, word


def _lyric_lane(text: str, raw_lane: str, lane_offset: int) -> _LyricLane:
    cursor = Fraction(0)
    entries: _LyricLane = []
    for word_match in re.finditer(r"\S+", raw_lane):
        raw_word = word_match.group()
        word_start = lane_offset + word_match.start()

        duration, word = _lyric_word(text, raw_word, word_start)
        entries.append(
            (
                cursor,
                duration,
                word,
                _source_token(text, word_start, word_start + len(raw_word)),
            )
        )
        cursor += duration
    return entries


def _lyric_measure(
    text: str, raw_measure: str, measure_offset: int, lane_count: int
) -> list[_LyricLane]:
    raw_lanes: list[tuple[str, int]] = []
    lane_pos = measure_offset
    for lane_part in raw_measure.split("&"):
        raw_lanes.append((lane_part, lane_pos))
        lane_pos += len(lane_part) + 1

    if len(raw_lanes) != lane_count:
        anchor = measure_offset + len(raw_measure) - len(raw_measure.lstrip())
        anchor_end = measure_offset + len(raw_measure.rstrip())
        if anchor_end <= anchor:
            anchor_end = anchor + 1
        raise JianpuSyntaxError(
            _source_token(text, anchor, anchor_end, raw_measure.strip() or "&"),
            msg("diagnostic.lyricLanes"),
        )

    return [_lyric_lane(text, raw, offset) for raw, offset in raw_lanes]


def _fractional_word(
    text: str, raw_word: str, word_start: int, word_end: int
) -> tuple[Fraction, str]:
    fractional = _FRACTIONAL_LYRIC_PATTERN.fullmatch(raw_word)
    try:
        duration = Fraction(fractional["length"]) if fractional else Fraction(0)
    except ZeroDivisionError:
        duration = Fraction(0)
    if duration <= 0:
        raise JianpuSyntaxError(
            _source_token(text, word_start, word_end, raw_word),
            msg("diagnostic.lyricFraction"),
        )
    assert fractional is not None
    word = fractional["content"] or "0"
    return duration, word


def _parse_lanes(
    text: str, raw_measures: list[tuple[str, int]], recovery: _PreviewRecovery | None
) -> tuple[int, list[list[_LyricLane]]]:
    lane_count = raw_measures[0][0].count("&") + 1
    parsed: list[list[_LyricLane]] = []
    for raw_measure, measure_offset in raw_measures:
        try:
            parsed.append(_lyric_measure(text, raw_measure, measure_offset, lane_count))
        except JianpuSyntaxError as exc:
            if recovery is None:
                raise
            if recovery.playback:
                # 歌词附在第一声部，试听只静音这一声部，后续小节继续对齐。
                recovery.errors.setdefault(len(parsed), exc)
                recovery.muted_lanes.setdefault(len(parsed), set()).add(1)
                parsed.append([[] for _ in range(lane_count)])
                continue

            # 预览保留出错前的歌词并标记错误位置。
            recovery.errors[len(parsed)] = exc
            break
    return lane_count, parsed
