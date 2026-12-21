from __future__ import annotations

from .messages import LocalizedMessage, Param, msg, technical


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
        localized: LocalizedMessage | None = None,
    ) -> None:
        self.localized = localized
        super().__init__(message)
        self.stdout = stdout
        self.stderr = stderr


class OCRError(RuntimeError):
    """Raised when OCR provider calls or response parsing fail."""


class AITranscriptionError(RuntimeError):
    """Raised when AI score transcription calls or response parsing fail."""


class RenderError(RuntimeError):
    """Raised when score rendering cannot produce a usable output."""


class SystemHeightError(RenderError):
    """一整行谱表无法放入页面可用高度。"""


class ValidationSuperseded(Exception):
    """当前编辑请求已撤销，不能把过期诊断当成有效结果。"""


class UploadTooLargeError(ValueError):
    """Raised before persisting partial uploads."""

    def __init__(self, limit: int, filename: str | None = None) -> None:
        self.localized = (
            msg("issue.uploadFile", limit=limit, filename=filename)
            if filename
            else msg("issue.uploadLimit", limit=limit)
        )
        super().__init__(
            f"文件 {filename} 超过上传大小上限 {limit} bytes"
            if filename
            else f"请求体超过上传总大小上限 {limit} bytes"
        )


class MissingFileError(FileNotFoundError):
    def __init__(self, file_id: str, kind: str = "") -> None:
        self.localized = msg("issue.fileId", id=file_id)
        super().__init__(f"{kind}文件不存在：{file_id}")


class CodedValidationError(ValueError):
    """A validation error carrying a stable machine-readable code.

    The API layer registers a dedicated handler for this class so subclasses
    are dispatched ahead of plain ``ValueError`` (Starlette walks the MRO) and
    produce ``{"error", "stage": "validation", "code"}`` responses.
    """

    localized: LocalizedMessage | None = None
    error_code: str = ""
    source_page: int | None = None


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


def failure(exc: Exception, stage: str = "") -> LocalizedMessage:
    from xml.etree.ElementTree import ParseError

    current: BaseException | None = exc
    location: dict[str, Param] = {}
    visited: set[int] = set()
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        if page := getattr(current, "source_page", None):
            location["sourcePage"] = page
        if (
            (token := getattr(current, "token", None)) is not None
            and hasattr(token, "line")
            and hasattr(token, "column")
        ):
            location.update(line=token.line, column=token.column)
        ref = getattr(current, "localized", None)
        if isinstance(ref, LocalizedMessage):
            return ref.model_copy(update={"params": {**ref.params, **location}})
        if isinstance(current, ParseError):
            line, column = getattr(current, "position", (1, 1))
            return LocalizedMessage(
                key="issue.xml",
                params={"line": line, "column": column},
                detail=str(current),
            )
        current = current.__cause__
    for kind, key in [
        (ExternalToolError, "issue.omr"),
        (OCRError, "issue.ocr"),
        (AITranscriptionError, "issue.ai"),
        (RenderError, "issue.render"),
    ]:
        if isinstance(exc, kind):
            return technical(key, str(exc))
    category = getattr(exc, "error_code", "") or stage
    keys = {
        "no_playable_notes": "issue.noNotes",
        "jianpu_syntax": "issue.syntax",
        "jianpu_measure_count": "issue.measures",
        "history_write_conflict": "issue.history",
        "audiveris": "issue.omr",
        "ocr": "issue.ocr",
        "ai": "issue.ai",
        "render": "issue.render",
        "upload": "issue.upload",
        "validation": "issue.validation",
        "files": "issue.file",
    }
    return LocalizedMessage(
        key=keys.get(category, "issue.operation"), params=location, detail=str(exc)
    )


class UserInputError(ValueError):
    def __init__(self, localized: LocalizedMessage, message: str) -> None:
        self.localized = localized
        super().__init__(message)
