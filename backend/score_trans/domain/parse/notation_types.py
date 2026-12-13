"""简谱解析中的文档选项、带来源位置的词元及分谱结果。"""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from fractions import Fraction

from ...models.common.errors import JianpuValidationError
from ...models.common.messages import LocalizedMessage
from ...models.common.types import (
    InstrumentProfile,
)
from ...models.score import (
    JianpuScore,
)
from ...models.syntax.schemas import (
    SyntaxDiagnostic,
    SyntaxSeverity,
    diagnostic_text,
)

MIN_TEMPO = 20


MAX_TEMPO = 300


# 歌词显式时值语法：h{Twinkle}、q{star} 等。
# 花括号明确分隔时值前缀和歌词正文，避免英文歌词被保护规则吞掉时值。
_LYRIC_DURATION_PREFIX = r"(?:[whqs]|d+)"


_FRACTIONAL_LYRIC_PREFIX = r"[0-9]+/[0-9]+\$"


_FRACTIONAL_LYRIC_PATTERN = re.compile(
    r"(?P<length>[0-9]+/[0-9]+)\$(?:0|\{(?P<content>[^{}]+)\})\$"
)


_BRACE_LYRIC_PATTERN = re.compile(
    rf"^(?P<prefix>{_LYRIC_DURATION_PREFIX})\{{(?P<content>[^{{}}]+)\}}$"
)


# 仅匹配 "时值前缀 + {" 开头但不构成完整合法花括号语法的词项（用于报错）。
_MALFORMED_BRACE_LYRIC_PATTERN = re.compile(rf"^{_LYRIC_DURATION_PREFIX}\{{")


# 跳房子（反复跳跃房子 / volta endings）：{1.} 开房子（也接受 {1}、{1,2.}、
# 全角逗号），{.} 显式闭房子（仅用于 stop 落在普通 | 的 MusicXML 往返场景）。
# 自动闭合点：:|、下一个 {N.}、|| 与曲终，手写文本通常不需要 {.}。
_ENDING_OPEN_PATTERN = re.compile(r"^\{([1-9]\d*(?:\s*[,，]\s*[1-9]\d*)*)\.?\}$")


_ENDING_CLOSE_TOKEN = "{.}"


_ENDING_DISCONTINUE_TOKEN = "{~.}"


_ENDING_CLOSE_TOKENS = {_ENDING_CLOSE_TOKEN, _ENDING_DISCONTINUE_TOKEN}


@dataclass(slots=True)
class JianpuOptions:
    key: str = "C"
    key_explicit: bool = False
    beats: int = 4
    beat_type: int = 4
    meter_explicit: bool = False
    title: str | None = None
    tempo: int | None = None
    instrument_profile: InstrumentProfile = "general"


@dataclass(slots=True)
class ParsedToken:
    kind: str
    value: str
    duration: Fraction = Fraction(1, 1)
    octave_shift: int = 0
    accidental: Fraction = Fraction(0, 1)


@dataclass(slots=True)
class _Token:
    value: str
    line: int
    column: int
    start_utf16: int | None = None
    end_utf16: int | None = None
    measure: str | None = None
    standalone_line: bool = False


@dataclass(slots=True)
class _LyricLine:
    verse: int
    measures: list[list[tuple[Fraction, Fraction, str, _Token]]]
    source_line: int = 1
    source_start: int = 0
    source_end: int = 0


class JianpuSyntaxError(JianpuValidationError):
    """A syntax error that retains the source token used to produce it."""

    error_code = "jianpu_syntax"

    def __init__(
        self,
        token: _Token,
        message: LocalizedMessage,
        *,
        severity: SyntaxSeverity = "error",
    ) -> None:
        self.token = token
        self.severity: SyntaxSeverity = severity
        self.localized = message
        self.detail = diagnostic_text(message)
        super().__init__(f"第 {token.line} 行第 {token.column} 列：{self.detail}")

    def diagnostic(self) -> SyntaxDiagnostic:
        start = self.token.start_utf16 if self.token.start_utf16 is not None else 0
        end = self.token.end_utf16 if self.token.end_utf16 is not None else start
        return SyntaxDiagnostic(
            id=f"syntax-error-{self.token.line}-{self.token.column}-{start}-{end}",
            message=self.localized,
            line=self.token.line,
            column=self.token.column,
            start=start,
            end=end,
            severity=self.severity,
            measure=self.token.measure,
        )


@dataclass(slots=True)
class ParsedJianpuPart:
    score: JianpuScore
    part_index: int
    part_name: str
    body_start_utf16: int
    body_end_utf16: int
    page_index: int = 0
    page_input_file_name: str = ""
    measure_number_base: int = 1
    group_error: SyntaxDiagnostic | None = None
    source_page: int | None = None
    playback_muted_lanes: dict[int, set[int]] = field(default_factory=dict)


class _TextPositionIndex:
    """Map Python character positions to the editor's UTF-16 offsets once."""

    def __init__(self, text: str) -> None:
        self.offsets = [0]
        self.lines = [0]
        for index, character in enumerate(text):
            self.offsets.append(
                self.offsets[-1] + (2 if ord(character) > 0xFFFF else 1)
            )
            if character == "\n":
                self.lines.append(index + 1)

    def codepoint(self, offset: int) -> int:
        return min(len(self.offsets) - 1, bisect_left(self.offsets, offset))

    def line_start(self, offset: int) -> int:
        index = self.codepoint(offset)
        return self.offsets[self.lines[bisect_right(self.lines, index) - 1]]

    def line_column(self, offset: int) -> tuple[int, int]:
        index = self.codepoint(offset)
        line = bisect_right(self.lines, index) - 1
        return line + 1, index - self.lines[line] + 1


def _utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _syntax_error(token: _Token, message: LocalizedMessage) -> ValueError:
    return JianpuSyntaxError(token, message)


def _contextual_syntax_error(
    token: _Token | None, message: LocalizedMessage
) -> ValueError:
    if token is None:
        return JianpuSyntaxError(
            _Token(value="", line=1, column=1, start_utf16=0, end_utf16=0),
            message,
        )
    return JianpuSyntaxError(token, message)


def _source_token(text: str, start: int, end: int, value: str | None = None) -> _Token:
    """行列按原文字符计数，编辑器选区按 UTF-16 计数。错误文案中的符号可能与原文切片不同。"""
    line = text.count("\n", 0, start) + 1
    line_start = text.rfind("\n", 0, start) + 1
    return _Token(
        value=text[start:end] if value is None else value,
        line=line,
        column=start - line_start + 1,
        start_utf16=_utf16_length(text[:start]),
        end_utf16=_utf16_length(text[:end]),
    )
