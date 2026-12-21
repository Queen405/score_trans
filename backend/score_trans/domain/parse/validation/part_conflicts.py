from __future__ import annotations
from collections.abc import Iterator
from ....models.syntax.schemas import (
    SyntaxDiagnostic,
)
from ..notation_types import (
    JianpuSyntaxError,
    ParsedJianpuPart,
    _Token,
)
from ..document.part_checks import (
    _validate_part_ending_houses,
    _validate_part_measure_counts,
)


def _part_conflicts(
    text: str, parts: list[ParsedJianpuPart], tokens: list[_Token]
) -> Iterator[SyntaxDiagnostic]:
    try:
        _validate_part_ending_houses(text, parts, tokens)
    except JianpuSyntaxError as exc:
        yield exc.diagnostic()
    try:
        _validate_part_measure_counts(text, parts)
    except JianpuSyntaxError as exc:
        yield exc.diagnostic()


def _merge_conflicts(
    conflicts: Iterator[SyntaxDiagnostic],
    diagnostics: list[SyntaxDiagnostic],
    check_measure_durations: bool,
) -> SyntaxDiagnostic | None:
    for diagnostic in conflicts:
        if not check_measure_durations:
            return diagnostic
        if not any(item.id == diagnostic.id for item in diagnostics):
            diagnostics.append(diagnostic)
    return None
