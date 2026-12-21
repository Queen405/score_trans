from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from ...models.common.errors import ValidationSuperseded
from ...models.common.messages import msg
from ...models.syntax.schemas import (
    SyntaxDiagnostic,
    SyntaxValidateRequest,
    SyntaxValidateResponse,
)
from ...services.settings.settings_service import SettingsService
from ...services.syntax.editor_queue import EditorValidationQueue
from ...services.syntax.validator import SyntaxValidator

MAX_DIAGNOSTICS = 1000
TRUNCATED_MARKER_ID = "syntax-warning-truncated"


class SyntaxActions:
    def __init__(
        self,
        validator: SyntaxValidator | None = None,
        settings: SettingsService | None = None,
    ) -> None:
        self.validator = validator or SyntaxValidator()
        self.settings = settings or SettingsService()
        self._editors = EditorValidationQueue()

    async def validate(
        self,
        req: SyntaxValidateRequest,
        wait_disconnect: Callable[[], Coroutine[Any, Any, None]],
    ) -> SyntaxValidateResponse:
        if req.purpose == "publication" or req.editor_session_id is None:
            return await asyncio.to_thread(self._validate, req)
        work = asyncio.create_task(
            self._editors.submit(
                req.editor_session_id, lambda check: self._validate(req, check)
            )
        )
        disconnect = asyncio.create_task(wait_disconnect())
        try:
            await asyncio.wait((work, disconnect), return_when=asyncio.FIRST_COMPLETED)
            result = work.result() if work.done() else None
            if result is None:
                raise ValidationSuperseded
            return result
        finally:
            work.cancel()
            disconnect.cancel()
            await asyncio.gather(work, disconnect, return_exceptions=True)

    def _validate(
        self, req: SyntaxValidateRequest, checkpoint: Callable[[], None] | None = None
    ) -> SyntaxValidateResponse:
        diagnostics, lyrics, lyric_warnings = self.validator.validate_document(
            req.jianpu_text,
            checkpoint=checkpoint,
            check_measure_durations=(
                req.purpose == "publication"
                or self.settings.get_bool("jianpu_measure_duration_check", True)
            ),
        )
        known_ids = {item.id for item in diagnostics}
        diagnostics.extend(item for item in lyric_warnings if item.id not in known_ids)
        if len(diagnostics) > MAX_DIAGNOSTICS:
            if req.purpose == "publication":
                diagnostics.sort(key=lambda item: item.severity != "error")
            diagnostics = [
                *diagnostics[: MAX_DIAGNOSTICS - 1],
                SyntaxDiagnostic(
                    id=TRUNCATED_MARKER_ID,
                    message=msg("diagnostic.truncated", count=MAX_DIAGNOSTICS - 1),
                    line=diagnostics[MAX_DIAGNOSTICS - 1].line,
                    column=diagnostics[MAX_DIAGNOSTICS - 1].column,
                    start=diagnostics[MAX_DIAGNOSTICS - 1].start,
                    end=diagnostics[MAX_DIAGNOSTICS - 1].end,
                    severity="warning",
                ),
            ]
        return SyntaxValidateResponse(diagnostics=diagnostics, lyrics=lyrics)
