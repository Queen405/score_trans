"""为和弦块检测掩蔽注释、标题和歌词，保持原文偏移不变。"""

from __future__ import annotations

import re

_LYRIC_START = re.compile(r"(?m)^[ \t]*/L:")
_NON_BODY_LINE = re.compile(r"(?m)^[ \t]*(?:title=|//)")


def _mask_span(text: str, start: int, end: int) -> str:
    return (
        text[:start]
        + "".join(char if char in "\r\n" else " " for char in text[start:end])
        + text[end:]
    )


def _chord_search_text(text: str) -> str:
    from .lyrics import _find_lyric_block_end

    masked = text
    cursor = 0
    while match := _LYRIC_START.search(text, cursor):
        close = _find_lyric_block_end(text, match.end())
        end = len(text) if close is None else close + 1
        masked = _mask_span(masked, match.start(), end)
        cursor = end

    for match in _NON_BODY_LINE.finditer(masked):
        end = masked.find("\n", match.start())
        masked = _mask_span(masked, match.start(), len(masked) if end < 0 else end)
    for match in re.finditer(r"//", masked):
        end = masked.find("\n", match.start())
        masked = _mask_span(masked, match.start(), len(masked) if end < 0 else end)
    return masked
