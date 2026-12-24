"""解析歌词块内的分段、延长、声线和分数时值。"""

from __future__ import annotations

from .lyric_words import _LyricLane, _parse_lanes
import re
from fractions import Fraction

from ....models.common.messages import msg
from ....models.score import (
    JianpuScore,
    Event,
    Measure,
    TextBlock,
)
from ..notation_types import (
    _FRACTIONAL_LYRIC_PREFIX,
    JianpuSyntaxError,
    _LyricLine,
    _source_token,
    _Token,
    _utf16_length,
)
from .chords import extract_chord_block
from .recovery import _PreviewRecovery

_LYRIC_BLOCK_START = re.compile(r"/L:")


# 歌词中的分数时值和 // 注释均不会结束歌词块。
_LYRIC_SLASH_PATTERN = re.compile(rf"{_FRACTIONAL_LYRIC_PREFIX}|/+")


def _find_lyric_block_end(text: str, start: int) -> int | None:
    return next(
        (
            match.start()
            for match in _LYRIC_SLASH_PATTERN.finditer(text, start)
            if match[0] == "/" and text[match.start() : match.start() + 3] != "/C:"
        ),
        None,
    )


def _lyric_lines(
    text: str,
    raw_measures: list[tuple[str, int]],
    source: tuple[_Token, int, int],
    recovery: _PreviewRecovery | None,
    unterminated_error: JianpuSyntaxError | None,
) -> list[_LyricLine]:
    # 首小节即使出错，也要保留它声明的歌词行数供试听容错使用。
    lane_count, parsed = _parse_lanes(text, raw_measures, recovery)

    header, block_start, block_end = source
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

    start_match, header = _lyric_header(text, starts)
    end, block_end, unterminated_error = _lyric_end(text, start_match, header, recovery)

    # 遮蔽歌词时保留原始行列。复用这份结果进行正文扫描和错误恢复。
    masked = _mask_lyrics(text, start_match, block_end)

    raw_measures = _lyric_measures(text, start_match, end)
    if not raw_measures:
        error = JianpuSyntaxError(header, msg("diagnostic.lyricEmpty"))
        if recovery is None or recovery.playback:
            raise error
        recovery.errors[0] = error
        return [], masked

    return _lyric_lines(
        text,
        raw_measures,
        (header, start_match.start(), block_end),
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

            _attach_verse(measure, entries, line)


def _lyric_header(
    text: str, starts: list[re.Match[str]]
) -> tuple[re.Match[str], _Token]:
    start_match = starts[0]
    header = _source_token(text, *start_match.span())
    if text[text.rfind("\n", 0, start_match.start()) + 1 : start_match.start()].strip():
        raise JianpuSyntaxError(header, msg("diagnostic.lyricLine"))
    if len(starts) > 1:
        raise JianpuSyntaxError(
            _source_token(text, *starts[1].span()), msg("diagnostic.lyricDuplicate")
        )
    return start_match, header


def _lyric_end(
    text: str,
    start_match: re.Match[str],
    header: _Token,
    recovery: _PreviewRecovery | None,
) -> tuple[int, int, JianpuSyntaxError | None]:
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
    if trailing_text.startswith("/C:"):
        try:
            _, masked_tail = extract_chord_block(text[block_end:], strict=True)
        except JianpuSyntaxError:
            masked_tail = trailing_text
        trailing_text = masked_tail.strip()
    if trailing_text:
        trailing = block_end + (len(text[block_end:]) - len(text[block_end:].lstrip()))
        raise JianpuSyntaxError(
            _source_token(text, trailing, trailing + 1, "/"),
            msg("diagnostic.lyricTail"),
        )
    return end, block_end, unterminated_error


def _mask_lyrics(text: str, start_match: re.Match[str], block_end: int) -> str:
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
    return masked


def _lyric_measures(
    text: str, start_match: re.Match[str], end: int
) -> list[tuple[str, int]]:
    body = text[start_match.end() : end]
    invalid_slash = next(
        (
            match
            for match in _LYRIC_SLASH_PATTERN.finditer(body)
            if match[0][0] == "/" and body[match.start() : match.start() + 3] != "/C:"
        ),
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
    return raw_measures


def _attach_verse(measure: Measure, entries: _LyricLane, line: _LyricLine) -> None:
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
        event = _lyric_host(measure, start)
        if event is not None:
            event.lyrics[line.verse] = text
            if line.verse == 1:
                event.lyric = text


def _lyric_host(measure: Measure, start: Fraction) -> Event | None:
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
    return event
