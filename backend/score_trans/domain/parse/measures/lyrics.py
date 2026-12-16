"""解析歌词块内的分段、延长、声线和分数时值。"""

from __future__ import annotations

import re
from fractions import Fraction

from ....models.common.messages import msg
from ....models.score import (
    JianpuScore,
    TextBlock,
)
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
    _LyricLine,
    _source_token,
    _Token,
    _utf16_length,
)
from .recovery import _PreviewRecovery

_LYRIC_BLOCK_START = re.compile(r"/L:")


# 歌词中的分数时值和 // 注释均不会结束歌词块。
_LYRIC_SLASH_PATTERN = re.compile(rf"{_FRACTIONAL_LYRIC_PREFIX}|/+")


def _find_lyric_block_end(text: str, start: int) -> int | None:
    return next(
        (
            match.start()
            for match in _LYRIC_SLASH_PATTERN.finditer(text, start)
            if match[0] == "/"
        ),
        None,
    )


_LyricLane = list[tuple[Fraction, Fraction, str, _Token]]


def _lyric_word(text: str, raw_word: str, word_start: int) -> tuple[Fraction, str]:
    word_end = word_start + len(raw_word)
    # 显式时值花括号语法：h{Twinkle}、q{star} 等。
    # 花括号明确分隔时值前缀和歌词正文，绕过英文保护规则。
    brace_match = _BRACE_LYRIC_PATTERN.match(raw_word)
    if re.match(_FRACTIONAL_LYRIC_PREFIX, raw_word):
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


def _lyric_lines(
    text: str,
    raw_measures: list[tuple[str, int]],
    header: _Token,
    block_start: int,
    block_end: int,
    recovery: _PreviewRecovery | None,
    unterminated_error: JianpuSyntaxError | None,
) -> list[_LyricLine]:
    # 首小节即使出错，也要保留它声明的歌词行数供试听容错使用。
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

    if unterminated_error is not None:
        assert recovery is not None
        recovery.errors.setdefault(len(parsed), unterminated_error)

    return [
        _LyricLine(
            verse=lane_index + 1,
            measures=[measure[lane_index] for measure in parsed],
            source_line=header.line,
            source_start=_utf16_length(text[:block_start]),
            source_end=_utf16_length(text[:block_end]),
        )
        for lane_index in range(lane_count)
    ]


def _extract_lyric_blocks(
    text: str,
    *,
    recovery: _PreviewRecovery | None = None,
) -> tuple[list[_LyricLine], str]:
    """遮蔽歌词时保留正文行列，歌词正文按原始偏移分段。"""
    starts = list(_LYRIC_BLOCK_START.finditer(text))
    if not starts:
        match = re.search(r"(?m)^\s*L\d*:", text)
        if match:
            raise JianpuSyntaxError(
                _source_token(text, *match.span(), match.group().strip()),
                msg("diagnostic.oldLyrics"),
            )
        return [], text

    start_match = starts[0]
    header = _source_token(text, *start_match.span())
    if text[text.rfind("\n", 0, start_match.start()) + 1 : start_match.start()].strip():
        raise JianpuSyntaxError(header, msg("diagnostic.lyricLine"))
    if len(starts) > 1:
        raise JianpuSyntaxError(
            _source_token(text, *starts[1].span()), msg("diagnostic.lyricDuplicate")
        )
    close_offset = _find_lyric_block_end(text, start_match.end())
    unterminated_error: JianpuSyntaxError | None = None
    if close_offset is None:
        unterminated_error = JianpuSyntaxError(header, msg("diagnostic.lyricEnd"))
        if recovery is None or recovery.playback:
            raise unterminated_error

        # 编辑中可能尚未输入闭合符，此时解析到页尾。
        end = len(text)
        block_end = len(text)
    else:
        end = close_offset
        block_end = end + 1
    trailing_text = text[block_end:].strip()
    if trailing_text:
        trailing = block_end + (len(text[block_end:]) - len(text[block_end:].lstrip()))
        raise JianpuSyntaxError(
            _source_token(text, trailing, trailing + 1, "/"),
            msg("diagnostic.lyricTail"),
        )

    # 遮蔽歌词时保留原始行列。复用这份结果进行正文扫描和错误恢复。
    masked = (
        text[: start_match.start()]
        + "".join(
            char if char in "\r\n" else " "
            for char in text[start_match.start() : block_end]
        )
        + text[block_end:]
    )
    match = re.search(r"(?m)^\s*L\d*:", masked)
    if match:
        raise JianpuSyntaxError(
            _source_token(text, *match.span(), match.group().strip()),
            msg("diagnostic.lyricBlock"),
        )

    body = text[start_match.end() : end]
    invalid_slash = next(
        (match for match in _LYRIC_SLASH_PATTERN.finditer(body) if match[0][0] == "/"),
        None,
    )
    if invalid_slash is not None:
        slash = invalid_slash.start() + start_match.end()
        raise JianpuSyntaxError(
            _source_token(text, slash, slash + 1),
            msg("diagnostic.lyricSlash"),
        )

    # 换行等同空白：小节由 `|` 划分，与谱面正文规则一致。以下在原始 body 上
    # 带偏移解析，使内容错误能锚定到出错小节/词的实际行列。
    raw_measures: list[tuple[str, int]] = []
    measure_pos = start_match.end()
    for measure_part in body.split("|"):
        raw_measures.append((measure_part, measure_pos))
        measure_pos += len(measure_part) + 1
    if raw_measures and not raw_measures[-1][0].strip():
        raw_measures.pop()
    if not raw_measures:
        error = JianpuSyntaxError(header, msg("diagnostic.lyricEmpty"))
        if recovery is None or recovery.playback:
            raise error
        recovery.errors[0] = error
        return [], masked

    return _lyric_lines(
        text,
        raw_measures,
        header,
        start_match.start(),
        block_end,
        recovery,
        unterminated_error,
    ), masked


def _apply_lyrics(
    score: JianpuScore,
    lyrics: list[_LyricLine],
    *,
    allow_truncated: bool = False,
) -> None:
    if not lyrics:
        return
    for line in lyrics:
        if len(line.measures) > len(score.measures) and not allow_truncated:
            raise JianpuSyntaxError(
                _Token(
                    "/L:",
                    line.source_line,
                    1,
                    line.source_start,
                    min(line.source_start + 3, line.source_end),
                    # 第一个无对应谱面的歌词小节（段内局部号，repeat 加权），
                    # 第二轮 catch 的 _relabel_part_error_measure 换算显示号。
                    measure=str(sum(m.repeat_count for m in score.measures) + 1),
                ),
                msg("diagnostic.lyricOverflow"),
            )
        for measure_index, entries in enumerate(line.measures[: len(score.measures)]):
            measure = score.measures[measure_index]
            target_duration = measure.duration
            for start, duration, text, _ in entries:
                if text == "0" or start >= target_duration:
                    continue
                measure.text_blocks.append(
                    TextBlock(
                        text=text,
                        role="lyric",
                        measure_number=measure.display_number,
                        start=start,
                        lyric_verse=line.verse,
                        duration=duration,
                    )
                )
                event = next(
                    (
                        item
                        for item in measure.events
                        if item.kind == "note"
                        and (item.start or Fraction(0)) <= start
                        and start < (item.start or Fraction(0)) + item.duration
                        and item.voice in (None, "1")
                    ),
                    None,
                )
                if event is not None:
                    event.lyrics[line.verse] = text
                    if line.verse == 1:
                        event.lyric = text
