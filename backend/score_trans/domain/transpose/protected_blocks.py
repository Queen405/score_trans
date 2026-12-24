"""调号重写期间以元数据占位保护多个歌词和和弦块。"""

from __future__ import annotations

import re

from ..parse.measures.chords import find_chord_block_end
from ..parse.measures.lyrics import _find_lyric_block_end

_BLOCK_START = re.compile(r"(?m)^[ \t]*/(?P<kind>L|C):")
_MARKER = "@text __SCORE_TRANS_REKEY_BLOCK_{index}__"


def _block_end(text: str, match: re.Match[str]) -> int:
    if match.group("kind") == "C":
        close = find_chord_block_end(text, match.end())
    else:
        close = _find_lyric_block_end(text, match.end())
    return len(text) if close is None else close + 1


def _protect_blocks(text: str) -> tuple[str, list[str]]:
    pieces: list[str] = []
    blocks: list[str] = []
    cursor = 0
    while match := _BLOCK_START.search(text, cursor):
        end = _block_end(text, match)
        start = match.start()
        block = text[start:end]
        pieces.append(text[cursor:start])
        pieces.append(_MARKER.format(index=len(blocks)))
        pieces.append("\n" * block.count("\n"))
        blocks.append(block)
        cursor = end
    if not blocks:
        return text, []
    pieces.append(text[cursor:])
    return "".join(pieces), blocks


def _restore_blocks(text: str, blocks: list[str]) -> str:
    restored = text
    for index, block in enumerate(blocks):
        marker = _MARKER.format(index=index) + "\n" * block.count("\n")
        restored = restored.replace(marker, block, 1)
    return restored
