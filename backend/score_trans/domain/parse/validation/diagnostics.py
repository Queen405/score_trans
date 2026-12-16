"""收集整谱语法问题。局部掩码保留换行和定位区间。"""

from __future__ import annotations
from ...notation.jianpu_tokens import RANGE_TOKEN

import re
from collections.abc import Callable

from ....models.common.messages import msg, technical
from ....models.syntax.schemas import (
    LyricLineSummary,
    SyntaxDiagnostic,
)
from ...notation.jianpu_tokens import (
    MAX_MULTI_REST_MEASURES,
    TUPLET_OPEN_PATTERN,
    multi_rest_count,
)
from ...notation.performance_marks import (
    mark_for_token,
)
from .diagnostic_mask import DiagnosticMask
from .diagnostic_ranges import (
    _measure_number_spans,
    _part_bounds_from_markers,
    _relabel_measure_numbers,
)
from ..document.lexer import (
    _is_tempo_token,
    _key_signature_value,
    _parse_tempo_token,
    _read_new_syntax,
    _time_signature_value,
)
from ..measures.lyrics import _LYRIC_BLOCK_START, _extract_lyric_blocks
from ..notation_types import (
    _ENDING_CLOSE_TOKENS,
    _ENDING_OPEN_PATTERN,
    JianpuSyntaxError,
    ParsedJianpuPart,
    _LyricLine,
    _syntax_error,
    _Token,
    _utf16_length,
)
from ..syntax.grace_marks import _parse_grace_mark
from ..syntax.parse_events import (
    _consume_tuplet_inline_marks,
    _match_dynamic_prefix,
    _measure_level_mark,
    _ornament_name,
    _parse_event_token,
)
from ..syntax.parse_tuplets import _is_tuplet_token, _parse_tuplet_token
from ..document.part_checks import (
    _assign_measure_number_bases,
    _ending_nested_repeat_warnings,
    _measure_duration_diagnostics,
    _validate_part_ending_houses,
    _validate_part_measure_counts,
)
from ..measures.recovery import _remap_part_syntax_error
from ..document.section_markers import (
    _PAGE_MARKER_START_RE,
    _PART_MARKER_RE,
    _PART_MARKER_START_RE,
    _strip_page_marker_lines,
)
from .validation_session import ValidationSession


def validate_jianpu_document(
    text: str,
    *,
    check_measure_durations: bool = False,
    checkpoint: Callable[[], None] | None = None,
) -> tuple[list[SyntaxDiagnostic], list[LyricLineSummary], list[SyntaxDiagnostic]]:
    """Validate notation and lyrics together using one request-local parse session."""
    session = ValidationSession(text.lstrip("\ufeff"), checkpoint)
    diagnostics = _validate_jianpu_text(
        session, check_measure_durations=check_measure_durations
    )
    session.checkpoint()
    lyrics, warnings = _validate_jianpu_lyrics(session)
    diagnostics.extend(w for w in warnings if w.severity == "error")
    return diagnostics, lyrics, [w for w in warnings if w.severity != "error"]


def validate_jianpu_text(
    text: str,
    *,
    check_measure_durations: bool = False,
) -> list[SyntaxDiagnostic]:
    """Validate token syntax while preserving strict export parsing."""
    return _validate_jianpu_text(
        ValidationSession(text.lstrip("\ufeff")),
        check_measure_durations=check_measure_durations,
    )


