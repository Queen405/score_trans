"""按调号分段移调，保留原有换行与来源映射。"""

from __future__ import annotations

import logging

from ...models.common.types import AccidentalMode
from ...models.jianpu.types import RekeyResult, RekeySkipReason
from ..parse.jianpu_text import parse_jianpu_score
from .rekey_anchors import _build_rekey_mappings, _to_utf16_mappings
from .rekey_keys import (
    _changed_segments,
    _content_columns,
    _find_key_tokens,
    _governing_key_map,
    _Segment,
)
from .rekey_pitch import (
    _detect_newline,
    _is_lyric_or_text_line,
    _is_metadata_line,
    _normalize_newlines,
    _rekey_note_line,
)

logger = logging.getLogger(__name__)


def rekey_text(
    text: str,
    previous_text: str,
    *,
    accidental_mode: AccidentalMode = "auto",
) -> RekeyResult:
    """根据之前的简谱文本，将当前文本中的音符按新调号转调以保持音高不变。

    以 token 级定位调号(1=X，可独占一行或紧跟在小节线 | 之后)，覆盖顶部换调、
    中途换调、行内换调、删除调号与多字符调号(Bb/F#)。调号、拍号、歌词、注释、
    小节线、空白与排版原样保留。

    两条路径：
    1. 纯调号编辑(剥掉调号后两段文本的非空行完全相同)时，音符一一对应，按每个
       字符的「管辖调」逐段重写。删除调号能走通这条路——被删调号管辖的音符会
       回退到此刻真正生效的调(前一个调号，或无调号时的 _DEFAULT_KEY)。
    2. 内容也变了时落回按调号序列定位区间：调号数相同按下标配对，不同则按 LCS
       对齐，只转调「变化的调号之后、到下一个调号(或文末)」之间的音符。

    previous_text 只用于读取旧调号(纯正则扫描)，不参与记谱，因此刻意不做解析校验：
    调用方(编辑器)的基线常是打字中间态，如 1= 或 1=E5，解析它们只会让整类真实
    编辑无法转调。当前文本 text 仍须可解析，否则无法保证改写结果合法。

    删除调号并且同时改动音符的情形无解：音符无法一一对应，路径 1 的门控不成立，
    路径 2 也定不出区间，此时返回 unresolvable_key_change。
    """
    try:
        parse_jianpu_score(text)
    except Exception as exc:  # noqa: BLE001
        logger.warning("解析简谱失败：%s", exc)
        return RekeyResult(text, "parse_error", str(exc))

    return _rewrite_score(text, previous_text, accidental_mode)


def _split_lyric_block(text: str) -> tuple[str, str]:
    start = text.find("/L:")
    if start < 0:
        return text, ""
    # 确保 /L: 在行首（前面只有空白），避免匹配注释中的 /L:
    line_start = text.rfind("\n", 0, start) + 1
    if text[line_start:start].strip():
        return text, ""
    return text[:start], text[start:]


def _rekey_by_governing_key(
    old_normalized: str,
    new_normalized: str,
    accidental_mode: AccidentalMode,
) -> str | None:
    """纯调号编辑时按管辖调逐段重写；内容也变了则返回 None，交回调号序列路径。

    剥掉调号后，逐行的非空白内容必须完全相同。空白差异只改变视觉间距，
    不改变音符对应关系；这也能覆盖删除行内调号后留下两个空格的真实编辑。
    """
    old_masked, old_keys = _governing_key_map(old_normalized)
    new_masked, new_keys = _governing_key_map(new_normalized)
    old_indexes = [index for index, line in enumerate(old_masked) if line.strip()]
    new_indexes = [index for index, line in enumerate(new_masked) if line.strip()]

    def content(line: str) -> str:
        return "".join(character for character in line if not character.isspace())

    if [content(old_masked[i]) for i in old_indexes] != [
        content(new_masked[i]) for i in new_indexes
    ]:
        return None

    lines = new_normalized.split("\n")
    for old_index, new_index in zip(old_indexes, new_indexes):
        old_line_keys = _content_keys(old_keys[old_index], old_masked[old_index])
        new_line_keys = _content_keys(new_keys[new_index], new_masked[new_index])
        if old_line_keys == new_line_keys:
            continue
        # metadata 判定必须用剥掉调号后的内容：行首调号（如「1=G 5 6 7」）会让
        # _KEY_LINE 把整行误判为纯调号行，漏掉调号所在小节的音符。
        masked_line = new_masked[new_index]
        if _is_lyric_or_text_line(masked_line) or _is_metadata_line(masked_line):
            continue
        lines[new_index] = _rekey_line_by_key_runs(
            lines[new_index], old_line_keys, new_line_keys, accidental_mode
        )
    return "\n".join(lines)


