"""解析歌词块内的分段、延长、声线和分数时值。"""

from __future__ import annotations

import re
from fractions import Fraction

from ...models.score import (
    JianpuScore,
    TextBlock,
)
from ..jianpu_tokens import (
    consume_duration_prefix,
    duration_prefix,
)
from .notation_types import (
    _BRACE_LYRIC_PATTERN,
    _FRACTIONAL_LYRIC_PATTERN,
    _FRACTIONAL_LYRIC_PREFIX,
    _MALFORMED_BRACE_LYRIC_PATTERN,
    JianpuSyntaxError,
    _LyricLine,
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


def _extract_lyric_blocks(
    text: str,
    *,
    recovery: _PreviewRecovery | None = None,
) -> tuple[list[_LyricLine], str]:
    """Parse slash-delimited lyric blocks and mask them without shifting offsets.

    ``recovery`` is only passed by the lenient render path. A missing closing
    slash or a measure-local lyric error then degrades to "no lyrics on the
    affected measure" instead of aborting the whole score, matching the live
    preview behaviour. Block-layout errors (not on its own line, multiple
    blocks, trailing content) still raise because the block boundary itself is
    unreliable.
    """
    starts = list(_LYRIC_BLOCK_START.finditer(text))
    legacy_match = re.search(r"(?m)^\s*L\d*:", text)
    if not starts:
        if legacy_match:
            match = legacy_match
            line = text.count("\n", 0, match.start()) + 1
            column = match.start() - text.rfind("\n", 0, match.start())
            raise JianpuSyntaxError(
                _Token(
                    match.group().strip(),
                    line,
                    column,
                    _utf16_length(text[: match.start()]),
                    _utf16_length(text[: match.end()]),
                ),
                "旧歌词语法已移除，请使用 /L: .../ 歌词块",
            )
        return [], text
    start_match = starts[0]
    if text[text.rfind("\n", 0, start_match.start()) + 1 : start_match.start()].strip():
        raise JianpuSyntaxError(
            _Token(
                "/L:",
                text.count("\n", 0, start_match.start()) + 1,
                start_match.start() - text.rfind("\n", 0, start_match.start()),
                _utf16_length(text[: start_match.start()]),
                _utf16_length(text[: start_match.end()]),
            ),
            "歌词块必须单独写在一行",
        )
    if len(starts) > 1:
        second = starts[1]
        second_line = text.count("\n", 0, second.start()) + 1
        second_column = second.start() - text.rfind("\n", 0, second.start())
        raise JianpuSyntaxError(
            _Token(
                "/L:",
                second_line,
                second_column,
                _utf16_length(text[: second.start()]),
                _utf16_length(text[: second.end()]),
            ),
            "只允许一个 /L: 歌词块",
        )
    line = text.count("\n", 0, start_match.start()) + 1
    column = start_match.start() - text.rfind("\n", 0, start_match.start())
    close_offset = _find_lyric_block_end(text, start_match.end())
    unterminated_error: JianpuSyntaxError | None = None
    if close_offset is None:
        unterminated_error = JianpuSyntaxError(
            _Token(
                "/L:",
                line,
                column,
                _utf16_length(text[: start_match.start()]),
                _utf16_length(text[: start_match.end()]),
            ),
            "歌词块缺少结束符 /",
        )
        if recovery is None or recovery.playback:
            raise unterminated_error
        # The block is still being typed (or an old history entry lost its
        # closing slash). Treat the rest of the page as the lyric body.
        end = len(text)
        block_end = len(text)
    else:
        end = close_offset
        block_end = end + 1
    trailing_text = text[block_end:].strip()
    if trailing_text:
        trailing = block_end + (len(text[block_end:]) - len(text[block_end:].lstrip()))
        trailing_line = text.count("\n", 0, trailing) + 1
        trailing_column = trailing - text.rfind("\n", 0, trailing)
        raise JianpuSyntaxError(
            _Token(
                "/",
                trailing_line,
                trailing_column,
                _utf16_length(text[:trailing]),
                _utf16_length(text[: trailing + 1]),
            ),
            "歌词块必须放在简谱正文之后，结束符 / 后不能有内容",
        )

    masked_for_legacy = (
        text[: start_match.start()]
        + "".join(
            char if char in "\r\n" else " "
            for char in text[start_match.start() : block_end]
        )
        + text[block_end:]
    )
    legacy_match = re.search(r"(?m)^\s*L\d*:", masked_for_legacy)
    if legacy_match:
        match = legacy_match
        legacy_line = text.count("\n", 0, match.start()) + 1
        legacy_column = match.start() - text.rfind("\n", 0, match.start())
        raise JianpuSyntaxError(
            _Token(
                match.group().strip(),
                legacy_line,
                legacy_column,
                _utf16_length(text[: match.start()]),
                _utf16_length(text[: match.end()]),
            ),
            "旧歌词语法已移除；歌词统一写在一个 /L: .../ 块中",
        )

    body = text[start_match.end() : end]
    invalid_slash = next(
        (match for match in _LYRIC_SLASH_PATTERN.finditer(body) if match[0][0] == "/"),
        None,
    )
    if invalid_slash is not None:
        slash = invalid_slash.start() + start_match.end()
        slash_line = text.count("\n", 0, slash) + 1
        slash_column = slash - text.rfind("\n", 0, slash)
        raise JianpuSyntaxError(
            _Token(
                "/",
                slash_line,
                slash_column,
                _utf16_length(text[:slash]),
                _utf16_length(text[: slash + 1]),
            ),
            "歌词正文不能包含保留符号 /",
        )

    # 换行等同空白：小节由 `|` 划分，与谱面正文规则一致。以下在原始 body 上
    # 带偏移解析，使内容错误能锚定到出错小节/词的实际行列。
    def line_col(pos: int) -> tuple[int, int]:
        return text.count("\n", 0, pos) + 1, pos - text.rfind("\n", 0, pos)

    raw_measures: list[tuple[str, int]] = []
    measure_pos = start_match.end()
    for measure_part in body.split("|"):
        raw_measures.append((measure_part, measure_pos))
        measure_pos += len(measure_part) + 1
    if raw_measures and not raw_measures[-1][0].strip():
        raw_measures.pop()
    if not raw_measures:
        error = JianpuSyntaxError(
            _Token(
                "/L:",
                line,
                column,
                _utf16_length(text[: start_match.start()]),
                _utf16_length(text[: start_match.end()]),
            ),
            "歌词块不能为空",
        )
        if recovery is None or recovery.playback:
            raise error
        recovery.errors[0] = error
        masked = list(text)
        for index in range(start_match.start(), block_end):
            if masked[index] not in "\r\n":
                masked[index] = " "
        return [], "".join(masked)

    lane_count: int | None = None
    parsed: list[list[list[tuple[Fraction, Fraction, str]]]] = []

    def parse_lyric_measure(
        raw_measure: str,
        measure_offset: int,
    ) -> list[list[tuple[Fraction, Fraction, str]]]:
        nonlocal lane_count
        raw_lanes: list[tuple[str, int]] = []
        lane_pos = measure_offset
        for lane_part in raw_measure.split("&"):
            raw_lanes.append((lane_part, lane_pos))
            lane_pos += len(lane_part) + 1
        if lane_count is None:
            lane_count = len(raw_lanes)
        elif len(raw_lanes) != lane_count:
            anchor = measure_offset + len(raw_measure) - len(raw_measure.lstrip())
            anchor_end = measure_offset + len(raw_measure.rstrip())
            if anchor_end <= anchor:
                anchor_end = anchor + 1
            error_line, error_column = line_col(anchor)
            raise JianpuSyntaxError(
                _Token(
                    raw_measure.strip() or "&",
                    error_line,
                    error_column,
                    _utf16_length(text[:anchor]),
                    _utf16_length(text[:anchor_end]),
                ),
                "每个歌词小节必须有相同数量的 & 分隔流",
            )
        measure_lanes: list[list[tuple[Fraction, Fraction, str]]] = []
        for raw_lane, lane_offset in raw_lanes:
            cursor = Fraction(0)
            entries: list[tuple[Fraction, Fraction, str]] = []
            for word_match in re.finditer(r"\S+", raw_lane):
                raw_word = word_match.group()
                word_start = lane_offset + word_match.start()
                word_end = lane_offset + word_match.end()
                # 显式时值花括号语法：h{Twinkle}、q{star} 等。
                # 花括号明确分隔时值前缀和歌词正文，绕过英文保护规则。
                brace_match = _BRACE_LYRIC_PATTERN.match(raw_word)
                if re.match(_FRACTIONAL_LYRIC_PREFIX, raw_word):
                    fractional = _FRACTIONAL_LYRIC_PATTERN.fullmatch(raw_word)
                    try:
                        duration = (
                            Fraction(fractional["length"])
                            if fractional
                            else Fraction(0)
                        )
                    except ZeroDivisionError:
                        duration = Fraction(0)
                    if duration <= 0:
                        error_line, error_column = line_col(word_start)
                        raise JianpuSyntaxError(
                            _Token(
                                raw_word,
                                error_line,
                                error_column,
                                _utf16_length(text[:word_start]),
                                _utf16_length(text[:word_end]),
                            ),
                            "歌词分数时值必须是正分数，例如 1/3${la}$ 或 1/3$0$",
                        )
                    assert fractional is not None
                    word = fractional["content"] or "0"
                elif brace_match:
                    prefix, content = brace_match.group("prefix", "content")
                    if duration_prefix(prefix) != prefix:
                        error_line, error_column = line_col(word_start)
                        raise JianpuSyntaxError(
                            _Token(
                                raw_word,
                                error_line,
                                error_column,
                                _utf16_length(text[:word_start]),
                                _utf16_length(text[:word_end]),
                            ),
                            f"无效的歌词时值前缀「{prefix}」",
                        )
                    duration, _ = consume_duration_prefix(prefix)
                    word = content
                elif _MALFORMED_BRACE_LYRIC_PATTERN.match(raw_word):
                    error_line, error_column = line_col(word_start)
                    raise JianpuSyntaxError(
                        _Token(
                            raw_word,
                            error_line,
                            error_column,
                            _utf16_length(text[:word_start]),
                            _utf16_length(text[:word_end]),
                        ),
                        "歌词花括号格式错误，正确写法如 h{Twinkle}、q{star}",
                    )
                else:
                    duration, word = consume_duration_prefix(raw_word)
                    # w/h/q/s/d are both duration prefixes and the start of
                    # ordinary Latin lyric words such as "do" or "we".
                    # Preserve alphabetic words; qf/qs are already excluded
                    # by consume_duration_prefix and never reach here.
                    if (
                        word
                        and word.isascii()
                        and word.isalpha()
                        and raw_word[0] in "whqsd"
                    ):
                        duration, word = Fraction(1), raw_word
                if word == "0":
                    cursor += duration
                    continue
                if not word:
                    error_line, error_column = line_col(word_start)
                    raise JianpuSyntaxError(
                        _Token(
                            raw_word,
                            error_line,
                            error_column,
                            _utf16_length(text[:word_start]),
                            _utf16_length(text[:word_end]),
                        ),
                        "歌词时值前缀后缺少歌词；空拍请使用 q0、s0 等写法",
                    )
                entries.append((cursor, duration, word))
                cursor += duration
            measure_lanes.append(entries)
        return measure_lanes

    for raw_measure, measure_offset in raw_measures:
        try:
            parsed.append(parse_lyric_measure(raw_measure, measure_offset))
        except JianpuSyntaxError as exc:
            if recovery is None:
                raise
            if recovery.playback:
                # The lyric streams are verses of voice 1, not musical lanes.
                # Known lyric bar boundaries permit a voice-1 mute without
                # shifting any of the remaining lyric or score measures.
                recovery.errors.setdefault(len(parsed), exc)
                recovery.muted_lanes.setdefault(len(parsed), set()).add(1)
                parsed.append([[] for _ in range(lane_count or 1)])
                continue
            # Keep the measures before the error; the shared recovery path
            # marks the errored measure and drops lyrics only after it.
            recovery.errors[len(parsed)] = exc
            break

    if unterminated_error is not None:
        # Mark the measure where the lyric block stops so the final render
        # still tells the user why the lyrics end there.
        recovery.errors.setdefault(len(parsed), unterminated_error)

    lyrics = [
        _LyricLine(
            verse=lane_index + 1,
            measures=[measure[lane_index] for measure in parsed],
            source_line=line,
            source_start=_utf16_length(text[: start_match.start()]),
            source_end=_utf16_length(text[:block_end]),
        )
        for lane_index in range(lane_count or 0)
    ]
    masked = list(text)
    for index in range(start_match.start(), block_end):
        if masked[index] not in "\r\n":
            masked[index] = " "
    return lyrics, "".join(masked)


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
                "歌词小节数不能超过谱面小节数",
            )
        for measure_index, entries in enumerate(line.measures[: len(score.measures)]):
            measure = score.measures[measure_index]
            target_duration = measure.duration
            for start, duration, text in entries:
                if start + duration > target_duration:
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