def _validate_jianpu_text(
    session: ValidationSession, *, check_measure_durations: bool
) -> list[SyntaxDiagnostic]:
    # 分页标记是下一页编号、声部与原文位置的边界，不能被错误恢复掩码抹掉。
    try:
        page_errors = session.prepare()
    except JianpuSyntaxError as exc:
        return [exc.diagnostic()]
    normalized = session.text
    token_lines, diagnostics = _check_tokens(session, bool(page_errors))
    if diagnostics and not check_measure_durations:
        return page_errors + diagnostics
    result = _recover_parts(session, token_lines, diagnostics, check_measure_durations)
    if result is None:
        return page_errors + diagnostics
    duration_text, duration_parts = result
    _assign_measure_number_bases(duration_parts)

    diagnostics.extend(
        _ending_nested_repeat_warnings(session.positions, duration_parts)
    )
    if _PART_MARKER_START_RE.search(normalized) or _PAGE_MARKER_START_RE.search(
        normalized
    ):
        try:
            _validate_part_ending_houses(duration_text, duration_parts, token_lines)
        except JianpuSyntaxError as exc:
            diagnostic = exc.diagnostic()
            if not check_measure_durations:
                return page_errors + [diagnostic]
            if not any(item.id == diagnostic.id for item in diagnostics):
                diagnostics.append(diagnostic)

        try:
            _validate_part_measure_counts(duration_text, duration_parts)
        except JianpuSyntaxError as exc:
            diagnostic = exc.diagnostic()
            if not check_measure_durations:
                return page_errors + [diagnostic]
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
    return page_errors + diagnostics


def _check_tokens(
    session: ValidationSession,
    has_missing_parts: bool,
) -> tuple[list[_Token], list[SyntaxDiagnostic]]:
    normalized = session.text
    diagnostics: list[SyntaxDiagnostic] = []
    try:
        token_lines = _read_validation_tokens(
            normalized, diagnostics, has_missing_parts
        )
        _relabel_measure_numbers(
            token_lines, _measure_number_spans(normalized, token_lines, session=session)
        )
    except JianpuSyntaxError as exc:
        diagnostics.append(exc.diagnostic())
        token_lines = []
    except ValueError as exc:
        diagnostics.append(_document_syntax_diagnostic(normalized, str(exc)))
        token_lines = []
    for index, token in enumerate(token_lines):
        if index % 128 == 0:
            session.checkpoint()
        try:
            _validate_jianpu_token(token)
        except JianpuSyntaxError as exc:
            diagnostics.append(exc.diagnostic())
            if _is_structural_syntax_error(exc):
                break
    return token_lines, diagnostics


def _record_parse_error(
    diagnostics: list[SyntaxDiagnostic], issue: SyntaxDiagnostic, check_durations: bool
) -> bool:
    """记录诊断，只有可局部遮盖的正文错误才允许重试。"""
    if any(item.id == issue.id for item in diagnostics):
        return False
    if issue.end <= issue.start and diagnostics:
        return False
    diagnostics.append(issue)
    return (
        check_durations
        and issue.end > issue.start
        and issue.description.key
        not in {
            "diagnostic.partOrder",
            "diagnostic.partName",
            "diagnostic.partJson",
            "diagnostic.multiRestParts",
            "diagnostic.beforePart",
        }
    )


def _recover_parts(
    session: ValidationSession,
    token_lines: list[_Token],
    diagnostics: list[SyntaxDiagnostic],
    check_measure_durations: bool,
) -> tuple[str, list[ParsedJianpuPart]] | None:
    normalized = session.text
    mask: DiagnosticMask | None = None
    duration_text = normalized
    if diagnostics:
        mask = DiagnosticMask(normalized, token_lines, session.positions, diagnostics)
        duration_text = mask.text()
    for _attempt in range(100):
        try:
            return duration_text, session.parts(duration_text)
        except JianpuSyntaxError as exc:
            diagnostic = exc.diagnostic()
        except ValueError as exc:
            diagnostic = _document_syntax_diagnostic(normalized, str(exc))
        except Exception as exc:  # noqa: BLE001 — 兜底，防止内部错误逃逸成 HTTP 500
            if not diagnostics:
                diagnostics.append(
                    _document_syntax_diagnostic(
                        normalized, f"内部解析错误（{type(exc).__name__}）：{exc}"
                    )
                )
            return None

        if not _record_parse_error(diagnostics, diagnostic, check_measure_durations):
            return None
        if mask is None:
            mask = DiagnosticMask(normalized, token_lines, session.positions)
        mask.add(diagnostic)
        masked = mask.text()
        if masked == duration_text:
            return None
        duration_text = masked
    return None


