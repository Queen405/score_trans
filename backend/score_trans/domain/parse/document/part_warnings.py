from __future__ import annotations
from ....models.common.messages import msg
from ....models.syntax.schemas import (
    SyntaxDiagnostic,
)
from ...notation.endings import ending_spans
from ..notation_types import (
    ParsedJianpuPart,
    _TextPositionIndex,
)
from .part_checks import measure_duration_message


def _measure_duration_diagnostics(
    positions: _TextPositionIndex,
    parts: list[ParsedJianpuPart],
    *,
    excluded_ranges: list[tuple[int, int]] | None = None,
) -> list[SyntaxDiagnostic]:
    diagnostics: list[SyntaxDiagnostic] = []
    excluded_ranges = excluded_ranges or []
    for part in parts:
        _check_durations(part, positions, excluded_ranges, diagnostics)
    return diagnostics


def _ending_nested_repeat_warnings(
    positions: _TextPositionIndex, parts: list[ParsedJianpuPart]
) -> list[SyntaxDiagnostic]:
    """跳房子内嵌套反复的 warning（房子起始小节的 |: 不算嵌套）。

    播放展开对嵌套反复内的房子只能线性处理，提前提示而不是静默跳错。
    """
    warnings: list[SyntaxDiagnostic] = []
    for part in parts:
        _check_repeats(part, positions, warnings)
    return warnings


def _check_durations(
    part: ParsedJianpuPart,
    positions: _TextPositionIndex,
    excluded_ranges: list[tuple[int, int]],
    diagnostics: list[SyntaxDiagnostic],
) -> None:
    measure_scope_start: int | None = None
    for measure_index, measure in enumerate(part.score.measures, start=1):
        previous_end = measure_scope_start
        if measure.source_end_utf16 is not None:
            measure_scope_start = measure.source_end_utf16
        if not measure.validation_errors:
            continue
        start = measure.source_start_utf16
        end = measure.source_end_utf16
        if start is None or end is None:
            continue
        scope_start = _scope_start(positions, start, previous_end)
        if _excluded(scope_start, end, excluded_ranges):
            continue
        line, column = positions.line_column(start)
        measure_number = (
            part.measure_number_base + (measure.display_number or measure_index) - 1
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


def _check_repeats(
    part: ParsedJianpuPart,
    positions: _TextPositionIndex,
    warnings: list[SyntaxDiagnostic],
) -> None:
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
                    message=msg("diagnostic.nestedRepeat"),
                    line=line,
                    column=column,
                    start=start,
                    end=end,
                    severity="warning",
                    measure=str(number),
                )
            )


def _scope_start(
    positions: _TextPositionIndex, start: int, previous_end: int | None
) -> int:
    scope_start = (
        previous_end if previous_end is not None else positions.line_start(start)
    )
    return scope_start


def _excluded(
    scope_start: int, end: int, excluded_ranges: list[tuple[int, int]]
) -> bool:
    return any(
        scope_start < excluded_end and end > excluded_start
        for excluded_start, excluded_end in excluded_ranges
    )
