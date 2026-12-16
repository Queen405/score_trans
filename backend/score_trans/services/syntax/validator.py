from __future__ import annotations

from collections.abc import Callable

from ...domain.parse.validation.diagnostics import validate_jianpu_document
from ...models.syntax.schemas import LyricLineSummary, SyntaxDiagnostic


class SyntaxValidator:
    def validate_document(
        self,
        text: str,
        *,
        check_measure_durations: bool = False,
        checkpoint: Callable[[], None] | None = None,
    ) -> tuple[list[SyntaxDiagnostic], list[LyricLineSummary], list[SyntaxDiagnostic]]:
        return validate_jianpu_document(
            text,
            check_measure_durations=check_measure_durations,
            checkpoint=checkpoint,
        )
