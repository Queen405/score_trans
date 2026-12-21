"""统一 HTTP 失败响应，保留原有阶段、错误码与本地化消息。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import TypeVar

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from ..models.common.errors import (
    AITranscriptionError,
    CodedValidationError,
    ExternalToolError,
    OCRError,
    RenderError,
    UploadTooLargeError,
    failure,
)

T = TypeVar("T")


def require_found(value: T | None, detail: str) -> T:
    if value is None:
        raise HTTPException(status_code=404, detail=detail)
    return value


def preview_image(content: bytes, width: int, height: int) -> Response:
    return Response(
        content,
        media_type="image/png",
        headers={
            "Cache-Control": "private, no-store",
            "X-Image-Width": str(width),
            "X-Image-Height": str(height),
        },
    )


def _error_handler(
    status: int, stage: str
) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
    async def respond(request: Request, exc: Exception) -> JSONResponse:
        body: dict[str, object] = {
            "error": failure(exc, stage).model_dump(exclude_none=True),
            "stage": stage,
        }
        if isinstance(exc, CodedValidationError):
            body["code"] = exc.error_code
        return JSONResponse(status_code=status, content=body)

    return respond


def register_errors(app: FastAPI) -> None:
    for exception, status, stage in (
        (ExternalToolError, 502, "audiveris"),
        (OCRError, 502, "ocr"),
        (AITranscriptionError, 502, "ai"),
        (RenderError, 500, "render"),
        (UploadTooLargeError, 413, "upload"),
        (CodedValidationError, 400, "validation"),
        (ValueError, 400, "validation"),
        (FileNotFoundError, 404, "files"),
    ):
        app.exception_handler(exception)(_error_handler(status, stage))