def _read_validation_tokens(
    text: str, diagnostics: list[SyntaxDiagnostic], has_missing_parts: bool
) -> list[_Token]:
    if not has_missing_parts and not (
        _PART_MARKER_RE.search(text) and _LYRIC_BLOCK_START.search(text)
    ):
        return _read_new_syntax(text)[1]

    # 歌词属于具体分谱。缺分谱的页只报告页级错误，不让残缺正文影响有效页。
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
    session: ValidationSession,
) -> tuple[list[LyricLineSummary], list[SyntaxDiagnostic]]:
    normalized = session.text
    if not _LYRIC_BLOCK_START.search(normalized):
        return [], []
    try:
        parts = session.parts(normalized)
    except ValueError:
        return [], []

    return _lyrics_for_parts(session, parts)


def require_exportable_lyrics(text: str, parts: list[ParsedJianpuPart]) -> None:
    """正式导出与编辑器使用同一歌词时值判定，保留完整文档坐标。"""
    if not _LYRIC_BLOCK_START.search(text):
        return
    session = ValidationSession(text.lstrip(chr(0xFEFF)))
    _, issues = _lyrics_for_parts(session, parts)
    for issue in issues:
        if issue.severity == "error":
            token = _Token(
                session.text[
                    session.positions.codepoint(
                        issue.start
                    ) : session.positions.codepoint(issue.end)
                ],
                issue.line,
                issue.column,
                issue.start,
                issue.end,
                measure=issue.measure,
            )
            raise JianpuSyntaxError(token, msg("diagnostic.lyricOut"))


def _lyrics_for_parts(
    session: ValidationSession, parts: list[ParsedJianpuPart]
) -> tuple[list[LyricLineSummary], list[SyntaxDiagnostic]]:
    normalized = session.text
    _assign_measure_number_bases(parts)
    summaries: list[LyricLineSummary] = []
    warnings: list[SyntaxDiagnostic] = []
    for part in parts:
        session.checkpoint()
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
        part_summaries, part_warnings = _part_lyric_diagnostics(
            part, lines, line_offset
        )
        summaries.extend(part_summaries)
        warnings.extend(part_warnings)
    return summaries, warnings


def _part_lyric_diagnostics(
    part: ParsedJianpuPart, lines: list[_LyricLine], line_offset: int
) -> tuple[list[LyricLineSummary], list[SyntaxDiagnostic]]:
    summaries: list[LyricLineSummary] = []
    warnings: list[SyntaxDiagnostic] = []
    for line in lines:
        word_count = sum(
            word != "0" for entries in line.measures for _, _, word, _ in entries
        )
        summaries.append(
            LyricLineSummary(
                verse=line.verse,
                words=word_count,
            )
        )
        for measure_index, entries in enumerate(line.measures):
            measure = part.score.measures[measure_index]
            for start, duration, _word, token in entries:
                if start + duration <= measure.duration:
                    continue
                warnings.append(
                    SyntaxDiagnostic(
                        id=f"lyric-overflow-{part.part_index}-{line.verse}-{measure_index}-{start}",
                        message=msg("diagnostic.lyricOut"),
                        line=token.line + line_offset,
                        column=token.column,
                        start=part.body_start_utf16 + (token.start_utf16 or 0),
                        end=part.body_start_utf16 + (token.end_utf16 or 0),
                        severity="error",
                        measure=str(
                            part.measure_number_base + measure.display_number - 1
                        ),
                    )
                )
    return summaries, warnings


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
    if _is_boundary_sign(token):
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


def _is_boundary_sign(token: _Token) -> bool:
    raw = token.value
    if raw.startswith("|*"):
        if not multi_rest_count(raw):
            raise _syntax_error(
                token, msg("diagnostic.multiRestCount", limit=MAX_MULTI_REST_MEASURES)
            )
        return True
    return RANGE_TOKEN.fullmatch(raw) is not None
