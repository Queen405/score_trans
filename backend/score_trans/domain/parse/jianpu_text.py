from __future__ import annotations

import json
import re
from bisect import bisect_left, bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from fractions import Fraction

from ...models.common.errors import JianpuValidationError
from ...models.common.messages import LocalizedMessage, msg, technical
from ...models.common.types import (
    ACCEPTED_INSTRUMENT_PROFILES,
    SUPPORTED_INSTRUMENT_PROFILES,
    InstrumentProfile,
    normalize_instrument_profile,
)
from ...models.score import (
    DEFAULT_TEMPO,
    Beat,
    DocumentState,
    Event,
    GracePosition,
    JianpuPitch,
    JianpuScore,
    Measure,
    SlideDirection,
    TextBlock,
    TupletSpan,
)
from ...models.syntax.schemas import (
    LyricLineSummary,
    SyntaxDiagnostic,
    SyntaxSeverity,
    diagnostic_text,
)
from ...utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from ..constants import DYNAMICS, MICROTONAL_TOKEN_TO_ALTER
from ..endings import ending_spans, normalize_ending_number
from ..jianpu_tokens import (
    DURATION_PREFIXES,
    MAX_MULTI_REST_MEASURES,
    MULTI_REST_BAR,
    TUPLET_OPEN_PATTERN,
    TUPLET_TOKEN,
    consume_duration_prefix,
    consume_duration_suffix,
    duration_prefix,
    multi_rest_count,
    tuplet_ratio,
    tuplet_token_pattern,
)
from ..measure_counts import find_measure_count_mismatch
from ..performance_marks import (
    PERFORMANCE_MARKS,
    event_mark_ids,
    get_performance_mark,
    mark_for_token,
    normalize_event_marks,
)
from ..pitch_spelling import jianpu_pitch_to_written
from ..playback_timeline import find_house_number_mismatch
from ..voices import split_staff_name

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
    measures: list[list[tuple[Fraction, Fraction, str]]]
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
    playback_muted_lanes: dict[int, set[int]] = field(default_factory=dict)


def parse_jianpu(text: str) -> tuple[JianpuOptions, list[ParsedToken]]:
    score = parse_jianpu_score(text)
    options = JianpuOptions(
        key=score.target_key,
        beats=score.beats,
        beat_type=score.beat_type,
        title=score.title,
        tempo=score.tempo,
        instrument_profile=score.instrument_profile,
    )
    tokens: list[ParsedToken] = []
    for measure in score.measures:
        for event in measure.events:
            if event.kind == "rest":
                tokens.append(ParsedToken("rest", "0", event.duration))
            else:
                pitch = event.pitches[0] if event.pitches else JianpuPitch(1)
                tokens.append(
                    ParsedToken(
                        "note",
                        str(pitch.degree),
                        event.duration,
                        pitch.octave,
                        pitch.accidental,
                    )
                )
        tokens.append(ParsedToken("bar", "|"))
    return options, tokens


_PART_MARKER_RE = re.compile(
    r"^[ \t]*//[ \t]*@part[ \t]+(?P<number>\d+)[ \t]+"
    r'name=(?P<name>"(?:\\.|[^"\\])*")[ \t]*\r?$',
    re.MULTILINE,
)
_PART_MARKER_START_RE = re.compile(
    r"^[ \t]*//[ \t]*@part\b.*$",
    re.MULTILINE,
)
_PAGE_MARKER_START_RE = re.compile(
    r"^[ \t]*//[ \t]*@page\b.*$",
    re.MULTILINE,
)


@dataclass(slots=True)
class _ParsedPageMarker:
    number: int
    input_file_name: str
    start: int
    end: int


def _marker_token(text: str, start: int, end: int) -> _Token:
    line = text.count("\n", 0, start) + 1
    line_start = text.rfind("\n", 0, start) + 1
    return _Token(
        value=text[start:end],
        line=line,
        column=start - line_start + 1,
        start_utf16=_utf16_length(text[:start]),
        end_utf16=_utf16_length(text[:end]),
    )


def _find_page_markers(text: str) -> list[_ParsedPageMarker]:
    markers: list[_ParsedPageMarker] = []
    for match in _PAGE_MARKER_RE.finditer(text):
        number = int(match.group("number"))
        raw_name = match.group("name")
        input_file_name = ""
        if raw_name:
            try:
                parsed_name = json.loads(raw_name)
            except json.JSONDecodeError as exc:
                raise JianpuSyntaxError(
                    _marker_token(text, match.start(), match.end()),
                    msg("diagnostic.pageJson"),
                ) from exc
            if not isinstance(parsed_name, str):
                raise JianpuSyntaxError(
                    _marker_token(text, match.start(), match.end()),
                    msg("diagnostic.pageName"),
                )
            input_file_name = parsed_name
        markers.append(
            _ParsedPageMarker(
                number=number,
                input_file_name=input_file_name,
                start=match.start(),
                end=match.end(),
            )
        )
    return markers


def jianpu_page_spans(text: str) -> list[tuple[int, int, int]]:
    """Return (page start, body start, page end) code-point offsets in page order."""
    markers = _find_page_markers(text)
    if len(markers) != len(list(_PAGE_MARKER_START_RE.finditer(text))) or any(
        marker.number != index for index, marker in enumerate(markers, start=1)
    ):
        raise ValueError("分页标记无效或不连续")
    return [
        (
            marker.start,
            marker.end + int(text[marker.end : marker.end + 1] == "\n"),
            markers[index + 1].start if index + 1 < len(markers) else len(text),
        )
        for index, marker in enumerate(markers)
    ]


def _strip_page_marker_lines(text: str) -> str:
    # Blank marker content instead of deleting it so line numbers and UTF-16
    # offsets in the remaining text stay aligned with the original document.
    return _PAGE_MARKER_RE.sub(lambda match: " " * _utf16_length(match.group(0)), text)


def parse_jianpu_scores(text: str, *, title: str | None = None) -> list[JianpuScore]:
    return [part.score for part in parse_jianpu_parts(text, title=title)]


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


