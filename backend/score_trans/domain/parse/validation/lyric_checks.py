from __future__ import annotations
from ....models.common.messages import msg
from ....models.syntax.schemas import (
    LyricLineSummary,
    SyntaxDiagnostic,
)
from ..measures.lyrics import _extract_lyric_blocks
from ..notation_types import (
    ParsedJianpuPart,
    _LyricLine,
)
from ..document.part_checks import (
    _assign_measure_number_bases,
)
from ..document.section_markers import (
    _strip_page_marker_lines,
)
from .validation_session import ValidationSession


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
        _verse_warnings(part, line, line_offset, warnings)
    return summaries, warnings


def _verse_warnings(
    part: ParsedJianpuPart,
    line: _LyricLine,
    line_offset: int,
    warnings: list[SyntaxDiagnostic],
) -> None:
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
                    measure=str(part.measure_number_base + measure.display_number - 1),
                )
            )
