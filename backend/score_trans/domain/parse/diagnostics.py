"""收集整谱语法问题。局部掩码保留换行和定位区间。"""

from __future__ import annotations

import json
import re
from bisect import bisect_left

from ...models.common.messages import msg, technical
from ...models.syntax.schemas import (
    LyricLineSummary,
    SyntaxDiagnostic,
)
from ...utils.jianpu_pages import PAGE_MARKER_RE as _PAGE_MARKER_RE
from ..jianpu_tokens import (
    MAX_MULTI_REST_MEASURES,
    TUPLET_OPEN_PATTERN,
    multi_rest_count,
)
from ..performance_marks import (
    mark_for_token,
)
from .diagnostic_ranges import (
    _measure_number_spans,
    _part_bounds_from_markers,
    _relabel_measure_numbers,
    _relabel_part_error_measure,
)
from .jianpu_text import _ValidationSession
from .lexer import (
    _is_key_or_time_token,
    _is_tempo_token,
    _key_signature_value,
    _parse_tempo_token,
    _read_new_syntax,
    _time_signature_value,
)
from .lyrics import _LYRIC_BLOCK_START, _extract_lyric_blocks
from .notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_OPEN_PATTERN,
    JianpuSyntaxError,
    ParsedJianpuPart,
    _LyricLine,
    _source_token,
    _syntax_error,
    _TextPositionIndex,
    _Token,
    _utf16_length,
)
from .parse_events import (
    _consume_tuplet_inline_marks,
    _match_dynamic_prefix,
    _measure_level_mark,
    _ornament_name,
    _parse_event_token,
    _parse_grace_mark,
)
from .parse_tuplets import _is_tuplet_token, _parse_tuplet_token
from .part_checks import (
    _assign_measure_number_bases,
    _ending_nested_repeat_warnings,
    _measure_duration_diagnostics,
    _validate_part_ending_houses,
    _validate_part_measure_counts,
)
from .recovery import _remap_part_syntax_error
from .section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    _find_page_markers,
    _first_invalid_marker_line,
    _strip_page_marker_lines,
)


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
                _source_token(text, marker.start, marker.end),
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
                _source_token(text, match.start(), match.end()),
                msg("diagnostic.partJson", index=index),
            ) from exc
        if not isinstance(parsed_name, str):
            raise JianpuSyntaxError(
                _source_token(text, match.start(), match.end()),
                msg("diagnostic.partName", index=index),
            )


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