class _ValidationSession:
    """Private to one validation request; never shares mutable scores across requests."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.positions = _TextPositionIndex(text)
        self._scores: dict[
            tuple[str, str | None, str, int, int, int, bool, bool],
            tuple[JianpuScore, DocumentState],
        ] = {}
        self._original_parts: list[ParsedJianpuPart] | ValueError | None = None
        self._last_text: str | None = None
        self._last_parts: list[ParsedJianpuPart] | ValueError | None = None
        self._counts: dict[str, int | None] = {}

    def parse_score(
        self,
        text: str,
        *,
        title: str | None,
        state: DocumentState,
        close_open_ending: bool = True,
    ) -> JianpuScore:
        key = (
            text,
            title,
            state.key,
            state.beats,
            state.beat_type,
            state.tempo,
            state.tempo_explicit,
            close_open_ending,
        )
        saved = self._scores.get(key)
        if saved is None:
            score = parse_jianpu_score(
                text,
                title=title,
                _document_state=state,
                _close_open_ending=close_open_ending,
            )
            self._scores[key] = (score, replace(state))
        else:
            score, end_state = saved
            state.key = end_state.key
            state.beats = end_state.beats
            state.beat_type = end_state.beat_type
            state.tempo = end_state.tempo
            state.tempo_explicit = end_state.tempo_explicit
        # Only the score and measure metadata are changed by strict part assembly
        # (absolute offsets, page metadata, cross-page endings). Events are read-only
        # in validation, so do not deep-copy the musical event graph on every retry.
        return replace(score, measures=[replace(measure) for measure in score.measures])

    def parts(self, text: str) -> list[ParsedJianpuPart]:
        result = (
            self._original_parts
            if text == self.text
            else (self._last_parts if text == self._last_text else None)
        )
        if result is None:
            try:
                result = parse_jianpu_parts(text, _validation_session=self)
            except JianpuSyntaxError as exc:
                result = JianpuSyntaxError(
                    replace(exc.token), exc.localized, severity=exc.severity
                )
            except ValueError as exc:
                result = ValueError(str(exc))
            if text == self.text:
                self._original_parts = result
            else:
                self._last_text, self._last_parts = text, result
        if isinstance(result, JianpuSyntaxError):
            # The caller may relabel the token with its global measure number.
            raise JianpuSyntaxError(
                replace(result.token), result.localized, severity=result.severity
            )
        if isinstance(result, ValueError):
            raise ValueError(str(result))
        return result

    def estimate_count(self, text: str) -> int | None:
        if text not in self._counts:
            try:
                score = self.parse_score(text, title=None, state=DocumentState())
                self._counts[text] = sum(
                    measure.repeat_count for measure in score.measures
                )
            except Exception:  # noqa: BLE001 — preserve the malformed-part fallback
                self._counts[text] = None
        return self._counts[text]


def validate_jianpu_document(
    text: str, *, check_measure_durations: bool = False
) -> tuple[list[SyntaxDiagnostic], list[LyricLineSummary], list[SyntaxDiagnostic]]:
    """Validate notation and lyrics together using one request-local parse session."""
    session = _ValidationSession(text.lstrip("\ufeff"))
    diagnostics = _validate_jianpu_text(
        session, check_measure_durations=check_measure_durations
    )
    lyrics, warnings = _validate_jianpu_lyrics(session)
    return diagnostics, lyrics, warnings


def validate_jianpu_text(
    text: str,
    *,
    check_measure_durations: bool = False,
) -> list[SyntaxDiagnostic]:
    """Validate token syntax while preserving strict export parsing."""
    return _validate_jianpu_text(
        _ValidationSession(text.lstrip("\ufeff")),
        check_measure_durations=check_measure_durations,
    )


def _validate_jianpu_text(
    session: _ValidationSession, *, check_measure_durations: bool
) -> list[SyntaxDiagnostic]:
    normalized = session.text
    diagnostics: list[SyntaxDiagnostic] = []
    try:
        _validate_marker_structure(normalized)
        token_lines = _read_validation_tokens(normalized, diagnostics)
        _relabel_measure_numbers(
            token_lines, _measure_number_spans(normalized, token_lines, session=session)
        )
    except JianpuSyntaxError as exc:
        diagnostics.append(exc.diagnostic())
        token_lines = []
    except ValueError as exc:
        diagnostics.append(_document_syntax_diagnostic(normalized, str(exc)))
        token_lines = []
    for token in token_lines:
        try:
            _validate_jianpu_token(token)
        except JianpuSyntaxError as exc:
            diagnostics.append(exc.diagnostic())
            if _is_structural_syntax_error(exc):
                break
    if diagnostics and not check_measure_durations:
        return diagnostics
    mask: _DiagnosticMask | None = None
    duration_text = normalized
    if diagnostics:
        mask = _DiagnosticMask(normalized, token_lines, session.positions)
        for diagnostic in diagnostics:
            mask.add(diagnostic)
        duration_text = mask.text()
    has_markers = _PART_MARKER_START_RE.search(
        normalized
    ) or _PAGE_MARKER_START_RE.search(normalized)
    duration_parts: list[ParsedJianpuPart] = []
    for _attempt in range(100):
        try:
            duration_parts = session.parts(duration_text)
        except JianpuSyntaxError as exc:
            _relabel_part_error_measure(duration_text, exc.token, session=session)
            diagnostic = exc.diagnostic()
        except ValueError as exc:
            diagnostic = _document_syntax_diagnostic(normalized, str(exc))
        except Exception as exc:  # noqa: BLE001 — 兜底，防止内部错误逃逸成 HTTP 500
            if diagnostics:
                return diagnostics
            return [
                _document_syntax_diagnostic(
                    normalized, f"内部解析错误（{type(exc).__name__}）：{exc}"
                )
            ]
        else:
            break

        if not check_measure_durations:
            return [diagnostic]
        if diagnostic.end <= diagnostic.start or any(
            item.id == diagnostic.id for item in diagnostics
        ):
            return diagnostics or [diagnostic]
        diagnostics.append(diagnostic)
        if mask is None:
            mask = _DiagnosticMask(normalized, token_lines, session.positions)
        mask.add(diagnostic)
        masked = mask.text()
        if masked == duration_text:
            return diagnostics
        duration_text = masked
    else:
        return diagnostics

    _assign_measure_number_bases(duration_parts)

    diagnostics.extend(
        _ending_nested_repeat_warnings(session.positions, duration_parts)
    )
    if has_markers:
        try:
            _validate_part_ending_houses(duration_text, duration_parts, token_lines)
        except JianpuSyntaxError as exc:
            diagnostic = exc.diagnostic()
            if not check_measure_durations:
                return [diagnostic]
            if not any(item.id == diagnostic.id for item in diagnostics):
                diagnostics.append(diagnostic)

    if has_markers:
        try:
            _validate_part_measure_counts(duration_text, duration_parts)
        except JianpuSyntaxError as exc:
            diagnostic = exc.diagnostic()
            if not check_measure_durations:
                return [diagnostic]
            if not any(item.id == diagnostic.id for item in diagnostics):
                diagnostics.append(diagnostic)
    if check_measure_durations:
        diagnostics.extend(
            _measure_duration_diagnostics(
                session.positions,
                duration_parts,
                excluded_ranges=[(item.start, item.end) for item in diagnostics],
            )
        )
    return diagnostics


def _read_validation_tokens(
    text: str, diagnostics: list[SyntaxDiagnostic]
) -> list[_Token]:
    if not (_PART_MARKER_RE.search(text) and _LYRIC_BLOCK_START.search(text)):
        return _read_new_syntax(text)[1]

    # Lyrics belong to a single part, including when every part has a lyric block.
    tokens: list[_Token] = []
    for start, end, _ in _part_bounds_from_markers(text):
        try:
            _, part_tokens, _ = _read_new_syntax(
                _strip_page_marker_lines(text[start:end])
            )
        except JianpuSyntaxError as exc:
            error = _remap_part_syntax_error(exc, text, start)
            diagnostics.append(error.diagnostic())
            continue
        start_utf16 = _utf16_length(text[:start])
        line_offset = text.count("\n", 0, start)
        for token in part_tokens:
            token.line += line_offset
            if token.start_utf16 is not None:
                token.start_utf16 += start_utf16
            if token.end_utf16 is not None:
                token.end_utf16 += start_utf16
        tokens.extend(part_tokens)
    return tokens


def validate_jianpu_lyrics(
    text: str,
) -> tuple[list[LyricLineSummary], list[SyntaxDiagnostic]]:
    return _validate_jianpu_lyrics(_ValidationSession(text.lstrip("\ufeff")))


def _validate_jianpu_lyrics(
    session: _ValidationSession,
) -> tuple[list[LyricLineSummary], list[SyntaxDiagnostic]]:
    normalized = session.text
    if not _LYRIC_BLOCK_START.search(normalized):
        return [], []
    try:
        parts = session.parts(normalized)
    except ValueError:
        return [], []

    _assign_measure_number_bases(parts)
    summaries: list[LyricLineSummary] = []
    warnings: list[SyntaxDiagnostic] = []
    for part in parts:
        start = session.positions.codepoint(part.body_start_utf16)
        end = session.positions.codepoint(part.body_end_utf16)
        lines, _ = _extract_lyric_blocks(
            _strip_page_marker_lines(normalized[start:end])
        )
        line_offset = normalized.count("\n", 0, start)
        for line in lines:
            line.source_line += line_offset
            line.source_start += part.body_start_utf16
            line.source_end += part.body_start_utf16
        part_summaries, part_warnings = _part_lyric_diagnostics(part, lines)
        summaries.extend(part_summaries)
        warnings.extend(part_warnings)
    return summaries, warnings


def _part_lyric_diagnostics(
    part: ParsedJianpuPart, lines: list[_LyricLine]
) -> tuple[list[LyricLineSummary], list[SyntaxDiagnostic]]:
    summaries: list[LyricLineSummary] = []
    warnings: list[SyntaxDiagnostic] = []
    for line in lines:
        word_count = sum(len(entries) for entries in line.measures)
        summaries.append(
            LyricLineSummary(
                verse=line.verse,
                words=word_count,
            )
        )
        for measure_index, entries in enumerate(line.measures):
            measure = part.score.measures[measure_index]
            for start, duration, _word in entries:
                if start + duration <= measure.duration:
                    continue
                warnings.append(
                    SyntaxDiagnostic(
                        id=f"lyric-overflow-{part.part_index}-{line.verse}-{measure_index}-{start}",
                        message=msg("diagnostic.lyricOut"),
                        line=line.source_line,
                        column=1,
                        start=line.source_start,
                        end=line.source_end,
                        severity="warning",
                        measure=str(
                            part.measure_number_base + measure.display_number - 1
                        ),
                    )
                )
    return summaries, warnings


def _measure_number_spans(
    text: str,
    tokens: list[_Token] | None = None,
    *,
    session: _ValidationSession,
) -> list[tuple[int, int, int]]:
    """各声部段的 (start_utf16, end_utf16, 连续起始小节号)。

    优先用 `parse_jianpu_parts` 的准确小节数；解析失败时（文档本身有语法错误，
    而这正是最需要正确小节号的场景）退化为按标记分段 + token 小节线估算。
    无标记文档返回空列表，`_relabel_measure_numbers` 会原样保留累计号。
    """
    if not (_PART_MARKER_START_RE.search(text) or _PAGE_MARKER_START_RE.search(text)):
        return []
    bounds = _part_bounds_from_markers(text)
    if not bounds:
        return []
    try:
        parts = session.parts(text)
    except Exception:  # noqa: BLE001 — 与 validate 第 2 轮解析的兜底对齐
        parts = []
    if len(parts) == len(bounds):
        _assign_measure_number_bases(parts)
        return [
            (part.body_start_utf16, part.body_end_utf16, part.measure_number_base)
            for part in parts
        ]
    return _estimate_measure_spans(text, bounds, tokens or [], session=session)


def _part_bounds_from_markers(text: str) -> list[tuple[int, int, bool]]:
    """从标记位置算出各声部的正文区间：代码点 (start, end, 是否本页第一个声部)。

    不依赖解析成功；切分规则与 `parse_jianpu_parts`（含 F2 的 @page 切断与页眉前移）一致。
    """
    page_markers = _find_page_markers(text)
    markers = list(_PART_MARKER_RE.finditer(text))
    bounds: list[tuple[int, int, bool]] = []
    current_page_start = -1
    pending_header_start: int | None = None
    for index, match in enumerate(markers):
        preceding_pages = [pm for pm in page_markers if pm.start < match.start()]
        page_start = preceding_pages[-1].start if preceding_pages else -1
        is_page_first = page_start != current_page_start
        current_page_start = page_start
        start = match.end()
        if text[start : start + 2] == "\r\n":
            start += 2
        elif start < len(text) and text[start] in {"\n", "\r"}:
            start += 1
        if pending_header_start is not None:
            start = min(start, pending_header_start)
            pending_header_start = None
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        next_page_start = next(
            (pm.start for pm in page_markers if start < pm.start < end),
            None,
        )
        if next_page_start is not None:
            end = next_page_start
            header_newline = text.find("\n", next_page_start)
            pending_header_start = (
                len(text) if header_newline < 0 else header_newline + 1
            )
        bounds.append((start, end, is_page_first))
    return bounds


def _estimate_measure_spans(
    text: str,
    bounds: list[tuple[int, int, bool]],
    tokens: list[_Token],
    *,
    session: _ValidationSession,
) -> list[tuple[int, int, int]]:
    """解析失败时估算各声部段的连续起始号。

    整篇 `parse_jianpu_parts` 失败通常只因**某一段**有语法错误，所以这里逐段单独
    `parse_jianpu_score`：好的段能拿到准确的 `sum(repeat_count)`（含反复结构），
    只有真正坏掉的那段才回退到 token 累计号极差。这样坏段之前的页完全准确，
    R7 的偏差被限制在坏段所在的页。与准确路径一样按页取最大值推进。
    """
    measure_by_offset = [
        (token.start_utf16, int(token.measure))
        for token in tokens
        if token.start_utf16 is not None and token.measure
    ]
    spans: list[tuple[int, int, int]] = []
    cursor = 1
    page_counts: list[int] = []
    for start_cp, end_cp, is_page_first in bounds:
        start_utf16 = _utf16_length(text[:start_cp])
        end_utf16 = _utf16_length(text[:end_cp])
        if is_page_first and page_counts:
            cursor += max(page_counts)
            page_counts = []
        segment = _strip_page_marker_lines(text[start_cp:end_cp])
        count = session.estimate_count(segment)
        if count is None:
            inside = [
                value
                for offset, value in measure_by_offset
                if start_utf16 <= offset < end_utf16
            ]
            count = max(inside) - min(inside) + 1 if inside else 0
        spans.append((start_utf16, end_utf16, cursor))
        page_counts.append(count)
    return spans


def _relabel_measure_numbers(
    tokens: list[_Token],
    spans: list[tuple[int, int, int]],
) -> None:
    """把 token 的整篇累计小节号改写为按页连续的显示号（原地修改）。"""
    if not spans:
        return
    for start, end, base in spans:
        inside = [
            token
            for token in tokens
            if token.start_utf16 is not None
            and token.measure
            and start <= token.start_utf16 < end
        ]
        if not inside:
            continue
        first = min(int(token.measure) for token in inside)
        for token in inside:
            token.measure = str(base + int(token.measure) - first)


def _relabel_part_error_measure(
    text: str, token: _Token, *, session: _ValidationSession
) -> None:
    """把第二轮按声部分段解析抛错的段内局部小节号改写为按页连续显示号。

    无标记文档整篇解析，局部号即显示号，直接返回；有标记时用
    `_measure_number_spans` 的分段（解析失败自动退化逐段估算；第二轮按
    文档序抛错，出错段之前的段可解析成功，base 精确）定位 token 所在段。
    """
    if token.start_utf16 is None or not (token.measure or "").isdigit():
        return
    for start, end, base in _measure_number_spans(text, [], session=session):
        if start <= token.start_utf16 < end:
            token.measure = str(base + int(token.measure) - 1)
            return


class _DiagnosticMask:
    """Apply diagnostic masks in discovery order, without rescanning old ranges."""

    def __init__(
        self, text: str, tokens: list[_Token], positions: _TextPositionIndex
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
            raw = token.value
            if (
                raw in {"|", "||", "|:", ":|"}
                or raw in _ENDING_CLOSE_TOKENS
                or _ENDING_OPEN_PATTERN.fullmatch(raw)
                or re.fullmatch(r"\*\d+", raw)
                or _is_key_or_time_token(raw)
                or _is_tempo_token(raw)
            ):
                end = self.positions.codepoint(token.end_utf16)
                self.characters[start:end] = list(self.original[start:end])
            elif body_index is None:
                body_index = start
        if body_index is not None:
            self.characters[body_index] = "0".ljust(
                self.positions.offsets[body_index + 1]
                - self.positions.offsets[body_index]
            )


def _assign_measure_number_bases(
    parts: list[ParsedJianpuPart],
    *,
    initial_measure_number: int = 1,
) -> None:
    """为每个 part 写入整篇文档内的连续起始小节号（F3）。

    规则与渲染路径 `exec/render/actions.py:_render_batch_multi_part`
    及前端 `jianpuPageSections.ts:walkJianpuMeasures` 完全一致：
    按页推进，每页取该页各声部「小节数（含 repeat_count）」的最大值累加，
    页内所有声部共用同一个起始号。
    """
    cursor = initial_measure_number
    for _page_index, group in _iter_page_part_groups(parts):
        span = max(
            (
                sum(measure.repeat_count for measure in part.score.measures)
                for part in group
            ),
            default=0,
        )
        for part in group:
            part.measure_number_base = cursor
        cursor += span


def _measure_duration_diagnostics(
    positions: _TextPositionIndex,
    parts: list[ParsedJianpuPart],
    *,
    excluded_ranges: list[tuple[int, int]] | None = None,
) -> list[SyntaxDiagnostic]:
    diagnostics: list[SyntaxDiagnostic] = []
    excluded_ranges = excluded_ranges or []
    for part in parts:
        measure_scope_start: int | None = None
        for measure_index, measure in enumerate(part.score.measures, start=1):
            previous_end = measure_scope_start
            if measure.source_end_utf16 is not None:
                measure_scope_start = measure.source_end_utf16
            if measure.validation_errors:
                start = measure.source_start_utf16
                end = measure.source_end_utf16
                if start is None or end is None:
                    continue
                scope_start = (
                    previous_end
                    if previous_end is not None
                    else positions.line_start(start)
                )
                if any(
                    scope_start < excluded_end and end > excluded_start
                    for excluded_start, excluded_end in excluded_ranges
                ):
                    continue
                line, column = positions.line_column(start)
                measure_number = (
                    part.measure_number_base
                    + (measure.display_number or measure_index)
                    - 1
                )
                message = measure_duration_message(measure)
                diagnostics.append(
                    SyntaxDiagnostic(
                        id=(
                            "syntax-warning-measure-duration-"
                            f"{part.part_index}-{measure_index}-{start}-{end}"
                        ),
                        message=message,
                        line=line,
                        column=column,
                        start=start,
                        end=end,
                        severity="warning",
                        measure=str(measure_number),
                    )
                )
    return diagnostics


def _ending_nested_repeat_warnings(
    positions: _TextPositionIndex, parts: list[ParsedJianpuPart]
) -> list[SyntaxDiagnostic]:
    """跳房子内嵌套反复的 warning（房子起始小节的 |: 不算嵌套）。

    播放展开对嵌套反复内的房子只能线性处理，提前提示而不是静默跳错。
    """
    warnings: list[SyntaxDiagnostic] = []
    for part in parts:
        measures = part.score.measures
        for span in ending_spans(measures):
            for measure_index in range(span.start + 1, span.stop + 1):
                measure = measures[measure_index]
                if not measure.repeat_start:
                    continue
                start = measure.source_start_utf16
                end = measure.source_end_utf16
                if start is None or end is None:
                    continue
                line, column = positions.line_column(start)
                number = (
                    part.measure_number_base
                    + (measure.display_number or measure_index + 1)
                    - 1
                )
                warnings.append(
                    SyntaxDiagnostic(
                        id=(
                            "syntax-warning-nested-ending-repeat-"
                            f"{part.part_index}-{measure_index}-{start}-{end}"
                        ),
                        message=(msg("diagnostic.nestedRepeat")),
                        line=line,
                        column=column,
                        start=start,
                        end=end,
                        severity="warning",
                        measure=str(number),
                    )
                )
    return warnings


def measure_duration_message(measure: Measure) -> LocalizedMessage:
    actual, target = measure.span_duration, measure.duration
    key = "diagnostic.underfull" if actual < target else "diagnostic.overfull"
    return msg(key, actual=str(actual), target=str(target))


def _iter_page_part_groups(
    parts: list[ParsedJianpuPart],
) -> Iterator[tuple[int, list[ParsedJianpuPart]]]:
    """把连续的 part 按 page_index 分组，产出 (page_index, group)。

    多页文档里每一页的声部都是独立编号的（`parse_jianpu_parts` 对每页每声部
    各产出一个 ParsedJianpuPart，各自从 1 开始），因此任何跨页的比较都没有意义。
    F1（小节数一致性）与 F3（连续小节号）共用这份分组语义。
    """
    index = 0
    while index < len(parts):
        page_index = parts[index].page_index
        end = index
        while end < len(parts) and parts[end].page_index == page_index:
            end += 1
        yield page_index, parts[index:end]
        index = end


def _part_marker_token(text: str, part_index: int) -> _Token:
    """第 `part_index` 个 `@part` 标记对应的 token（parts 与标记同序）。"""
    markers = list(_PART_MARKER_RE.finditer(text))
    if part_index >= len(markers):
        return _Token(value="", line=1, column=1, start_utf16=0, end_utf16=0)
    match = markers[part_index]
    return _marker_token(text, match.start(), match.end())


def _validate_part_ending_houses(
    text: str, parts: list[ParsedJianpuPart], tokens: list[_Token]
) -> None:
    for _page_index, group in _iter_page_part_groups(parts):
        measure_count = max((len(part.score.measures) for part in group), default=0)
        cells = [
            [
                part.score.measures[index] if index < len(part.score.measures) else None
                for part in group
            ]
            for index in range(measure_count)
        ]
        mismatch = find_house_number_mismatch(cells)
        if mismatch is None:
            continue
        anchor_part = next(
            (
                part
                for part in group
                if mismatch < len(part.score.measures)
                and any(
                    getattr(part.score.measures[mismatch], attribute) is not None
                    for attribute in (
                        "ending_start",
                        "ending_stop",
                        "ending_discontinue",
                    )
                )
            ),
            group[0],
        )
        display_measure = anchor_part.measure_number_base + mismatch
        token = next(
            (
                candidate
                for candidate in tokens
                if candidate.start_utf16 is not None
                and anchor_part.body_start_utf16
                <= candidate.start_utf16
                < anchor_part.body_end_utf16
                and candidate.measure == str(display_measure)
                and (
                    _ENDING_OPEN_PATTERN.fullmatch(candidate.value)
                    or candidate.value in _ENDING_CLOSE_TOKENS
                )
            ),
            None,
        ) or _part_marker_token(text, anchor_part.part_index)
        token.measure = str(display_measure)
        raise JianpuSyntaxError(
            token, msg("diagnostic.endingMismatch", measure=display_measure)
        )


def _validate_part_measure_counts(text: str, parts: list[ParsedJianpuPart]) -> None:
    mismatch = find_measure_count_mismatch([part.score for part in parts])
    if mismatch is None:
        return
    page_index, description = mismatch
    anchor_part = next(
        (part for part in parts if part.page_index == page_index),
        parts[0],
    )
    token = _part_marker_token(text, anchor_part.part_index)
    group = [part for part in parts if part.page_index == page_index]
    spans = [
        sum(measure.repeat_count for measure in part.score.measures) for part in group
    ]
    min_span = min(spans, default=0)
    max_span = max(spans, default=0)
    if group and min_span < max_span:
        # 同页各声部共用 base（_assign_measure_number_bases），第一个缺失
        # 小节的显示号 = base + 最短声部的 repeat 加权小节数。数量不同但
        # 占位相同（反复结构）时不存在缺失小节，保持 measure 为空。
        first_missing = group[0].measure_number_base + min_span
        token.measure = str(first_missing)
        shortest = "、".join(
            part.part_name or f"声部{part.part_index + 1}"
            for part, span in zip(group, spans, strict=True)
            if span == min_span
        )
        description = msg(
            description.key + "Missing",
            **description.params,
            part=shortest,
            first=first_missing,
        )
    raise JianpuSyntaxError(token, description)


def _validate_marker_structure(text: str) -> None:
    page_markers = _find_page_markers(text)
    if len(page_markers) != len(list(_PAGE_MARKER_START_RE.finditer(text))):
        offending = _first_invalid_marker_line(
            text, _PAGE_MARKER_RE, _PAGE_MARKER_START_RE
        )
        raise JianpuSyntaxError(
            offending,
            msg("diagnostic.pageFormat"),
        )
    for index, marker in enumerate(page_markers, start=1):
        if marker.number != index:
            raise JianpuSyntaxError(
                _marker_token(text, marker.start, marker.end),
                msg("diagnostic.pageOrder", expected=index, actual=marker.number),
            )
    part_markers = list(_PART_MARKER_RE.finditer(text))
    if len(part_markers) != len(list(_PART_MARKER_START_RE.finditer(text))):
        offending = _first_invalid_marker_line(
            text, _PART_MARKER_RE, _PART_MARKER_START_RE
        )
        raise JianpuSyntaxError(
            offending,
            msg("diagnostic.partFormat"),
        )
    for index, match in enumerate(part_markers, start=1):
        try:
            parsed_name = json.loads(match.group("name"))
        except json.JSONDecodeError as exc:
            raise JianpuSyntaxError(
                _marker_token(text, match.start(), match.end()),
                msg("diagnostic.partJson", index=index),
            ) from exc
        if not isinstance(parsed_name, str):
            raise JianpuSyntaxError(
                _marker_token(text, match.start(), match.end()),
                msg("diagnostic.partName", index=index),
            )


def _first_invalid_marker_line(
    text: str,
    full_re: re.Pattern[str],
    start_re: re.Pattern[str],
) -> _Token:
    full_starts = {match.start() for match in full_re.finditer(text)}
    for match in start_re.finditer(text):
        if match.start() not in full_starts:
            return _marker_token(text, match.start(), match.end())
    return _marker_token(text, 0, 0)


def _document_syntax_diagnostic(text: str, raw_message: str) -> SyntaxDiagnostic:
    match = re.match(r"第 (\d+) 行(?:第 (\d+) 列)?[：:]?(.*)", raw_message)
    line = int(match.group(1)) if match else 1
    column = int(match.group(2)) if match and match.group(2) else 1
    message = match.group(3).strip() if match and match.group(3) else raw_message
    lines = text.splitlines(keepends=True)
    start = _utf16_length("".join(lines[: max(0, line - 1)]))
    content = lines[line - 1].rstrip("\r\n") if 0 < line <= len(lines) else ""
    end = start + _utf16_length(content)
    return SyntaxDiagnostic(
        id=f"syntax-error-{line}-{column}-{start}-{end}",
        message=technical("issue.syntax", message),
        line=line,
        column=column,
        start=start,
        end=end,
    )


def _validate_jianpu_token(token: _Token) -> None:
    raw = token.value
    if raw.startswith("|*"):
        if not multi_rest_count(raw):
            raise _syntax_error(
                token, msg("diagnostic.multiRestCount", limit=MAX_MULTI_REST_MEASURES)
            )
        return
    measure_mark = _measure_level_mark(raw)
    if (
        raw in {"|", "||", "|:", ":|", "&"}
        or re.fullmatch(r"\*\d+", raw)
        or _ENDING_OPEN_PATTERN.fullmatch(raw) is not None
        or raw in _ENDING_CLOSE_TOKENS
        or _key_signature_value(raw) is not None
        or _time_signature_value(raw) is not None
        or (measure_mark is not None and measure_mark[1] is not None)
    ):
        return
    if raw.startswith("{"):
        raise _syntax_error(
            token,
            msg("diagnostic.endingFormat", value=raw),
        )
    if re.fullmatch(r"\d+/\d+", raw):
        raise _syntax_error(token, msg("diagnostic.meter", value=raw))
    if _is_tempo_token(raw):
        _parse_tempo_token(token)
        return
    if measure_mark is not None:
        raise _syntax_error(
            token,
            msg("diagnostic.measureMark", value=raw),
        )
    if raw.startswith("\\"):
        if _match_dynamic_prefix(raw[1:]) is None:
            raise _syntax_error(token, msg("diagnostic.dynamic", value=raw))
        return
    if raw.startswith("^"):
        name = raw[1:]
        if (
            raw in {"^rl", "^re"}
            or _parse_grace_mark(raw, token) is not None
            or mark_for_token(name) is not None
            or _ornament_name(name) is not None
        ):
            return
        inline_marks, event_part = _consume_tuplet_inline_marks(raw)
        if not inline_marks or not event_part:
            raise _syntax_error(token, msg("diagnostic.mark", value=raw))
        event_offset = raw.find(event_part)
        _parse_event_token(
            _Token(
                value=event_part,
                line=token.line,
                column=token.column + event_offset,
                start_utf16=(token.start_utf16 or 0)
                + _utf16_length(raw[:event_offset]),
                end_utf16=token.end_utf16,
                measure=token.measure,
            )
        )
        return
    if _is_tuplet_token(raw):
        _parse_tuplet_token(token)
        return
    if re.match(TUPLET_OPEN_PATTERN, raw):
        raise _syntax_error(token, msg("diagnostic.tupletEnd"))
    _parse_event_token(token)


def _is_structural_syntax_error(error: JianpuSyntaxError) -> bool:
    return (
        error.localized.key.startswith(
            ("diagnostic.tuplet", "diagnostic.chord", "diagnostic.multiRest")
        )
        or error.localized.key == "diagnostic.markChord"
    )


_CONFIG_ONLY_LINE = re.compile(
    r"^(?:1\s*=\s*[A-Ga-g](?:bb|[#b])?"
    r"|\d+\s*/\s*\d+"
    r"|(?:title|tempo|instrument|key|time)\s*=\s*\S.*)$"
)


def _is_config_line(stripped: str) -> bool:
    """配置行不产生小节，允许出现在分谱标记之前 / 分页标记之后（页眉位置）。

    覆盖调号 `1=C`、拍号 `4/4`、以及 `title=` / `tempo=` / `instrument=`
    与已废弃的 `key=` / `time=`。注释行与空行同样视为非正文。
    """
    if not stripped or stripped.startswith("//"):
        return True
    return bool(_CONFIG_ONLY_LINE.match(stripped))


def _header_title(text: str) -> str | None:
    """Return the last title directive in a page header."""
    value: str | None = None
    for raw_line in _strip_page_marker_lines(text).splitlines():
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue
        match = re.match(r"^title\s*=\s*(.*?)\s*$", line, re.IGNORECASE)
        if match and match.group(1):
            value = match.group(1)
    return value


def parse_jianpu_parts(
    text: str,
    *,
    title: str | None = None,
    recover: bool = False,
    recover_playback: bool = False,
    _document_state: DocumentState | None = None,
    _validation_session: _ValidationSession | None = None,
) -> list[ParsedJianpuPart]:
    """Parse a Jianpu document into parts.

    ``recover=True`` is for rendering: a measure-level syntax error no longer
    aborts the whole document. The broken measure is kept as an empty
    placeholder carrying ``Measure.syntax_error`` so the layout and measure
    Document-structure errors in page/part markers still raise. Measure-local
    notation and lyric errors instead keep a marked placeholder so rendering can
    continue without shifting subsequent measures.

    ``recover_playback=True`` silences only erroneous lanes, refusing structural
    errors rather than guessing global playback settings.

    ``_document_state`` is both the initial state and the final-state output for
    callers that parse one page at a time. Inside a full document, each part
    inherits the latest key, meter and tempo from the previous part.
    """
    if _validation_session is not None and (recover or recover_playback):
        raise ValueError("语法检查缓存仅用于严格解析")
    if recover and recover_playback:
        raise ValueError("渲染与试听容错模式不能同时启用")
    document_state = _document_state or DocumentState()
    text = text.lstrip("\ufeff")
    page_markers = _find_page_markers(text)
    page_marker_lines = list(_PAGE_MARKER_START_RE.finditer(text))
    if len(page_markers) != len(page_marker_lines):
        raise JianpuSyntaxError(
            _first_invalid_marker_line(text, _PAGE_MARKER_RE, _PAGE_MARKER_START_RE),
            msg("diagnostic.pageQuotes"),
        )
    for i, page_marker in enumerate(page_markers):
        if page_marker.number != i + 1:
            raise JianpuSyntaxError(
                _marker_token(text, page_marker.start, page_marker.end),
                msg("diagnostic.pageOrder", expected=i + 1, actual=page_marker.number),
            )

    markers = list(_PART_MARKER_RE.finditer(text))
    marker_lines = list(_PART_MARKER_START_RE.finditer(text))
    if len(markers) != len(marker_lines):
        raise JianpuSyntaxError(
            _first_invalid_marker_line(text, _PART_MARKER_RE, _PART_MARKER_START_RE),
            msg("diagnostic.partQuotes"),
        )
    if not markers:
        recovery = (
            _PreviewRecovery(playback=recover_playback)
            if recover or recover_playback
            else None
        )
        score = parse_jianpu_score(
            _strip_page_marker_lines(text),
            title=title,
            _document_state=document_state,
            _recovery=recovery,
        )
        if recovery is not None:
            _attach_recovered_syntax_errors(score, recovery, text, 0)
        if page_markers:
            page = page_markers[0]
            score.page_index = page.number - 1
            score.page_count = len(page_markers)
            score.page_input_file_name = page.input_file_name
        return [
            ParsedJianpuPart(
                score=score,
                part_index=0,
                part_name="",
                body_start_utf16=0,
                body_end_utf16=_utf16_length(text),
                page_index=score.page_index,
                page_input_file_name=score.page_input_file_name,
                playback_muted_lanes=recovery.muted_lanes if recovery else {},
            )
        ]
    prefix = text[: markers[0].start()]
    prefix_without_page_markers = _strip_page_marker_lines(prefix)
    if any(
        not _is_config_line(line.strip())
        for line in prefix_without_page_markers.splitlines()
    ):
        raise JianpuSyntaxError(
            _marker_token(text, markers[0].start(), markers[0].end()),
            msg("diagnostic.beforePart"),
        )

    # F6：用了 @part 的文档里，每一页都必须有自己的 @part，否则该页正文会被
    # 静默并入上一页最后一个声部、page_index 丢失。完全无 @part 的多页文档
    # （单声部）走上面的「整篇一个 score」分支，不受影响。
    for pm_index, page_marker in enumerate(page_markers):
        next_page_start = (
            page_markers[pm_index + 1].start
            if pm_index + 1 < len(page_markers)
            else len(text)
        )
        if not any(page_marker.end <= m.start() < next_page_start for m in markers):
            raise JianpuSyntaxError(
                _marker_token(text, page_marker.start, page_marker.end),
                msg("diagnostic.missingPart", page=page_marker.number),
            )

    parts: list[ParsedJianpuPart] = []
    page_count = len(page_markers) if page_markers else 1
    current_page_start: int = -1
    page_part_index = 0
    resolved_document_title = title
    # F2：上一个声部正文被 @page 截断时，其后的页眉归属下一个声部（起点前移）。
    # 最后一个声部之后的页眉 v1 暂静默丢弃，F6（v2）改为显式报错。
    pending_header_start: int | None = None
    for i, match in enumerate(markers):
        marker_number = int(match.group("number"))
        preceding_pages = [pm for pm in page_markers if pm.start < match.start()]
        page_start = preceding_pages[-1].start if preceding_pages else -1
        if page_start != current_page_start:
            current_page_start = page_start
            page_part_index = 0
        page_part_index += 1
        if marker_number != page_part_index:
            raise JianpuSyntaxError(
                _marker_token(text, match.start(), match.end()),
                msg(
                    "diagnostic.partOrder",
                    expected=page_part_index,
                    actual=marker_number,
                ),
            )
        try:
            part_name = json.loads(match.group("name"))
        except json.JSONDecodeError as exc:
            raise JianpuSyntaxError(
                _marker_token(text, match.start(), match.end()),
                msg("diagnostic.partJson", index=i + 1),
            ) from exc
        if not isinstance(part_name, str):
            raise JianpuSyntaxError(
                _marker_token(text, match.start(), match.end()),
                msg("diagnostic.partName", index=i + 1),
            )
        start = match.end()
        if text[start : start + 2] == "\r\n":
            start += 2
        elif start < len(text) and text[start] in {"\n", "\r"}:
            start += 1
        page_header_title: str | None = None
        if page_part_index == 1 and resolved_document_title is None:
            page_header_start = preceding_pages[-1].end if preceding_pages else 0
            page_header_title = _header_title(text[page_header_start : match.start()])
            if page_header_title:
                resolved_document_title = page_header_title
        # F2：声部正文不得越过下一个 @page 标记——页眉（写在 @page 之后、
        # 本页第一个 @part 之前的调号/拍号等）归属下一页的第一个声部。
        # 实现方式是把下一声部的正文起点前移到页眉起点，而非拼接字符串，
        # 这样 UTF-16 偏移与行号靠 _strip_page_marker_lines 的等长替换自动对齐。
        if pending_header_start is not None:
            start = min(start, pending_header_start)
            pending_header_start = None
        end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        next_page_start = next(
            (pm.start for pm in page_markers if start < pm.start < end),
            None,
        )
        if next_page_start is not None:
            end = next_page_start
            header_start = next_page_start
            header_newline = text.find("\n", header_start)
            pending_header_start = (
                len(text) if header_newline < 0 else header_newline + 1
            )
        part_text = text[start:end]
        part_text_without_page_markers = _strip_page_marker_lines(part_text)
        recovery = (
            _PreviewRecovery(playback=recover_playback)
            if recover or recover_playback
            else None
        )
        page_index = preceding_pages[-1].number - 1 if preceding_pages else 0
        page_input_file_name = (
            preceding_pages[-1].input_file_name if preceding_pages else ""
        )
        try:
            if _validation_session is not None:
                score = _validation_session.parse_score(
                    part_text_without_page_markers,
                    title=resolved_document_title,
                    state=document_state,
                    close_open_ending=page_index >= page_count - 1,
                )
            else:
                score = parse_jianpu_score(
                    part_text_without_page_markers,
                    title=resolved_document_title,
                    _document_state=document_state,
                    _recovery=recovery,
                    # 页边不是曲终：房子/反复可以续到下一页，留给
                    # _stitch_cross_page_endings 把同号重开的房子折回一栋。
                    _close_open_ending=page_index >= page_count - 1,
                )
        except JianpuSyntaxError as exc:
            raise _remap_part_syntax_error(exc, text, start) from exc
        if recovery is not None:
            _attach_recovered_syntax_errors(score, recovery, text, start)
        if score.title and resolved_document_title is None:
            resolved_document_title = score.title
        base_utf16 = _utf16_length(text[:start])
        for measure in score.measures:
            if measure.source_start_utf16 is not None:
                measure.source_start_utf16 += base_utf16
            if measure.source_end_utf16 is not None:
                measure.source_end_utf16 += base_utf16
        score.part_index = len(parts)
        score.part_name, score.part_staff = split_staff_name(part_name)
        score.page_index = page_index
        score.page_input_file_name = page_input_file_name
        parts.append(
            ParsedJianpuPart(
                score=score,
                part_index=score.part_index,
                part_name=part_name,
                body_start_utf16=_utf16_length(text[:start]),
                body_end_utf16=_utf16_length(text[:end]),
                page_index=page_index,
                page_input_file_name=page_input_file_name,
                playback_muted_lanes=recovery.muted_lanes if recovery else {},
            )
        )

    _stitch_cross_page_endings(parts)
    _validate_multi_rest_parts(text, parts, recover=recover)
    if recover_playback:
        _assign_measure_number_bases(parts)
        _validate_part_measure_counts(text, parts)
    part_count = len(parts)
    for part in parts:
        part.score.part_count = part_count
        part.score.page_count = page_count
    return parts


def _validate_multi_rest_parts(
    text: str, parts: list[ParsedJianpuPart], *, recover: bool
) -> None:
    by_page: dict[int, list[ParsedJianpuPart]] = {}
    for part in parts:
        by_page.setdefault(part.page_index, []).append(part)
    for page in by_page.values():
        ranges = {
            (index, measure.multi_rest_count)
            for part in page
            for index, measure in enumerate(part.score.measures)
            if measure.multi_rest_count > 1
        }
        for index, count in sorted(ranges):
            heads = [
                part.score.measures[index] if index < len(part.score.measures) else None
                for part in page
            ]
            first = heads[0]
            if first is not None and all(
                head is not None
                and head.multi_rest_count == count
                and head.duration == first.duration
                for head in heads
            ):
                continue
            if recover:
                for head in heads:
                    if head is not None:
                        head.multi_rest_count = 1
                continue
            part = next(
                part
                for part, head in zip(page, heads, strict=True)
                if head is not None and head.multi_rest_count == count
            )
            token = _part_marker_token(text, part.part_index)
            token.measure = str(index + part.measure_number_base)
            raise JianpuSyntaxError(token, msg("diagnostic.multiRestParts"))


def _stitch_cross_page_endings(parts: list[ParsedJianpuPart]) -> None:
    """把跨页续接的跳房子折回一栋。

    文本是逐页写的：房子跨页时，下一页开头必须再写一次 ``{N.}``，否则
    只看单页无法知道括号还在继续。解析因此把同一栋房子拆成两栋（谱面画
    两个 "1."，播放也可能重复）。这里按页内声部次序串起相邻页：上一页
    末小节还开着同号房子时，清掉下一页首小节的开房子标记，让跨度自然
    延伸到下一页的闭合点。

    解析多页文本时，页尾只有明确的闭合边界才会结束当前房子。
    """
    page_slots: dict[int, int] = {}
    chains: dict[int, list[ParsedJianpuPart]] = {}
    for part in parts:
        slot = page_slots.get(part.page_index, 0)
        page_slots[part.page_index] = slot + 1
        chains.setdefault(slot, []).append(part)
    for chain in chains.values():
        open_number: str | None = None
        previous_page = -2
        for part in chain:
            measures = part.score.measures
            if (
                open_number is not None
                and part.page_index == previous_page + 1
                and measures
                and measures[0].ending_start == open_number
            ):
                measures[0].ending_start = None
            else:
                open_number = None
            for measure in measures:
                open_number = (
                    measure.ending_start or measure.ending_resume or open_number
                )
                if (
                    measure.ending_stop is not None
                    or measure.ending_discontinue is not None
                ):
                    open_number = None
            previous_page = part.page_index


def _utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _remap_part_syntax_error(
    error: JianpuSyntaxError,
    text: str,
    part_start: int,
) -> JianpuSyntaxError:
    """Re-anchor a part-body syntax error to document coordinates.

    ``_strip_page_marker_lines`` blanks markers in place, so code-point and
    UTF-16 offsets inside the part body align one-to-one with ``text`` from
    ``part_start`` onward.
    """
    token = error.token
    base_utf16 = _utf16_length(text[:part_start])
    return JianpuSyntaxError(
        _Token(
            value=token.value,
            line=text.count("\n", 0, part_start) + token.line,
            column=token.column,
            start_utf16=(
                base_utf16 + token.start_utf16
                if token.start_utf16 is not None
                else None
            ),
            end_utf16=(
                base_utf16 + token.end_utf16 if token.end_utf16 is not None else None
            ),
            measure=token.measure,
        ),
        error.localized,
    )


def _attach_recovered_syntax_errors(
    score: JianpuScore,
    recovery: _PreviewRecovery,
    text: str,
    part_start: int,
) -> None:
    """Attach measure-local recovery errors to their placeholder measures.

    ``_parse_score_tokens`` records one error per source measure index and
    flushes an empty placeholder at that index, so the measure count and
    numbering stay intact. End-of-input errors (a pending slide/trill with no
    target note) may point one past the last measure; clamp those onto the
    final measure instead of adding a phantom bar.
    """
    messages: dict[int, list[str]] = {}
    if not score.measures:
        return
    for index, error in sorted(recovery.errors.items()):
        target = min(max(index, 0), len(score.measures) - 1)
        messages.setdefault(target, []).append(
            _remap_part_syntax_error(error, text, part_start).detail
        )
    for index, details in messages.items():
        measure = score.measures[index]
        existing = [measure.syntax_error] if measure.syntax_error else []
        measure.syntax_error = "；".join([*existing, *details])
    if recovery.playback:
        for index, lanes in recovery.muted_lanes.items():
            if index >= len(score.measures):
                raise recovery.errors[index]
            measure = score.measures[index]
            for lane in lanes:
                voice = str(lane)
                events = [e for e in measure.events if (e.voice or "1") == voice]
                if (
                    len(events) == 1
                    and events[0].generated
                    and events[0].kind == "rest"
                ):
                    continue
                duration = max(measure.duration, measure.span_duration)
                measure.events = [
                    e for e in measure.events if (e.voice or "1") != voice
                ]
                measure.events.append(
                    Event(
                        kind="rest",
                        duration=duration,
                        start=Fraction(0),
                        voice=events[0].voice if events else voice,
                        generated=True,
                        hidden=True,
                    )
                )
            measure.validation_errors.clear()
            _normalize_parsed_measure(measure)


@dataclass(slots=True)
class _PreviewRecovery:
    """Per-request recovery; strict parsing never creates this state."""

    playback: bool = False
    muted_lanes: dict[int, set[int]] = field(default_factory=dict)
    errors: dict[int, JianpuSyntaxError] = field(default_factory=dict)
    lexical_errors: dict[int, JianpuSyntaxError] = field(default_factory=dict)
    context_warnings: dict[str, SyntaxDiagnostic] = field(default_factory=dict)
    warnings: dict[int, list[SyntaxDiagnostic]] = field(default_factory=dict)
    profiles: dict[int, InstrumentProfile] = field(default_factory=dict)
    initial_measure_number: int = 1

    def setting_valid(self, name: str) -> None:
        self.context_warnings.pop(name, None)

    def failed(
        self, index: int, error: JianpuSyntaxError, *, local: bool = False
    ) -> None:
        if (
            self.playback
            and not local
            and (
                _playback_structure_token(error.token.value)
                or error.localized.key.startswith(
                    (
                        "diagnostic.laneOverflow",
                        "diagnostic.ending",
                        "diagnostic.multiRestEnd",
                        "diagnostic.multiRestRepeat",
                    )
                )
            )
        ):
            raise error
        self.errors.setdefault(index, error)
        raw = error.token.value.strip()
        setting = None
        if raw.startswith("1=") or re.match(r"^1\s*=", raw):
            setting = "key"
        elif re.fullmatch(r"\d+/\d+", raw):
            setting = "meter"
        elif raw.startswith("tempo"):
            setting = "tempo"
        elif raw.startswith("instrument"):
            setting = "instrument"
        if setting:
            diagnostic = error.diagnostic()
            self.context_warnings[setting] = diagnostic.model_copy(
                update={
                    "id": "live-context-" + diagnostic.id,
                    "severity": "warning",
                    "description": msg("diagnostic.context." + setting),
                }
            )


def _playback_structure_token(raw: str) -> bool:
    """Tokens whose corruption could change the subsequent playback timeline."""
    return bool(
        raw.startswith(
            ("{", "}", "*", ":", "tempo", "instrument", "1=", "key=", "time=", "/L:")
        )
        or re.match(r"^1\s*=", raw)
        or re.fullmatch(r"[^\s$]*/[^\s$]*", raw)
        or raw in {"&", "="}
    )


def _playback_token_duration(token: _Token) -> Fraction | None:
    """Recover an explicitly known duration without trying to repair the pitch."""
    raw = token.value
    group = TUPLET_TOKEN.fullmatch(raw)
    if group is not None:
        length = group["length"]
        try:
            duration = DURATION_PREFIXES.get(length) or Fraction(length or "1")
        except (ValueError, ZeroDivisionError):
            return None
        return duration if duration > 0 else None
    if _measure_level_mark(raw) is not None or _tuplet_standalone_mark(raw) is not None:
        return Fraction(0)
    try:
        event = _parse_event_token(token)
    except JianpuSyntaxError:
        # A wrong scale degree 8/9 still has an unambiguous rhythmic affix.
        # Only accept if the rest of the token parses as a normal event.
        if "$" in raw or not re.search(r"[89]", raw):
            return None
        try:
            event = _parse_event_token(replace(token, value=re.sub(r"[89]", "1", raw)))
        except JianpuSyntaxError:
            return None
    # w0 defines the entire bar, not an additive rhythmic duration. If it
    # occurs alongside an error we cannot infer the intended longer span.
    return None if event.measure_rest else event.duration


def parse_jianpu_score(
    text: str,
    *,
    title: str | None = None,
    _document_state: DocumentState | None = None,
    _recovery: _PreviewRecovery | None = None,
    _close_open_ending: bool = True,
) -> JianpuScore:
    normalized = text.lstrip("\ufeff")
    options, token_lines, lyrics = _read_new_syntax(normalized, recovery=_recovery)
    document_state = _document_state or DocumentState()
    initial_key = options.key if options.key_explicit else document_state.key
    initial_beats = options.beats if options.meter_explicit else document_state.beats
    initial_beat_type = (
        options.beat_type if options.meter_explicit else document_state.beat_type
    )
    return _parse_score_tokens(
        options,
        token_lines,
        lyrics,
        title=title,
        initial_tempo=document_state.tempo,
        initial_key=initial_key,
        initial_beats=initial_beats,
        initial_beat_type=initial_beat_type,
        recovery=_recovery,
        close_open_ending=_close_open_ending,
        document_state=document_state,
    )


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
                msg("diagnostic.oldLyrics"),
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
            msg("diagnostic.lyricLine"),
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
            msg("diagnostic.lyricDuplicate"),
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
            msg("diagnostic.lyricEnd"),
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
            msg("diagnostic.lyricTail"),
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
            msg("diagnostic.lyricBlock"),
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
            msg("diagnostic.lyricSlash"),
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
            msg("diagnostic.lyricEmpty"),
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
                msg("diagnostic.lyricLanes"),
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
                            msg("diagnostic.lyricFraction"),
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
                            msg("diagnostic.lyricPrefix", prefix=prefix),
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
                        msg("diagnostic.lyricBraces"),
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
                        msg("diagnostic.missingLyric"),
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


def _parse_score_tokens(
    options: JianpuOptions,
    token_lines: list[_Token],
    lyrics: list[_LyricLine],
    *,
    title: str | None = None,
    initial_tempo: int = DEFAULT_TEMPO,
    initial_key: str | None = None,
    initial_beats: int | None = None,
    initial_beat_type: int | None = None,
    recovery: _PreviewRecovery | None = None,
    close_open_ending: bool = True,
    document_state: DocumentState | None = None,
) -> JianpuScore:
    if title is not None and options.title is None:
        options.title = title
    initial_key = options.key if initial_key is None else initial_key
    initial_beats = options.beats if initial_beats is None else initial_beats
    initial_beat_type = (
        options.beat_type if initial_beat_type is None else initial_beat_type
    )
    score = JianpuScore(
        title=options.title,
        target_key=initial_key,
        source_key=initial_key,
        beats=initial_beats,
        beat_type=initial_beat_type,
        tempo=options.tempo,
        instrument_profile=options.instrument_profile,
    )

    current_events: list[Event] = []
    current_blocks: list[TextBlock] = []
    cursor = Fraction(0, 1)
    pending_dynamic: str | None = None
    pending_articulations: list[str] = []
    pending_ornaments: list[str] = []
    pending_technical: list[str] = []
    pending_grace: dict[GracePosition, list[JianpuPitch]] = {}
    pending_grace_token: _Token | None = None
    pending_trill_start = False
    pending_trill_stop = False
    pending_trill_token: _Token | None = None
    pending_slide = False
    measure_articulations: list[str] = []
    measure_ornaments: list[str] = []
    pending_repeat_count: int = 1
    repeat_applied_backward = False
    measure_number = 1
    next_repeat_start = False
    # 跳房子：pending_ending_start 复刻 next_repeat_start 的生命周期
    # （空小节吞并/backward *N 早退路径不清空，真正产出小节后才复位）；
    # open_ending 是当前开着（未闭合）的房子编号；used_ending_numbers 在
    # |:、|| 与 {.} 处清空，用于同一反复组内的编号重复诊断。
    pending_ending_start: str | None = None
    pending_ending_token: _Token | None = None
    open_ending: str | None = None
    used_ending_numbers: set[str] = set()
    auto_closed_ending_index: int | None = None
    # 嵌套反复 warning 挂到 |: 引入的小节上；flush_measure 在小节落位时写入
    # （warnings 字典在小节追加时被覆盖，提前写入会被清空）。
    pending_nested_repeat_token: _Token | None = None
    current_key = initial_key
    current_beats = initial_beats
    current_beat_type = initial_beat_type
    current_tempo = options.tempo or initial_tempo
    tempo_explicit = options.tempo is not None
    pending_slide_token: _Token | None = None
    skip_empty_bar_after_repeat_end = False
    measure_source_start_utf16: int | None = None
    # 声线（& 分隔）：cursor 始终跟踪当前声线；跨小节的连音线/连线/滑音
    # 状态按声线隔离，避免 lane 1 末尾的 tie 错误地连到 lane 2 开头。
    current_lane = 1
    current_event_lanes: list[int] = []
    events_in_current_lane = 0
    open_slur_by_lane: dict[int, bool] = {}
    open_tie_by_lane: dict[int, bool] = {}
    last_pitched_by_lane: dict[int, Event] = {}
    # 诊断定位：小节首个 token（超拍等小节级错误指向小节开头而非小节线），
    # 以及每条声线的引入 & token（空声线错误的定位点）。
    measure_first_token: _Token | None = None
    lane_separator_tokens: dict[int, _Token] = {}

    discarding = False
    discarded_duration: Fraction | None = None
    playback_disconnected_lanes: set[int] = set()
    connections_uncertain = False
    slide_undo: list[tuple[Event, bool, SlideDirection | None]] = []

    def flush_measure(
        *,
        preserve_empty: bool = False,
        boundary_token: _Token | None = None,
    ) -> None:
        nonlocal \
            current_events, \
            current_blocks, \
            cursor, \
            measure_number, \
            next_repeat_start, \
            pending_ending_start, \
            pending_ending_token, \
            pending_nested_repeat_token, \
            open_ending, \
            measure_articulations, \
            measure_ornaments, \
            pending_repeat_count, \
            repeat_applied_backward, \
            measure_source_start_utf16, \
            current_lane, \
            current_event_lanes, \
            events_in_current_lane, \
            measure_first_token, \
            lane_separator_tokens

        def reset_lane_state() -> None:
            nonlocal current_lane, current_event_lanes, events_in_current_lane
            nonlocal measure_first_token, lane_separator_tokens
            current_lane = 1
            current_event_lanes = []
            events_in_current_lane = 0
            measure_first_token = None
            lane_separator_tokens = {}

        def lane_error_token(lane: int, fallback: _Token | None) -> _Token | None:
            """小节级声线错误的定位 token：行列指向小节开头，范围覆盖整小节
            （这样 validate 的 mask 重试会遮蔽整个出错小节，不会因只遮蔽
            小节线而把内容并入下一行小节、级联出重复的错位诊断）。
            """
            base = measure_first_token or fallback
            if base is None:
                return None
            end_utf16 = (
                fallback.end_utf16
                if fallback is not None and fallback.end_utf16 is not None
                else base.end_utf16
            )
            return _Token(
                value=base.value,
                line=base.line,
                column=base.column,
                start_utf16=measure_source_start_utf16,
                end_utf16=end_utf16,
                measure=fallback.measure if fallback is not None else base.measure,
            )

        if current_lane > 1 and events_in_current_lane == 0:
            separator = lane_separator_tokens.get(current_lane)
            raise _contextual_syntax_error(
                separator or boundary_token,
                msg("diagnostic.emptyLane", lane=current_lane),
            )
        if not current_events and not current_blocks:
            reset_lane_state()
            if repeat_applied_backward:
                repeat_applied_backward = False
                measure_articulations = []
                measure_ornaments = []
                measure_source_start_utf16 = None
                return
            if preserve_empty:
                current_events = [
                    Event(
                        kind="rest",
                        duration=Fraction(current_beats * 4, current_beat_type),
                        start=Fraction(0, 1),
                        generated=True,
                        hidden=True,
                        measure_rest=True,
                    )
                ]
                current_event_lanes = [1]
                if measure_source_start_utf16 is None and boundary_token is not None:
                    measure_source_start_utf16 = boundary_token.start_utf16
            else:
                measure_articulations = []
                measure_ornaments = []
                measure_source_start_utf16 = None
                return
        # 全小节休止的时值由当前拍号决定。每条声线可以各自拥有一个
        # 全小节休止符，但它不能与同一声线的其他内容混排。
        for lane in range(1, current_lane + 1):
            indexes = [
                index
                for index, event_lane in enumerate(current_event_lanes)
                if event_lane == lane
            ]
            rests = [
                current_events[index]
                for index in indexes
                if current_events[index].measure_rest
            ]
            if not rests:
                continue
            if len(indexes) != 1:
                error = _contextual_syntax_error(
                    lane_error_token(lane, boundary_token),
                    msg("diagnostic.restAlone"),
                )
                if recovery is None or not recovery.playback:
                    raise error
                recovery.failed(len(score.measures), error, local=True)
                mute_playback_lane(lane)
                continue
            rests[0].start = Fraction(0, 1)
            rests[0].duration = Fraction(current_beats * 4, current_beat_type)

        # 多声线小节：为所有事件打上 voice 标签（声线序号），
        # 并严格校验每条声线不超出小节时值（对齐是 & 语法的前提）。
        if current_lane > 1:
            for event, lane in zip(current_events, current_event_lanes, strict=True):
                event.voice = str(lane)
            target = Fraction(current_beats * 4, current_beat_type)
            lane_ends: dict[int, Fraction] = {}
            for event, lane in zip(current_events, current_event_lanes, strict=True):
                end = (event.start or Fraction(0, 1)) + event.duration
                if end > lane_ends.get(lane, Fraction(0, 1)):
                    lane_ends[lane] = end
            for lane, end in sorted(lane_ends.items()):
                if end > target:
                    raise _contextual_syntax_error(
                        lane_error_token(lane, boundary_token),
                        msg(
                            "diagnostic.laneOverflow",
                            lane=lane,
                            actual=str(end),
                            target=str(target),
                        ),
                    )
        source_end_utf16 = (
            boundary_token.end_utf16
            if boundary_token is not None
            else max(
                (
                    event.source_end_utf16
                    for event in current_events
                    if event.source_end_utf16 is not None
                ),
                default=measure_source_start_utf16,
            )
        )
        measure = Measure(
            source_number=str(measure_number),
            duration=Fraction(current_beats * 4, current_beat_type),
            events=current_events,
            text_blocks=current_blocks,
            beats_per_measure=current_beats,
            beat_type=current_beat_type,
            tempo=current_tempo,
            source_key=current_key,
            target_key=current_key,
            repeat_start=next_repeat_start,
            repeat_count=pending_repeat_count,
            ending_start=pending_ending_start,
            source_start_utf16=measure_source_start_utf16,
            source_end_utf16=source_end_utf16,
        )
        _normalize_parsed_measure(measure)
        if recovery is not None:
            recovery.profiles[len(score.measures)] = options.instrument_profile
            recovery.warnings[len(score.measures)] = list(
                recovery.context_warnings.values()
            )
            if pending_nested_repeat_token is not None:
                warning_token = pending_nested_repeat_token
                recovery.warnings[len(score.measures)].append(
                    SyntaxDiagnostic(
                        id=(
                            f"syntax-warning-{warning_token.line}"
                            f"-{warning_token.column}"
                            f"-{warning_token.start_utf16}"
                            f"-{warning_token.end_utf16}"
                        ),
                        message=(msg("diagnostic.nestedRepeat")),
                        line=warning_token.line,
                        column=warning_token.column,
                        start=warning_token.start_utf16 or 0,
                        end=warning_token.end_utf16 or warning_token.start_utf16 or 0,
                        severity="warning",
                        measure=warning_token.measure,
                    )
                )
        score.measures.append(measure)
        slide_undo.clear()
        current_events = []
        current_blocks = []
        cursor = Fraction(0, 1)
        measure_number += 1
        next_repeat_start = False
        if pending_ending_start is not None:
            open_ending = pending_ending_start
        pending_ending_start = None
        pending_ending_token = None
        pending_nested_repeat_token = None
        measure_articulations = []
        measure_ornaments = []
        pending_repeat_count = 1
        measure_source_start_utf16 = None
        reset_lane_state()

    def append_event(event: Event, raw: str, token: _Token | None = None) -> None:
        nonlocal \
            cursor, \
            pending_dynamic, \
            pending_articulations, \
            pending_ornaments, \
            pending_technical, \
            pending_grace_token, \
            pending_trill_start, \
            pending_trill_stop, \
            pending_trill_token, \
            pending_slide, \
            pending_slide_token, \
            repeat_applied_backward, \
            measure_source_start_utf16, \
            events_in_current_lane, \
            measure_first_token
        event.trill_start = event.trill_start or pending_trill_start
        event.trill_stop = event.trill_stop or pending_trill_stop
        if pending_trill_start:
            event.ornaments = _unique_marks(list(event.ornaments), ["trill-mark"])
        pending_trill_start = False
        pending_trill_stop = False
        pending_trill_token = None
        if pending_grace:
            if event.kind != "note":
                raise _contextual_syntax_error(
                    pending_grace_token, msg("diagnostic.graceRest")
                )
            for position, target in (
                ("before", event.grace_before),
                ("after", event.grace_after),
            ):
                if position in pending_grace:
                    if target:
                        raise _contextual_syntax_error(
                            pending_grace_token, msg("diagnostic.graceDuplicate")
                        )
                    target.extend(pending_grace[position])
        pending_grace.clear()
        pending_grace_token = None
        event.source_token = raw
        if token is not None:
            event.source_start_utf16 = token.start_utf16
            event.source_end_utf16 = token.end_utf16
        event.start = cursor
        if pending_dynamic and event.dynamic is None:
            event.dynamic = pending_dynamic
            pending_dynamic = None
        event_articulations = list(
            event.articulations or ([event.articulation] if event.articulation else [])
        )
        event_ornaments = list(event.ornaments)
        event_technical = list(event.technical)
        if event.kind == "note":
            event_articulations = _unique_marks(
                event_articulations, measure_articulations, pending_articulations
            )
            event_ornaments = _unique_marks(
                event_ornaments, measure_ornaments, pending_ornaments
            )
            event_technical = _unique_marks(event_technical, pending_technical)
        else:
            event_articulations = _unique_marks(
                event_articulations, pending_articulations
            )
            event_ornaments = _unique_marks(event_ornaments, pending_ornaments)
            event_technical = _unique_marks(event_technical, pending_technical)
        if event_articulations:
            event.articulations = event_articulations
            event.articulation = event_articulations[0]
        if event_ornaments:
            event.ornaments = event_ornaments
        if event_technical:
            event.technical = event_technical
        pending_articulations = []
        pending_ornaments = []
        pending_technical = []
        if pending_slide:
            event.slide_stop = True
            pending_slide = False
            pending_slide_token = None
        if event.slide_stop and event.kind != "note":
            raise _contextual_syntax_error(token, msg("diagnostic.slideRest"))
        if (
            event.slide_stop
            and current_lane in playback_disconnected_lanes
            and current_lane not in last_pitched_by_lane
        ):
            event.slide_stop = False
        if event.slide_stop:
            lane_last_pitched = last_pitched_by_lane.get(current_lane)
            if lane_last_pitched is None:
                raise _contextual_syntax_error(token, msg("diagnostic.slideStart"))
            if recovery is not None:
                slide_undo.append(
                    (
                        lane_last_pitched,
                        lane_last_pitched.slide_start,
                        lane_last_pitched.slide_direction,
                    )
                )
            lane_last_pitched.slide_start = True
            _set_slide_direction(
                lane_last_pitched,
                event,
                instrument_profile=options.instrument_profile,
                token=token,
            )
        if connections_uncertain:
            if (
                event.slur_stop
                and not event.slur_start
                and not open_slur_by_lane.get(current_lane)
            ):
                raise _contextual_syntax_error(token, msg("diagnostic.slurStart"))
            if (
                event.tie_stop
                and not event.tie_start
                and not open_tie_by_lane.get(current_lane)
            ):
                raise _contextual_syntax_error(token, msg("diagnostic.tieStart"))
        if event.slur_start:
            open_slur_by_lane[current_lane] = True
        if event.slur_stop and open_slur_by_lane.get(current_lane):
            open_slur_by_lane[current_lane] = False
        # Propagate tie across measures: if a previous note had tie_start,
        # the next note automatically receives tie_stop even without explicit ~
        # （按声线隔离：lane 1 末尾的 tie 只连到下一小节的 lane 1）
        if open_tie_by_lane.get(current_lane) and not event.tie_stop:
            event.tie_stop = True
        if event.tie_start:
            open_tie_by_lane[current_lane] = True
        elif event.tie_stop:
            open_tie_by_lane[current_lane] = False
        for pitch in event.pitches:
            if pitch.accidental_text in {"n", "♮"}:
                _step, key_alter, _octave = jianpu_pitch_to_written(
                    pitch.degree,
                    Fraction(0, 1),
                    pitch.octave,
                    current_key,
                )
                pitch.accidental = -key_alter
        normalize_event_marks(event)
        _validate_instrument_mark_target(event, options.instrument_profile, token=token)
        if measure_source_start_utf16 is None and token is not None:
            measure_source_start_utf16 = token.start_utf16
            measure_first_token = token
        repeat_applied_backward = False
        current_events.append(event)
        current_event_lanes.append(current_lane)
        events_in_current_lane += 1
        cursor += event.duration
        if event.kind == "note":
            last_pitched_by_lane[current_lane] = event
            playback_disconnected_lanes.discard(current_lane)

    def remember_measure_token(token: _Token) -> None:
        nonlocal measure_source_start_utf16, measure_first_token
        if measure_source_start_utf16 is None:
            measure_source_start_utf16 = token.start_utf16
            measure_first_token = token

    def recover_measure(boundary: _Token | None) -> None:
        nonlocal current_events, current_blocks, current_lane, events_in_current_lane
        nonlocal cursor, pending_dynamic, pending_slide, pending_slide_token, discarding
        nonlocal pending_grace_token
        nonlocal pending_trill_start, pending_trill_stop, pending_trill_token
        nonlocal repeat_applied_backward, connections_uncertain
        connections_uncertain = True
        for event, slide_start, direction in slide_undo:
            event.slide_start = slide_start
            event.slide_direction = direction
        slide_undo.clear()
        current_events = []
        current_blocks = []
        current_lane = 1
        events_in_current_lane = 0
        cursor = Fraction(0)
        pending_dynamic = None
        pending_articulations.clear()
        pending_ornaments.clear()
        pending_technical.clear()
        pending_grace.clear()
        pending_grace_token = None
        pending_trill_start = False
        pending_trill_stop = False
        pending_trill_token = None
        pending_slide = False
        pending_slide_token = None
        open_slur_by_lane.clear()
        open_tie_by_lane.clear()
        last_pitched_by_lane.clear()
        repeat_applied_backward = False
        flush_measure(preserve_empty=True, boundary_token=boundary)
        discarding = False

    def mute_playback_lane(lane: int, *, known_duration: bool = False) -> None:
        nonlocal current_events, current_event_lanes, cursor, events_in_current_lane
        nonlocal pending_dynamic, pending_slide, pending_slide_token
        nonlocal pending_grace_token
        nonlocal pending_trill_start, pending_trill_stop, pending_trill_token
        assert recovery is not None
        recovery.muted_lanes.setdefault(len(score.measures), set()).add(lane)
        # Before flush_measure, w0 still carries its lexical duration (four
        # quarters), which may not match the current meter.
        if any(
            event.measure_rest and number == lane
            for event, number in zip(current_events, current_event_lanes, strict=True)
        ):
            known_duration = False
        kept = [
            (event, number)
            for event, number in zip(current_events, current_event_lanes, strict=True)
            if number != lane
        ]
        current_events = [event for event, _ in kept]
        current_event_lanes = [number for _, number in kept]
        duration = Fraction(current_beats * 4, current_beat_type)
        if known_duration:
            duration = max(duration, cursor)
        rest = Event(
            kind="rest",
            duration=duration,
            start=Fraction(0),
            generated=True,
            hidden=True,
            measure_rest=not known_duration,
        )
        current_events.append(rest)
        current_event_lanes.append(lane)
        open_slur_by_lane.pop(lane, None)
        open_tie_by_lane.pop(lane, None)
        last_pitched_by_lane.pop(lane, None)
        playback_disconnected_lanes.add(lane)
        if lane == current_lane:
            cursor = rest.duration
            events_in_current_lane = 1
            pending_dynamic = None
            pending_articulations.clear()
            pending_ornaments.clear()
            pending_technical.clear()
            pending_grace.clear()
            pending_grace_token = None
            pending_trill_start = pending_trill_stop = False
            pending_trill_token = None
            pending_slide = False
            pending_slide_token = None

    def finish_playback_lane() -> None:
        # The fallback rest already occupies the meter. Preserve a longer span
        # only when every rhythmic token in the discarded lane was determinate.
        if discarded_duration is None:
            return
        target = Fraction(current_beats * 4, current_beat_type)
        if discarded_duration > target:
            rest = current_events[-1]
            rest.measure_rest = False
            rest.duration = discarded_duration

    last_multi_rest_end = 0
    for token_index, token in enumerate(token_lines):
        raw = token.value
        boundary = raw in {"|", "||", "|:", ":|"} or raw.startswith("|*")
        if discarding and recovery is not None and recovery.playback:
            if raw == "&" or boundary:
                finish_playback_lane()
                discarding = False
            elif re.fullmatch(r"\*\d+", raw):
                pending_repeat_count = max(1, int(raw[1:]))
                continue
            elif _playback_structure_token(raw):
                raise JianpuSyntaxError(token, msg("diagnostic.laneRecovery"))
            elif "|" in raw or "&" in raw:
                raise JianpuSyntaxError(token, msg("diagnostic.laneBoundary"))
            else:
                if discarded_duration is not None:
                    duration = _playback_token_duration(token)
                    discarded_duration = (
                        None if duration is None else discarded_duration + duration
                    )
                continue
        if discarding:
            if re.fullmatch(r"\*\d+", raw):
                pending_repeat_count = max(1, int(raw[1:]))
            if not boundary:
                continue
            recover_measure(token)
            if raw == "|:":
                next_repeat_start = True
                used_ending_numbers.clear()
                remember_measure_token(token)
            elif raw == ":|":
                score.measures[-1].repeat_end = True
                if open_ending is not None:
                    # 镜像正常路径：:| 闭合跨遮蔽区开着的房子。
                    score.measures[-1].ending_stop = open_ending
                    open_ending = None
                    auto_closed_ending_index = token_index
                skip_empty_bar_after_repeat_end = True
            continue
        try:
            if recovery is not None and token.start_utf16 in recovery.lexical_errors:
                raise recovery.lexical_errors[token.start_utf16]
            if (
                skip_empty_bar_after_repeat_end
                and raw not in {"|", "||"}
                and _ENDING_OPEN_PATTERN.fullmatch(raw) is None
                and raw not in _ENDING_CLOSE_TOKENS
            ):
                # 房子记号不解除“:| 之后空小节吞并”状态：{2.} | 的空小节
                # 被吞掉，房子挂到下一个真正产出的小节（复刻 |: 语义，
                # 并与小节号估算路径的非内容 token 豁免对齐）。
                skip_empty_bar_after_repeat_end = False
            if (
                recovery is not None
                and not recovery.playback
                and raw.startswith("instrument=")
            ):
                options.instrument_profile = normalize_instrument_profile(
                    raw.split("=", 1)[1]
                )
                recovery.setting_valid("instrument")
                continue
            key_signature = _key_signature_value(raw)
            if key_signature is not None:
                if current_events:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.keyPosition", value=raw),
                    )
                if score.measures and not token.standalone_line:
                    remember_measure_token(token)
                if recovery is not None:
                    recovery.setting_valid("key")
                current_key = key_signature
                continue
            if _is_tempo_token(raw):
                if current_events:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.tempoPosition", value=raw),
                    )
                if score.measures and not token.standalone_line:
                    remember_measure_token(token)
                current_tempo = _parse_tempo_token(token)
                tempo_explicit = True
                if recovery is not None:
                    recovery.setting_valid("tempo")
                continue
            time_signature = _time_signature_value(raw)
            if time_signature is not None:
                if current_events:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.meterPosition", value=raw),
                    )
                if score.measures and not token.standalone_line:
                    remember_measure_token(token)
                if recovery is not None:
                    recovery.setting_valid("meter")
                current_beats, current_beat_type = time_signature
                continue
            if re.fullmatch(r"\d+/\d+", raw):
                raise _syntax_error(token, msg("diagnostic.meter", value=raw))
            if raw == "&":
                if pending_grace:
                    raise _contextual_syntax_error(
                        pending_grace_token, msg("diagnostic.graceVoice")
                    )
                # 声线分隔：结束当前声线，下一条声线从小节起点重新开始计时。
                if not current_event_lanes:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.laneFirst"),
                    )
                if events_in_current_lane == 0:
                    raise _syntax_error(token, msg("diagnostic.laneRepeated"))
                if pending_slide:
                    raise _syntax_error(token, msg("diagnostic.slideVoice"))
                current_lane += 1
                lane_separator_tokens[current_lane] = token
                events_in_current_lane = 0
                cursor = Fraction(0, 1)
                continue
            if raw.startswith("|*"):
                count = multi_rest_count(raw)
                if not count:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.multiRestCount", limit=MAX_MULTI_REST_MEASURES),
                    )
                if (
                    not current_events
                    or any(
                        event.source_token != "w0"
                        or not event.measure_rest
                        or event.dynamic
                        or event.articulations
                        or event.ornaments
                        or event.technical
                        or event.grace_before
                        or event.grace_after
                        for event in current_events
                    )
                    or current_blocks
                    or pending_repeat_count != 1
                    or next_repeat_start
                    or pending_ending_start
                    or open_ending
                    or measure_articulations
                    or measure_ornaments
                    or pending_slide
                    or pending_grace
                    or pending_trill_start
                    or pending_trill_stop
                    or pending_dynamic
                    or pending_articulations
                    or pending_ornaments
                    or pending_technical
                ):
                    raise _syntax_error(token, msg("diagnostic.multiRestFormat"))
                flush_measure(boundary_token=token)
                first_rest = score.measures[-1]
                first_rest.multi_rest_count = count
                for _ in range(count - 1):
                    continuation = replace(
                        first_rest,
                        source_number=str(measure_number),
                        display_measure_number=measure_number,
                        events=[replace(event) for event in first_rest.events],
                        beats=[],
                        text_blocks=[],
                        validation_errors=[],
                        tempo_declared=False,
                        multi_rest_count=1,
                    )
                    _normalize_parsed_measure(continuation)
                    if recovery is not None:
                        recovery.profiles[len(score.measures)] = (
                            options.instrument_profile
                        )
                    score.measures.append(continuation)
                    measure_number += 1
                last_multi_rest_end = len(score.measures)
                continue
            if raw in {"|", "||"}:
                flush_measure(
                    preserve_empty=not skip_empty_bar_after_repeat_end,
                    boundary_token=token,
                )
                skip_empty_bar_after_repeat_end = False
                if raw == "||":
                    # 双小节线是房子的自动闭合点之一，同时结束当前反复组编号作用域。
                    if score.measures:
                        score.measures[-1].section_end = True
                    if open_ending is not None and score.measures:
                        score.measures[-1].ending_stop = open_ending
                        open_ending = None
                        auto_closed_ending_index = token_index
                    used_ending_numbers.clear()
                continue
            if raw == "|:":
                flush_measure(boundary_token=token)
                next_repeat_start = True
                used_ending_numbers.clear()
                if recovery is not None and open_ending is not None:
                    # 嵌套反复（房子内出现新的 |:）：播放只能线性展开。
                    # warning 延迟到 |: 引入的小节落位时写入，避免被
                    # flush_measure 的 warnings 覆盖清掉。
                    pending_nested_repeat_token = token
                remember_measure_token(token)
                continue
            if raw == ":|":
                flush_measure(boundary_token=token)
                if score.measures and len(score.measures) == last_multi_rest_end:
                    raise _syntax_error(token, msg("diagnostic.multiRestEnd"))
                if score.measures:
                    score.measures[-1].repeat_end = True
                    if open_ending is not None:
                        # :| 是 1 房子的典型闭合点；注意 repeat_end 的既有语义
                        # 允许附着在更早的小节上（空小节被吞并），房子闭合同理。
                        score.measures[-1].ending_stop = open_ending
                        open_ending = None
                        auto_closed_ending_index = token_index
                skip_empty_bar_after_repeat_end = True
                continue
            if re.fullmatch(r"\*\d+", raw):
                repeat_count = max(1, int(raw[1:]))
                if (
                    not current_events
                    and not current_blocks
                    and score.measures
                    and not next_repeat_start
                ):
                    if len(score.measures) == last_multi_rest_end:
                        raise _syntax_error(token, msg("diagnostic.multiRestRepeat"))
                    previous = score.measures[-1]
                    previous.repeat_count = repeat_count
                    if token.end_utf16 is not None and (
                        previous.source_end_utf16 is None
                        or token.end_utf16 > previous.source_end_utf16
                    ):
                        previous.source_end_utf16 = token.end_utf16
                    repeat_applied_backward = True
                else:
                    remember_measure_token(token)
                    pending_repeat_count = repeat_count
                continue

            ending_open = _ENDING_OPEN_PATTERN.fullmatch(raw)
            if ending_open is not None:
                if current_events or current_blocks:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.endingPosition", value=raw),
                    )
                if pending_ending_start is not None:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.endingAdjacent", value=raw),
                    )
                number = normalize_ending_number(ending_open.group(1))
                previous = score.measures[-1] if score.measures else None
                continues_after_repeat = (
                    previous is not None
                    and previous.repeat_end
                    and (previous.ending_stop or previous.ending_discontinue) == number
                )
                if number in used_ending_numbers and not continues_after_repeat:
                    raise _syntax_error(
                        token,
                        msg(
                            "diagnostic.endingDuplicate",
                            number=number.replace(",", ", "),
                        ),
                    )
                if open_ending is not None and score.measures:
                    # 自动闭合：下一栋房子出现时，前房子在前一小节结束。
                    score.measures[-1].ending_stop = open_ending
                    open_ending = None
                remember_measure_token(token)
                pending_ending_start = number
                pending_ending_token = token
                used_ending_numbers.add(number)
                continue
            if raw in _ENDING_CLOSE_TOKENS:
                if current_events or current_blocks or pending_ending_start is not None:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.endingClose", value=raw),
                    )
                previous = score.measures[-1] if score.measures else None
                number = open_ending
                if (
                    raw == _ENDING_DISCONTINUE_TOKEN
                    and previous is not None
                    and auto_closed_ending_index == token_index - 1
                ):
                    number = previous.ending_stop
                if number is None or previous is None:
                    raise _syntax_error(
                        token, msg("diagnostic.endingNotOpen", value=raw)
                    )
                if raw == _ENDING_DISCONTINUE_TOKEN:
                    previous.ending_stop = None
                    previous.ending_discontinue = number
                else:
                    previous.ending_stop = number
                open_ending = None
                used_ending_numbers.clear()
                remember_measure_token(token)
                continue
            if raw.startswith("{"):
                raise _syntax_error(
                    token,
                    msg("diagnostic.endingFormat", value=raw),
                )

            measure_mark = _measure_level_mark(raw)
            if measure_mark is not None:
                remember_measure_token(token)
                kind, mark = measure_mark
                if not mark:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.measureMark", value=raw),
                    )
                if current_events:
                    raise _syntax_error(
                        token,
                        msg("diagnostic.measureMarkPosition", value=raw),
                    )
                if kind == "ornament":
                    _append_unique_mark(measure_ornaments, mark)
                else:
                    _append_unique_mark(measure_articulations, mark)
                continue
            if raw.startswith("\\"):
                remember_measure_token(token)
                dynamic = raw[1:]
                if dynamic not in DYNAMICS:
                    inline_marks, event_part = _consume_tuplet_inline_marks(raw)
                    if not inline_marks or not event_part:
                        raise _syntax_error(
                            token,
                            msg("diagnostic.dynamic", value=raw),
                        )
                    event_offset = raw.find(event_part)
                    event_token = _Token(
                        event_part,
                        token.line,
                        token.column + event_offset,
                        start_utf16=(
                            token.start_utf16 + _utf16_length(raw[:event_offset])
                            if token.start_utf16 is not None
                            else None
                        ),
                        end_utf16=(
                            token.start_utf16
                            + _utf16_length(raw[:event_offset])
                            + _utf16_length(event_part)
                            if token.start_utf16 is not None
                            else None
                        ),
                        measure=token.measure,
                    )
                    event = _parse_event_token(event_token)
                    _apply_inline_marks(event, inline_marks)
                    append_event(event, raw, token)
                    continue
                pending_dynamic = dynamic
                continue
            if raw.startswith("^zy"):
                raise _syntax_error(
                    token,
                    msg("diagnostic.graceLegacy"),
                )
            if raw in {"^rl", "^re"}:
                remember_measure_token(token)
                if raw == "^rl":
                    pending_trill_start = True
                else:
                    pending_trill_stop = True
                pending_trill_token = token
                continue
            grace = _parse_grace_mark(raw, token)
            if grace is not None:
                remember_measure_token(token)
                position, pitches = grace
                if position in pending_grace:
                    raise _syntax_error(token, msg("diagnostic.graceDuplicate"))
                pending_grace[position] = pitches
                pending_grace_token = token
                continue
            if raw.startswith("^"):
                remember_measure_token(token)
                name = raw[1:]
                if mark_for_token(name) is None and _ornament_name(name) is None:
                    inline_marks, event_part = _consume_tuplet_inline_marks(raw)
                    if not inline_marks or not event_part:
                        raise _syntax_error(token, msg("diagnostic.mark", value=raw))
                    event_offset = raw.find(event_part)
                    event_token = _Token(
                        event_part,
                        token.line,
                        token.column + event_offset,
                        start_utf16=(
                            token.start_utf16 + _utf16_length(raw[:event_offset])
                            if token.start_utf16 is not None
                            else None
                        ),
                        end_utf16=(
                            token.start_utf16
                            + _utf16_length(raw[:event_offset])
                            + _utf16_length(event_part)
                            if token.start_utf16 is not None
                            else None
                        ),
                        measure=token.measure,
                    )
                    event = _parse_event_token(event_token)
                    _apply_inline_marks(event, inline_marks)
                    append_event(event, raw, token)
                    continue
                kind, mark = _mark_kind_name(name)
                if kind == "spanner":
                    pending_slide = True
                    pending_slide_token = token
                    continue
                if kind == "ornament":
                    pending_ornaments.append(mark)
                elif kind == "technical":
                    pending_technical.append(mark)
                else:
                    pending_articulations.append(mark)
                continue
            if _is_tuplet_token(raw):
                for event, source_token in _parse_tuplet_token(token):
                    append_event(event, source_token, token)
                continue

            append_event(_parse_event_token(token), raw, token)

        except JianpuSyntaxError as exc:
            if recovery is None:
                raise
            recovery.failed(len(score.measures), exc)
            remember_measure_token(token)
            if recovery.playback:
                if boundary or "|" in raw or "&" in raw:
                    raise
                duration = (
                    None
                    if any(
                        event.measure_rest and lane == current_lane
                        for event, lane in zip(
                            current_events, current_event_lanes, strict=True
                        )
                    )
                    else _playback_token_duration(token)
                )
                # Tuplets may have appended some notes before a contextual error.
                partial = sum(
                    (
                        event.duration
                        for event, lane in zip(
                            current_events, current_event_lanes, strict=True
                        )
                        if lane == current_lane
                        and event.source_start_utf16 == token.start_utf16
                    ),
                    Fraction(0),
                )
                discarded_duration = (
                    None if duration is None else cursor - partial + duration
                )
                mute_playback_lane(current_lane)
                discarding = True
                continue
            discarding = True
            if boundary:
                recover_measure(token)
                if raw == "|:":
                    next_repeat_start = True
                    used_ending_numbers.clear()
                    remember_measure_token(token)
                elif raw == ":|":
                    score.measures[-1].repeat_end = True
                    if open_ending is not None:
                        score.measures[-1].ending_stop = open_ending
                        open_ending = None
                        auto_closed_ending_index = token_index
                    skip_empty_bar_after_repeat_end = True

    if discarding:
        if recovery is not None and recovery.playback:
            finish_playback_lane()
        else:
            recover_measure(token_lines[-1] if token_lines else None)
    if pending_slide:
        error = _contextual_syntax_error(
            pending_slide_token, msg("diagnostic.slideTarget")
        )
        if recovery is None:
            raise error
        index = len(score.measures)
        if not current_events and score.measures:
            index -= 1
        recovery.failed(index, error)
        if recovery.playback:
            if index == len(score.measures):
                mute_playback_lane(current_lane, known_duration=True)
            else:
                recovery.muted_lanes.setdefault(index, set()).add(current_lane)
    if pending_trill_start or pending_trill_stop:
        error = _contextual_syntax_error(
            pending_trill_token, msg("diagnostic.trillTarget")
        )
        if recovery is None:
            raise error
        recovery.failed(len(score.measures), error)
        if recovery.playback:
            mute_playback_lane(current_lane, known_duration=True)
        pending_trill_start = False
        pending_trill_stop = False
        pending_trill_token = None
    if pending_grace:
        error = _contextual_syntax_error(
            pending_grace_token, msg("diagnostic.graceTarget")
        )
        if recovery is None:
            raise error
        recovery.failed(len(score.measures), error)
        if recovery.playback:
            mute_playback_lane(current_lane, known_duration=True)
        pending_grace.clear()
        pending_grace_token = None
    if current_events or current_blocks or not score.measures:
        try:
            flush_measure()
        except JianpuSyntaxError as exc:
            if recovery is None or recovery.playback:
                raise
            recovery.failed(len(score.measures), exc)
            recover_measure(token_lines[-1] if token_lines else None)

    if pending_ending_start is not None:
        # {N.} 之后没有任何小节内容（房子是空的）。
        error = _contextual_syntax_error(
            pending_ending_token,
            msg(
                "diagnostic.endingEmpty",
                value=pending_ending_token.value if pending_ending_token else "",
            ),
        )
        if recovery is None:
            raise error
        index = len(score.measures)
        if not current_events and score.measures:
            index -= 1
        recovery.failed(index, error)
    if open_ending is not None and score.measures and close_open_ending:
        # 曲终自动闭合：最后的房子在最后一个小节结束。跨页解析时页边不是
        # 曲终，房子留给下一页续接（见 _stitch_cross_page_endings）。
        score.measures[-1].ending_stop = open_ending
        open_ending = None

    if recovery is not None and recovery.playback:
        _apply_lyrics(score, lyrics)
    elif recovery is not None and recovery.errors and lyrics:
        first_error = min(recovery.errors)
        _apply_lyrics(
            JianpuScore(measures=score.measures[:first_error]),
            lyrics,
            allow_truncated=True,
        )
        diagnostic = recovery.errors[first_error].diagnostic()
        warning = diagnostic.model_copy(
            update={
                "id": "live-lyrics-" + diagnostic.id,
                "severity": "warning",
                "description": msg("diagnostic.lyricAlignment"),
            }
        )
        for index in range(first_error + 1, len(score.measures)):
            recovery.warnings.setdefault(index, []).append(warning)
    else:
        _apply_lyrics(score, lyrics)
    for index, measure in enumerate(score.measures):
        if measure.multi_rest_count > 1 and any(
            block.role == "lyric"
            for bar in score.measures[index : index + measure.multi_rest_count]
            for block in bar.text_blocks
        ):
            error = _contextual_syntax_error(
                next(
                    (
                        token
                        for token in token_lines
                        if token.value.startswith("|*")
                        and token.end_utf16 == measure.source_end_utf16
                    ),
                    None,
                ),
                msg("diagnostic.multiRestLyrics"),
            )
            if recovery is None or recovery.playback:
                raise error
            recovery.failed(index, error)
            measure.multi_rest_count = 1
    current_number = 1
    for measure in score.measures:
        measure.display_number = current_number
        current_number += measure.repeat_count
    if document_state is not None:
        document_state.key = current_key
        document_state.beats = current_beats
        document_state.beat_type = current_beat_type
        document_state.tempo = current_tempo
        document_state.tempo_explicit = document_state.tempo_explicit or tempo_explicit
    return score


def _read_new_syntax(
    text: str, *, recovery: _PreviewRecovery | None = None
) -> tuple[JianpuOptions, list[_Token], list[_LyricLine]]:
    """读取新语法，产出 token 流。

    注意：token 的 `measure` 是**整篇文档的累计小节线计数**。按页连续的显示号
    由 `_relabel_measure_numbers` 事后重打，因为准确的分段需要 `parse_jianpu_parts`
    的结果，而解析会失败（文档本身有语法错误时正是最需要正确号号的场景）。
    """
    options = JianpuOptions()
    tokens: list[_Token] = []
    lyrics, text = _extract_lyric_blocks(text, recovery=recovery)
    saw_key = False
    saw_score_tokens = False
    current_measure = 1
    pending_repeat = 1
    saw_token_since_bar = False
    # T8：以下四个状态让 current_measure 的推进对齐 flush_measure 的语义
    # （|:/:| 不产生空小节、:| 之后的空小节吞掉、backward *N 之后的空小节吞掉）。
    skip_empty = False
    repeat_applied_backward = False
    after_repeat_start = False
    has_measures = False
    raw_lines = text.splitlines(keepends=True)
    line_start_utf16 = 0
    line_utf16_starts: list[int] = []
    for raw_line_with_ending in raw_lines:
        line_utf16_starts.append(line_start_utf16)
        line_start_utf16 += _utf16_length(raw_line_with_ending)
    for line_no, raw_with_ending in enumerate(raw_lines, start=1):
        original_line = raw_with_ending.rstrip("\r\n")
        raw_line = original_line
        raw_line = _strip_inline_comment(raw_line)
        stripped = raw_line.strip()
        if not stripped:
            continue
        raw_line = _strip_leading_measure_label(raw_line)
        stripped = raw_line.strip()
        if not stripped:
            continue
        if stripped.startswith("L:") or re.match(r"^L\d+:", stripped):
            column = len(raw_line) - len(raw_line.lstrip()) + 1
            start = line_start_utf16 + _utf16_length(original_line[: column - 1])
            raise JianpuSyntaxError(
                _Token(stripped.split()[0], line_no, column, start, start + 3),
                msg("diagnostic.oldLyrics"),
            )
        try:
            if "=" in stripped and not stripped.startswith(
                ("|", ":", "[", "\\", "^", "$")
            ):
                key, value = [part.strip() for part in stripped.split("=", 1)]
                if key == "1" and _is_key_name(value):
                    if saw_score_tokens or saw_key:
                        column = raw_line.find(stripped)
                        tokens.append(
                            _token_with_offsets(
                                stripped,
                                line_no,
                                column,
                                line_utf16_starts[line_no - 1],
                                original_line,
                                measure=str(current_measure),
                                standalone_line=True,
                            )
                        )
                        skip_empty = False
                    else:
                        options.key = value
                        options.key_explicit = True
                        saw_key = True
                    continue
                if key == "title":
                    options.title = value or options.title
                    continue
                if key == "tempo" and re.fullmatch(r"[^\s|]+", value):
                    tempo_token = _token_with_offsets(
                        stripped,
                        line_no,
                        raw_line.find(stripped),
                        line_utf16_starts[line_no - 1],
                        original_line,
                        measure=str(current_measure),
                        standalone_line=saw_score_tokens,
                    )
                    tempo = _parse_tempo_token(tempo_token)
                    if saw_score_tokens:
                        tokens.append(tempo_token)
                        skip_empty = False
                    else:
                        options.tempo = tempo
                    continue
                if key == "instrument":
                    if value not in ACCEPTED_INSTRUMENT_PROFILES:
                        raise JianpuSyntaxError(
                            _token_with_offsets(
                                stripped,
                                line_no,
                                raw_line.find(stripped),
                                line_utf16_starts[line_no - 1],
                                original_line,
                            ),
                            msg(
                                "diagnostic.instrument",
                                value=value,
                                options="、".join(SUPPORTED_INSTRUMENT_PROFILES),
                            ),
                        )
                    if (
                        recovery is not None
                        and not recovery.playback
                        and saw_score_tokens
                    ):
                        tokens.append(
                            _token_with_offsets(
                                "instrument=" + value,
                                line_no,
                                raw_line.find(stripped),
                                line_utf16_starts[line_no - 1],
                                original_line,
                                measure=str(current_measure),
                                standalone_line=True,
                            )
                        )
                    else:
                        options.instrument_profile = normalize_instrument_profile(value)
                    continue
            if re.fullmatch(r"\d+/\d+", stripped):
                beats, beat_type = stripped.split("/", 1)
                if saw_score_tokens:
                    column = raw_line.find(stripped)
                    tokens.append(
                        _token_with_offsets(
                            stripped,
                            line_no,
                            column,
                            line_utf16_starts[line_no - 1],
                            original_line,
                            measure=str(current_measure),
                            standalone_line=True,
                        )
                    )
                    skip_empty = False
                else:
                    if int(beats) <= 0 or int(beat_type) <= 0:
                        raise JianpuSyntaxError(
                            _token_with_offsets(
                                stripped,
                                line_no,
                                raw_line.find(stripped),
                                line_utf16_starts[line_no - 1],
                                original_line,
                            ),
                            msg("diagnostic.meter", value=stripped),
                        )
                    options.beats = int(beats)
                    options.beat_type = int(beat_type)
                    options.meter_explicit = True
                continue
        except JianpuSyntaxError as exc:
            if recovery is None:
                raise
            if recovery.playback:
                raise
            recovery.lexical_errors[exc.token.start_utf16 or 0] = exc
            tokens.append(exc.token)
            saw_token_since_bar = True
            saw_score_tokens = True
            continue
        for match in re.finditer(
            (
                rf"\{{[^}}]*\}}|{tuplet_token_pattern('[^$;|]*')}|{MULTI_REST_BAR.pattern}|\|\||\|:|:\||\||&|[^\s|&]+"
                if recovery is not None
                else rf"\{{[^}}]*\}}|{TUPLET_TOKEN.pattern}|{MULTI_REST_BAR.pattern}|\|\||\|:|:\||\||&|[^\s|&]+"
            ),
            raw_line,
        ):
            raw_token = match.group(0)
            if _is_measure_label_token(raw_token):
                continue
            original_column = original_line.find(raw_line)
            original_column = max(original_column, 0)
            token = _token_with_offsets(
                raw_token,
                line_no,
                original_column + match.start(),
                line_utf16_starts[line_no - 1],
                original_line,
                measure=str(current_measure),
            )
            tokens.append(token)
            if _is_key_or_time_token(raw_token) or _is_tempo_token(raw_token):
                skip_empty = False
                continue
            saw_score_tokens = True
            if raw_token.startswith("|*"):
                current_measure += multi_rest_count(raw_token) or 1
                pending_repeat = 1
                has_measures = True
                saw_token_since_bar = skip_empty = after_repeat_start = (
                    repeat_applied_backward
                ) = False
            elif raw_token in {"|", "||", "|:", ":|"}:
                # 对齐 flush_measure：有内容才推进 pending_repeat 个号；空小节按规则吞并。
                if saw_token_since_bar:
                    current_measure += pending_repeat
                    has_measures = True
                    after_repeat_start = False
                elif repeat_applied_backward:
                    # backward *N 之后的空小节被吞掉，不再推进。
                    repeat_applied_backward = False
                elif raw_token in {"|", "||"} and not skip_empty:
                    # 非 :| 之后的空小节保留为整小节休止，占 1 个号。
                    current_measure += 1
                    has_measures = True
                    after_repeat_start = False
                # |: / :| 自身的空 flush 不产生小节。
                pending_repeat = 1
                saw_token_since_bar = False
                if raw_token == "|:":
                    after_repeat_start = True
                    skip_empty = False
                elif raw_token == ":|":
                    skip_empty = True
                else:
                    skip_empty = False
            elif re.fullmatch(r"\*\d+", raw_token):
                repeat_n = max(1, int(raw_token[1:]))
                if not saw_token_since_bar and has_measures and not after_repeat_start:
                    # backward：覆盖上一小节的反复次数（扩展占号，不新增小节）。
                    current_measure += repeat_n - 1
                    repeat_applied_backward = True
                else:
                    pending_repeat = repeat_n
            elif (
                _ENDING_OPEN_PATTERN.fullmatch(raw_token)
                or raw_token in _ENDING_CLOSE_TOKENS
            ):
                # 房子标记不占小节内容（对齐主解析：:| 之后 {1.} | 的空小节同样被吞并）。
                pass
            else:
                saw_token_since_bar = True
    return options, tokens, lyrics


def _token_with_offsets(
    value: str,
    line: int,
    column: int,
    line_start_utf16: int,
    original_line: str,
    *,
    measure: str | None = None,
    standalone_line: bool = False,
) -> _Token:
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


def _is_key_or_time_token(token: str) -> bool:
    return (
        _key_signature_value(token) is not None
        or _time_signature_value(token.strip()) is not None
    )


def _is_tempo_token(token: str) -> bool:
    return bool(re.match(r"^tempo\s*=", token.strip()))


def _parse_tempo_token(token: _Token) -> int:
    match = re.fullmatch(r"tempo\s*=\s*([^\s|]+)", token.value.strip())
    value = match.group(1) if match else ""
    try:
        tempo = int(value)
    except ValueError:
        tempo = 0
    if not MIN_TEMPO <= tempo <= MAX_TEMPO or str(tempo) != value:
        raise JianpuSyntaxError(
            token,
            msg("diagnostic.tempo", minimum=MIN_TEMPO, maximum=MAX_TEMPO, value=value),
        )
    return tempo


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


def _key_signature_value(token: str) -> str | None:
    match = re.fullmatch(r"1\s*=\s*([A-G](?:#|b)?)", token.strip())
    return match.group(1) if match else None


def _time_signature_value(token: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d+)/(\d+)", token.strip())
    if not match:
        return None
    beats = int(match.group(1))
    beat_type = int(match.group(2))
    if beats <= 0 or beat_type <= 0:
        return None
    return beats, beat_type


def _is_key_name(value: str) -> bool:
    return bool(re.fullmatch(r"[A-G](?:#|b)?", value.strip()))


def _is_tuplet_token(value: str) -> bool:
    return TUPLET_TOKEN.fullmatch(value.strip()) is not None


def _parse_tuplet_token(token: _Token) -> list[tuple[Event, str]]:
    raw_value = token.value
    match = TUPLET_TOKEN.fullmatch(raw_value.strip())
    assert match is not None
    group_length = match["length"]
    inner = match["body"]
    try:
        if group_length is None:
            total = Fraction(1)
        elif group_length in DURATION_PREFIXES:
            total = DURATION_PREFIXES[group_length]
        else:
            total = Fraction(group_length)
    except (ValueError, ZeroDivisionError):
        raise _syntax_error(token, msg("diagnostic.tupletFraction")) from None
    if total <= 0:
        raise _syntax_error(token, msg("diagnostic.tupletDuration"))
    # Code-point offset of the tuplet body inside ``raw_value`` so inner tokens
    # can be re-anchored to the outer token's UTF-16 offsets.
    body_offset = (
        (len(raw_value) - len(raw_value.lstrip()))
        + match.start("body")
        + (len(inner) - len(inner.lstrip()))
    )
    body = inner.strip()
    if "&" in body:
        raise _syntax_error(token, msg("diagnostic.tupletLane"))
    parts = _split_tuplet_body(body)
    pending_dynamic: str | None = None
    pending_articulations: list[str] = []
    pending_ornaments: list[str] = []
    pending_technical: list[str] = []
    pending_grace: dict[GracePosition, list[JianpuPitch]] = {}
    parsed: list[tuple[Event, str]] = []
    search_from = 0
    for part in parts:
        part_offset = body.find(part, search_from)
        if part_offset < 0:
            part_offset = search_from
        search_from = part_offset + len(part)
        grace = _parse_grace_mark(part, token)
        if grace is not None:
            position, pitches = grace
            if position in pending_grace:
                raise _syntax_error(token, msg("diagnostic.graceDuplicate"))
            pending_grace[position] = pitches
            continue
        if part.startswith("^") and _match_mark_token(part[1:]) is None:
            raise _syntax_error(
                token,
                msg("diagnostic.mark", value=_leading_mark_token(part)),
            )
        mark = _tuplet_standalone_mark(part)
        if mark is not None:
            kind, name = mark
            if kind == "dynamic":
                pending_dynamic = name
            elif kind == "ornament":
                _append_unique_mark(pending_ornaments, name)
            elif kind == "technical":
                _append_unique_mark(pending_technical, name)
            elif kind == "spanner":
                pending_technical.append("__slide_from_previous__")
            else:
                _append_unique_mark(pending_articulations, name)
            continue
        inline_marks, event_part = _consume_tuplet_inline_marks(part)
        if not event_part:
            raise _syntax_error(token, msg("diagnostic.tupletTarget", value=part))
        event_offset_in_part = (len(part) - len(part.lstrip())) + (
            len(part.strip()) - len(event_part)
        )
        event_offset_in_value = body_offset + part_offset + event_offset_in_part
        part_token = _Token(
            event_part,
            token.line,
            token.column + event_offset_in_value,
            start_utf16=(
                token.start_utf16 + _utf16_length(raw_value[:event_offset_in_value])
                if token.start_utf16 is not None
                else None
            ),
            end_utf16=(
                token.start_utf16
                + _utf16_length(raw_value[:event_offset_in_value])
                + _utf16_length(event_part)
                if token.start_utf16 is not None
                else None
            ),
            measure=token.measure,
        )
        event = _parse_event_token(part_token)
        if pending_grace:
            if event.kind != "note":
                raise _syntax_error(part_token, msg("diagnostic.graceRest"))
            event.grace_before.extend(pending_grace.get("before", []))
            event.grace_after.extend(pending_grace.get("after", []))
            pending_grace.clear()
        inline_articulations = [
            name for kind, name in inline_marks if kind == "articulation"
        ]
        inline_ornaments = [name for kind, name in inline_marks if kind == "ornament"]
        inline_technical = [name for kind, name in inline_marks if kind == "technical"]
        has_slide = "__slide_from_previous__" in pending_technical or any(
            kind == "spanner" for kind, _name in inline_marks
        )
        inline_dynamic = next(
            (name for kind, name in reversed(inline_marks) if kind == "dynamic"),
            None,
        )
        if inline_dynamic or pending_dynamic:
            event.dynamic = inline_dynamic or pending_dynamic
        event_articulations = list(
            event.articulations or ([event.articulation] if event.articulation else [])
        )
        event_articulations = _unique_marks(
            event_articulations,
            pending_articulations,
            inline_articulations,
        )
        if event_articulations:
            event.articulations = event_articulations
            event.articulation = event_articulations[0]
        event.ornaments = _unique_marks(
            list(event.ornaments),
            pending_ornaments,
            inline_ornaments,
        )
        event.technical = _unique_marks(
            list(event.technical),
            [mark for mark in pending_technical if mark != "__slide_from_previous__"],
            inline_technical,
        )
        event.slide_stop = has_slide
        normalize_event_marks(event)
        pending_dynamic = None
        pending_articulations = []
        pending_ornaments = []
        pending_technical = []
        parsed.append((event, event_part))
    if pending_grace:
        raise _syntax_error(token, msg("diagnostic.graceTarget"))
    if not parsed:
        raise _syntax_error(token, msg("diagnostic.tupletEmpty"))
    if any(event.measure_rest for event, _ in parsed):
        raise _syntax_error(token, msg("diagnostic.tupletRest"))
    if len(parsed) == 1:
        event = parsed[0][0]
        event.duration = total
        event.dotted = 0
        event.slur_start |= bool(match["slur_start"])
        event.slur_stop |= bool(match["slur_stop"])
        return parsed
    weights = [event.duration for event, _ in parsed]
    actual_count, normal_count = tuplet_ratio(weights, total)
    scale = total / sum(weights)
    group_id = f"{token.line}:{token.column}"
    events: list[tuple[Event, str]] = []
    for index, (event, source_token) in enumerate(parsed):
        event.duration *= scale
        event.tuplet_id = group_id
        event.tuplet_count = actual_count
        event.tuplet_normal_count = normal_count
        event.tuplet_index = index
        event.tuplet_start = index == 0
        event.tuplet_stop = index == len(parsed) - 1
        event.tuplet_spans = [
            TupletSpan(
                id=group_id,
                start=event.tuplet_start,
                stop=event.tuplet_stop,
            )
        ]
        events.append((event, source_token))
    if match["slur_start"]:
        events[0][0].slur_start = True
    if match["slur_stop"]:
        events[-1][0].slur_stop = True
    return events


def _split_tuplet_body(body: str) -> list[str]:
    if not body:
        return []
    if re.search(r"\s", body):
        return [part for part in body.split() if part]
    parts: list[str] = []
    index = 0
    while index < len(body):
        start = index
        index = _consume_tuplet_mark_prefix(body, index)
        match = re.match(
            _COMPACT_TUPLET_EVENT_PATTERN,
            body[index:],
        )
        if match is None or not match.group(0):
            return [body]
        index += match.end()
        parts.append(body[start:index])
    return parts


_COMPACT_PITCH_PATTERN = (
    r"(?:tqf|tqs|qf|qs|bb|x|n|♮|#|b)?"
    r"[1-7][',]*(?:bb|x|#|b)?"
)
_COMPACT_NOTE_OR_REST_PATTERN = (
    r"(?:tqf|tqs|qf|qs|bb|x|n|♮|#|b)?"
    r"[0-7][',]*(?:bb|x|#|b)?"
)
_COMPACT_CHORD_PATTERN = (
    rf"\[{_COMPACT_PITCH_PATTERN}"
    rf"(?:\+{_COMPACT_PITCH_PATTERN})+\]"
)
_COMPACT_TUPLET_EVENT_PATTERN = (
    rf"\(?~?(?:[whqs]|d+)?"
    rf"(?:{_COMPACT_CHORD_PATTERN}|{_COMPACT_NOTE_OR_REST_PATTERN})"
    r"\.*-*\)?~?"
)


def _consume_tuplet_mark_prefix(body: str, index: int) -> int:
    while index < len(body):
        if body.startswith("^", index) and index + 1 < len(body):
            token = _match_mark_token(body[index + 1 :])
            if token:
                index += len(token) + 1
                continue
        if body.startswith("\\", index):
            dynamic = _match_dynamic_prefix(body[index + 1 :])
            if dynamic:
                index += len(dynamic) + 1
                continue
        break
    return index


def _tuplet_standalone_mark(part: str) -> tuple[str, str] | None:
    if part.startswith("\\"):
        dynamic = part[1:]
        if dynamic in DYNAMICS:
            return "dynamic", dynamic
        return None
    if part.startswith("^"):
        raw = part[1:]
        if mark_for_token(raw):
            return _mark_kind_name(raw)
    return None


def _consume_tuplet_inline_marks(part: str) -> tuple[list[tuple[str, str]], str]:
    marks: list[tuple[str, str]] = []
    work = part.strip()
    while work:
        if work.startswith("^") and len(work) > 1:
            raw = _match_mark_token(work[1:])
            if raw:
                marks.append(_mark_kind_name(raw))
                work = work[len(raw) + 1 :]
                continue
        if work.startswith("\\"):
            dynamic = _match_dynamic_prefix(work[1:])
            if dynamic:
                marks.append(("dynamic", dynamic))
                work = work[len(dynamic) + 1 :]
                continue
        break
    return marks, work


def _apply_inline_marks(
    event: Event,
    marks: list[tuple[str, str]],
) -> None:
    inline_dynamic = next(
        (name for kind, name in reversed(marks) if kind == "dynamic"),
        None,
    )
    if inline_dynamic is not None:
        event.dynamic = inline_dynamic
    event.articulations = _unique_marks(
        list(event.articulations),
        [name for kind, name in marks if kind == "articulation"],
    )
    if event.articulations:
        event.articulation = event.articulations[0]
    event.ornaments = _unique_marks(
        list(event.ornaments),
        [name for kind, name in marks if kind == "ornament"],
    )
    event.technical = _unique_marks(
        list(event.technical),
        [name for kind, name in marks if kind == "technical"],
    )
    event.slide_stop = event.slide_stop or any(
        kind == "spanner" for kind, _name in marks
    )
    normalize_event_marks(event)


def _match_dynamic_prefix(value: str) -> str | None:
    for dynamic in sorted(DYNAMICS, key=len, reverse=True):
        if value.startswith(dynamic):
            return dynamic
    return None


def _parse_grace_mark(
    raw: str, token: _Token
) -> tuple[GracePosition, list[JianpuPitch]] | None:
    match = re.fullmatch(r"\^(?P<position>q|h)\{(?P<body>[^{}]*)\}", raw)
    if match is None:
        return None
    parts = [part.strip() for part in re.split(r"[,，]", match.group("body"))]
    if not parts or any(not part for part in parts):
        raise _syntax_error(
            token,
            msg("diagnostic.graceEmpty"),
        )
    pitches = [_parse_pitch(part, token) for part in parts]
    position: GracePosition = "before" if match.group("position") == "q" else "after"
    return position, pitches


def _parse_event_token(token: _Token) -> Event:
    raw = token.value
    work = raw.strip()
    slur_start = work.startswith("(")
    if slur_start:
        work = work[1:]
    tie_stop = work.startswith("~")
    if tie_stop:
        work = work[1:]
    tie_start = work.endswith("~")
    if tie_start:
        work = work[:-1]
    slur_stop = work.endswith(")")
    if slur_stop:
        work = work[:-1]
    inline_marks, work = _consume_tuplet_inline_marks(work)
    prefix = duration_prefix(work)
    has_duration_prefix = bool(prefix)
    base_duration, work = consume_duration_prefix(work)
    if has_duration_prefix and work.startswith("."):
        raise _syntax_error(
            token,
            msg("diagnostic.dot", value=token.value),
        )
    duration, work, dotted = consume_duration_suffix(base_duration, work)
    if work.startswith("[") and work.endswith("]"):
        parts = [part.strip() for part in work[1:-1].split("+") if part.strip()]
        if not parts:
            raise _syntax_error(token, msg("diagnostic.chordEmpty"))
        event = Event(
            kind="note",
            duration=duration,
            pitches=[_parse_pitch(part, token) for part in parts],
        )
        event.pitches.sort(key=lambda pitch: pitch.rank, reverse=True)
    elif work == "0":
        event = Event(kind="rest", duration=duration)
    else:
        event = Event(
            kind="note", duration=duration, pitches=[_parse_pitch(work, token)]
        )
    event.dotted = dotted
    event.tie_start = tie_start
    event.tie_stop = tie_stop
    event.slur_start = slur_start
    event.slur_stop = slur_stop
    event.measure_rest = event.kind == "rest" and prefix == "w"
    if event.measure_rest and (
        duration != base_duration or tie_start or tie_stop or slur_start or slur_stop
    ):
        raise _syntax_error(
            token,
            msg("diagnostic.restSuffix"),
        )
    if inline_marks:
        _apply_inline_marks(event, inline_marks)
    return event


def _parse_pitch(raw: str, token: _Token) -> JianpuPitch:
    accidental = Fraction(0, 1)
    accidental_text: str | None = None
    value = raw
    microtonal_prefix = next(
        (prefix for prefix in ("tqf", "tqs", "qf", "qs") if value.startswith(prefix)),
        None,
    )
    if microtonal_prefix is not None:
        accidental = MICROTONAL_TOKEN_TO_ALTER[microtonal_prefix]
        accidental_text = microtonal_prefix
        value = value[len(microtonal_prefix) :]
    elif value.startswith("bb"):
        accidental = Fraction(-2, 1)
        accidental_text = "bb"
        value = value[2:]
    elif value.startswith("x"):
        accidental = Fraction(2, 1)
        accidental_text = "x"
        value = value[1:]
    elif value.startswith(("n", "♮")):
        accidental = Fraction(0, 1)
        accidental_text = "n"
        value = value[1:]
    elif value.startswith("#"):
        accidental = Fraction(1, 1)
        accidental_text = "#"
        value = value[1:]
    elif value.startswith("b"):
        accidental = Fraction(-1, 1)
        accidental_text = "b"
        value = value[1:]
    if value.endswith("bb"):
        accidental = Fraction(-2, 1)
        accidental_text = "bb"
        value = value[:-2]
    elif value.endswith("x"):
        accidental = Fraction(2, 1)
        accidental_text = "x"
        value = value[:-1]
    elif value.endswith("#"):
        accidental = Fraction(1, 1)
        accidental_text = "#"
        value = value[:-1]
    elif value.endswith("b"):
        accidental = Fraction(-1, 1)
        accidental_text = "b"
        value = value[:-1]
    octave = value.count("'") - value.count(",")
    value = value.replace("'", "").replace(",", "")
    if value not in {"1", "2", "3", "4", "5", "6", "7"}:
        raise _syntax_error(
            token,
            msg("diagnostic.token", value=token.value),
        )
    return JianpuPitch(
        int(value),
        octave=octave,
        accidental=accidental,
        accidental_text=accidental_text,
    )


def _normalize_parsed_measure(measure: Measure) -> None:
    target = Fraction(measure.beats_per_measure * 4, measure.beat_type)
    beat_duration = Fraction(4, measure.beat_type)
    measure.duration = target
    measure.beats = [
        Beat(index=i + 1, duration=beat_duration, start=i * beat_duration)
        for i in range(measure.beats_per_measure)
    ]
    cursor = Fraction(0, 1)
    for event in measure.events:
        if event.start is None:
            event.start = cursor
        beat_index = min(
            measure.beats_per_measure - 1, max(0, int(event.start / beat_duration))
        )
        measure.beats[beat_index].events.append(event)
        cursor = event.start + event.duration
    actual = measure.span_duration
    if actual < target:
        measure.validation_errors.append(f"小节少拍：实际 {actual}，目标 {target}")
    elif actual > target:
        measure.validation_errors.append(f"小节超拍：实际 {actual}，目标 {target}")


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


def _articulation_name(raw: str) -> str:
    return {
        ">": "accent",
        "-": "tenuto",
        ".": "staccato",
        "r": "trill-mark",
        "f": "fermata",
    }.get(raw, raw)


def _ornament_name(raw: str) -> str | None:
    normalized = raw.strip().lower()
    if normalized == "l":
        return "tremolo"
    return None


def _measure_level_mark(raw: str) -> tuple[str, str] | None:
    match = re.fullmatch(r"\(\^([A-Za-z0-9.>\-]{1,2})\)", raw)
    if match is None:
        if raw.startswith("(^") and raw.endswith(")"):
            return "invalid", ""
        return None
    raw_name = match.group(1)
    mark = mark_for_token(raw_name)
    if mark is None or not mark.measure_scope:
        return "invalid", ""
    return mark.category, mark.id


def _mark_kind_name(raw: str) -> tuple[str, str]:
    mark = mark_for_token(raw)
    if mark is not None:
        return mark.category, mark.id
    ornament = _ornament_name(raw)
    if ornament:
        return "ornament", ornament
    return "articulation", _articulation_name(raw)


def _leading_mark_token(value: str) -> str:
    match = re.match(r"\^[A-Za-z0-9.>\-]+", value)
    return match.group(0) if match is not None else value


_MARK_TOKENS = tuple(
    sorted(
        {mark.token for mark in PERFORMANCE_MARKS},
        key=len,
        reverse=True,
    )
)


def _set_slide_direction(
    start: Event,
    stop: Event,
    *,
    instrument_profile: InstrumentProfile,
    token: _Token | None = None,
) -> None:
    if len(start.pitches) != 1 or len(stop.pitches) != 1:
        if instrument_profile == "guzheng":
            raise _contextual_syntax_error(token, msg("diagnostic.chordSlide"))
        return
    start_rank = start.pitches[0].rank
    stop_rank = stop.pitches[0].rank
    if start_rank == stop_rank:
        if instrument_profile == "guzheng":
            raise _contextual_syntax_error(token, msg("diagnostic.slidePitch"))
        return
    direction = "up" if stop_rank > start_rank else "down"
    start.slide_direction = direction
    stop.slide_direction = direction


def _validate_instrument_mark_target(
    event: Event,
    instrument_profile: InstrumentProfile,
    *,
    token: _Token | None = None,
) -> None:
    if instrument_profile not in {"guzheng", "ruan"}:
        return
    mark_ids = event_mark_ids(
        list(event.articulations),
        list(event.ornaments),
        list(event.technical),
    )
    for mark_id in mark_ids:
        mark = get_performance_mark(mark_id)
        if mark is None or not any(
            profile == instrument_profile for profile, _label in mark.labels
        ):
            continue
        label = mark.label_for(instrument_profile)
        if event.kind != "note":
            raise _contextual_syntax_error(
                token, msg("diagnostic.markNote", label=label, token=mark.token)
            )
        if mark.target == "chord" and not event.is_chord:
            raise _contextual_syntax_error(
                token, msg("diagnostic.markChord", token=mark.token, label=label)
            )


def _match_mark_token(value: str) -> str | None:
    return next((token for token in _MARK_TOKENS if value.startswith(token)), None)


def _append_unique_mark(target: list[str], mark: str) -> None:
    if mark not in target:
        target.append(mark)


def _unique_marks(*mark_groups: list[str]) -> list[str]:
    result: list[str] = []
    for group in mark_groups:
        for mark in group:
            _append_unique_mark(result, mark)
    return result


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
