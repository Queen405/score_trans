"""临时遮盖正文错误，保留小节结构与 UTF-16 选区。"""

from __future__ import annotations

import re
from bisect import bisect_left

from ....models.syntax.schemas import SyntaxDiagnostic
from ..document.lexer import _is_key_or_time_token, _is_tempo_token
from ..notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_OPEN_PATTERN,
    _TextPositionIndex,
    _Token,
)


def _preserve_token(raw: str) -> bool:
    return (
        raw in {"|", "||", "|:", ":|"}
        or raw in _ENDING_CLOSE_TOKENS
        or _ENDING_OPEN_PATTERN.fullmatch(raw) is not None
        or re.fullmatch(r"\*\d+", raw) is not None
        or _is_key_or_time_token(raw)
        or _is_tempo_token(raw)
    )


class DiagnosticMask:
    """Apply diagnostic masks in discovery order, without rescanning old ranges."""

    def __init__(
        self,
        text: str,
        tokens: list[_Token],
        positions: _TextPositionIndex,
        issues: list[SyntaxDiagnostic] | None = None,
    ) -> None:
        self.original = text
        self.characters = list(text)
        self.positions = positions
        self.tokens = sorted(
            (
                token
                for token in tokens
                if token.start_utf16 is not None and token.end_utf16 is not None
            ),
            key=lambda token: token.start_utf16 or 0,
        )
        self.starts = [token.start_utf16 or 0 for token in self.tokens]
        for issue in issues or ():
            self.add(issue)

    def text(self) -> str:
        return "".join(self.characters)

    def add(self, diagnostic: SyntaxDiagnostic) -> None:
        if diagnostic.end <= diagnostic.start:
            return
        start = self.positions.codepoint(diagnostic.start)
        end = self.positions.codepoint(diagnostic.end)
        for index in range(start, end):
            if self.characters[index] not in {"\n", "\r"}:
                self.characters[index] = " " * (
                    self.positions.offsets[index + 1] - self.positions.offsets[index]
                )
        if diagnostic.description.key == "diagnostic.laneOverflow":
            self._keep_structure(diagnostic)

    def _keep_structure(self, diagnostic: SyntaxDiagnostic) -> None:
        first = bisect_left(self.starts, diagnostic.start)
        last = bisect_left(self.starts, diagnostic.end)
        body_index: int | None = None
        for token in self.tokens[first:last]:
            assert token.start_utf16 is not None and token.end_utf16 is not None
            if token.end_utf16 > diagnostic.end or token.start_utf16 >= token.end_utf16:
                continue
            start = self.positions.codepoint(token.start_utf16)
            if _preserve_token(token.value):
                end = self.positions.codepoint(token.end_utf16)
                self.characters[start:end] = list(self.original[start:end])
            elif body_index is None:
                body_index = start
        if body_index is not None:
            self.characters[body_index] = "0".ljust(
                self.positions.offsets[body_index + 1]
                - self.positions.offsets[body_index]
            )
