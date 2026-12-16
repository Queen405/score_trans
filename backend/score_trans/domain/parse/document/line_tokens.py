from __future__ import annotations
import re
from ..notation_types import (
    _Token,
    _utf16_length,
)


def _token_with_offsets(
    value: str,
    position: tuple[int, int, int, str],
    *,
    measure: str | None = None,
    standalone_line: bool = False,
) -> _Token:
    line, column, line_start_utf16, original_line = position
    return _Token(
        value=value,
        line=line,
        column=max(0, column) + 1,
        start_utf16=_utf16_length(original_line[: max(0, column)]) + line_start_utf16,
        end_utf16=_utf16_length(original_line[: max(0, column) + len(value)])
        + line_start_utf16,
        measure=measure,
        standalone_line=standalone_line,
    )


def _strip_inline_comment(line: str) -> str:
    comment_start = line.find("//")
    if comment_start < 0:
        return line
    return line[:comment_start]


def _strip_leading_measure_label(line: str) -> str:
    match = re.match(r"^\s*(\d+)([.:：])(?P<gap>\s+|$)", line)
    if match is None:
        return line
    number = int(match.group(1))
    separator = match.group(2)
    # 与 _is_measure_label_token 规则对齐：
    # 冒号分隔（AI 小节编号，如 "272:"）或点号分隔且数字 >7（如 "10."）才按标签剥离；
    # 点号分隔且 0<=N<=7（如 "1."、"0."）按附点音符处理，不剥离（否则吞掉合法音符）。
    if separator in {":", "："}:
        return line[match.end() :]
    if number > 7:
        return line[match.end() :]
    return line


def _is_measure_label_token(token: str) -> bool:
    match = re.fullmatch(r"(\d+)([.:：])", token.strip())
    if match is None:
        return False
    return match.group(2) != "." or int(match.group(1)) > 7
