from __future__ import annotations


class ExternalToolError(RuntimeError):
    """Raised when an external CLI tool fails.

    Carries optional ``stdout``/``stderr`` attributes with the raw captured
    output so callers can inspect details without it being dumped into the
    user-facing message via ``str()``.
    """

    def __init__(
        self,
        message: str,
        *,
        stdout: str | None = None,
        stderr: str | None = None,
    ) -> None:
        super().__init__(message)
        self.stdout = stdout
        self.stderr = stderr


class OCRError(RuntimeError):
    """Raised when OCR provider calls or response parsing fail."""


class AITranscriptionError(RuntimeError):
    """Raised when AI score transcription calls or response parsing fail."""


class RenderError(RuntimeError):
    """Raised when score rendering cannot produce a usable output."""


class UploadTooLargeError(ValueError):
    """Raised when an uploaded file or request exceeds its configured limit."""


class CodedValidationError(ValueError):
    """A validation error carrying a stable machine-readable code.

    The API layer registers a dedicated handler for this class so subclasses
    are dispatched ahead of plain ``ValueError`` (Starlette walks the MRO) and
    produce ``{"error", "stage": "validation", "code"}`` responses.
    """

    error_code: str = ""


class JianpuValidationError(CodedValidationError):
    """Raised when Jianpu input cannot be rendered or exported."""

    error_code = "jianpu_syntax"


class NoPlayableNotesError(CodedValidationError):
    error_code = "no_playable_notes"


class JianpuMeasureCountError(JianpuValidationError):
    """多声部之间的小节数量不一致，无法按小节对齐排版。"""

    error_code = "jianpu_measure_count"


class HistoryWriteConflict(CodedValidationError):
    error_code = "history_write_conflict"