def _rekey_line_by_key_runs(
    line: str,
    old_line_keys: list[str],
    new_line_keys: list[str],
    accidental_mode: AccidentalMode,
) -> str:
    """按 (旧管辖调, 新管辖调) 相同的最大连续区段重写一行。

    分段而不是整行处理，是为了让一行里同时存在旧段与新段的情形也正确——行内换调
    (如「1 2 | 1=D 3 4」)会把一行切成两个管辖调不同的区段。
    """
    columns = _content_columns(line)
    pieces: list[str] = []
    cursor = 0
    index = 0
    while index < len(columns):
        pair = (old_line_keys[index], new_line_keys[index])
        end = index
        while end < len(columns) and (old_line_keys[end], new_line_keys[end]) == pair:
            end += 1
        start_column = columns[index]
        end_column = columns[end - 1] + 1
        pieces.append(line[cursor:start_column])
        body = line[start_column:end_column]
        if pair[0] != pair[1] and body.strip():
            body = _rekey_note_line(body, pair[0], pair[1], accidental_mode)
        pieces.append(body)
        cursor = end_column
        index = end
    pieces.append(line[cursor:])
    return "".join(pieces)


def _apply_segment(
    lines: list[str],
    segment: _Segment,
    accidental_mode: AccidentalMode,
) -> None:
    """就地转调 lines 中 segment 覆盖的区间。"""
    for line_index in range(segment.start_line, segment.end_line + 1):
        if line_index >= len(lines):
            break
        line = lines[line_index]
        start = segment.start_col if line_index == segment.start_line else 0
        end = segment.end_col if line_index == segment.end_line else len(line)
        if start >= end:
            continue
        head, body, tail = line[:start], line[start:end], line[end:]
        # 边界行也要过 metadata 判定：歌词/文本/拍号行若正好落在区间首尾，
        # 直接按音符处理会把「L: 1 2」改写成「L: 4, 5,」。
        # 区间起点紧跟在调号 token 之后，因此 body 不会包含本段调号本身。
        if _is_metadata_line(body):
            continue
        lines[line_index] = (
            head
            + _rekey_note_line(body, segment.old_key, segment.new_key, accidental_mode)
            + tail
        )


def _by_segments(
    text: str,
    previous_scan_normalized: str,
    scan_normalized: str,
    lyric_block: str,
    accidental_mode: AccidentalMode,
) -> RekeyResult:
    normalized = scan_normalized
    newline = _detect_newline(text)
    old_tokens = _find_key_tokens(previous_scan_normalized)
    new_tokens = _find_key_tokens(scan_normalized)
    if not new_tokens:
        return RekeyResult(text, "no_key_token")

    segments, saw_key_edit = _changed_segments(old_tokens, new_tokens, normalized)
    if not segments:
        # 调号序列没变属于正常无事发生；变了却定不出区间才是用户需要知道的跳过。
        reason: RekeySkipReason | None = (
            "unresolvable_key_change" if saw_key_edit else None
        )
        return RekeyResult(text, reason)

    lines = scan_normalized.split("\n")
    # 区间互不重叠，倒序应用可让尚未处理的区间偏移保持有效。
    for segment in reversed(segments):
        _apply_segment(lines, segment, accidental_mode)
    return RekeyResult(newline.join(("\n".join(lines) + lyric_block).split("\n")))


def _mapped_result(
    text: str,
    rewritten: str,
    scan_normalized: str,
    lyric_block: str,
    full_normalized: str,
) -> RekeyResult:
    newline = _detect_newline(text)
    if rewritten == scan_normalized:
        # 纯调号编辑但无改动：调号序列没变，或新旧管辖调本就相同。
        return RekeyResult(text)
    output = newline.join((rewritten + lyric_block).split("\n"))
    mapping = _build_rekey_mappings(full_normalized, output)
    return RekeyResult(
        output,
        anchor_mapping=(
            _to_utf16_mappings(mapping, text, output) if mapping is not None else None
        ),
    )


def _content_keys(keys: list[str], line: str) -> list[str]:
    return [key for key, char in zip(keys, line, strict=True) if not char.isspace()]


def _rewrite_score(
    text: str, previous_text: str, accidental_mode: AccidentalMode
) -> RekeyResult:
    normalized = _normalize_newlines(text)
    previous_normalized = _normalize_newlines(previous_text)
    full_normalized = normalized
    normalized, lyric_block = _split_lyric_block(normalized)
    previous_normalized, _previous_lyric_block = _split_lyric_block(previous_normalized)
    scan_normalized = normalized
    previous_scan_normalized = previous_normalized

    # 先试管辖调路径。它必须早于 new_tokens 判空：删掉唯一调号后新文本已无 token，
    # 但那恰恰是需要回退到 _DEFAULT_KEY 的情形。
    rewritten = _rekey_by_governing_key(
        previous_scan_normalized, scan_normalized, accidental_mode
    )
    if rewritten is not None:
        return _mapped_result(
            text, rewritten, scan_normalized, lyric_block, full_normalized
        )

    return _by_segments(
        text, previous_scan_normalized, scan_normalized, lyric_block, accidental_mode
    )
