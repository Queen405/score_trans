from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from score_trans.models.common.types import (
    AccidentalMode,
    InstrumentProfile,
    TargetKeyOrAuto,
)


class AiTranscribeRequest(BaseModel):
    file_id: str
    target_key: TargetKeyOrAuto = "C"
    accidental_mode: AccidentalMode = "auto"
    instrument_profile: InstrumentProfile = "general"
    title: str | None = None
    render_dpi: int | None = Field(default=None, ge=72, le=400)
    max_pages: int | None = Field(default=None, ge=1, le=100)
    prompt: str | None = None
    normalize: bool = True


class AiTranscribedPage(BaseModel):
    page_index: int
    page_image_file_id: str
    page_image_filename: str
    title: str | None = None
    key: str | None = None
    meter: str | None = None
    tempo: str | int | None = None
    jianpu_text: str
    warnings: list[str] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)
    confidence: float | None = None


class AiTranscribeResponse(BaseModel):
    source_file_id: str
    source_filename: str
    target_key: str
    title: str | None = None
    merged_jianpu_text: str
    jianpu_file_id: str
    pages: list[AiTranscribedPage]
    warnings: list[str] = Field(default_factory=list)


class AiChatMessageResponse(BaseModel):
    id: int
    session_id: str
    role: str
    content: str
    created_at: str
    run_id: str | None = None


class AiChatMessagePageResponse(BaseModel):
    messages: list[AiChatMessageResponse]
    has_more: bool


class AiChatSessionResponse(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str


class AiChatSessionCreateRequest(BaseModel):
    title: str | None = None


class AiChatSelection(BaseModel):
    start: int = Field(ge=0)
    end: int = Field(ge=0)


class AiChatContextDiagnostic(BaseModel):
    id: str = Field(max_length=256)
    message: str = Field(max_length=1000)
    severity: Literal["error", "warning"] = "error"
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    line: int = Field(ge=1)
    column: int = Field(ge=1)
    measure: str | None = None


class AiWorkbenchContext(BaseModel):
    batch_id: str | None = None
    page_id: str | None = None
    page_index: int = Field(default=0, ge=0)
    page_name: str | None = Field(default=None, max_length=512)
    jianpu_text: str = Field(default="", max_length=200_000)
    text_hash: str = Field(default="", max_length=128)
    selection: AiChatSelection | None = None
    diagnostics: list[AiChatContextDiagnostic] = Field(
        default_factory=list, max_length=100
    )
    fix_existing_errors: bool = False
    locale: Literal["zh-CN", "en-US"] = "zh-CN"
    original_file_id: str | None = None
    musicxml_file_id: str | None = None
    render_file_id: str | None = None


class AiChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    session_id: str | None = None
    jianpu_text: str | None = Field(default=None, max_length=200_000)
    context: AiWorkbenchContext | None = None
    enable_thinking: bool | None = None
    client_request_id: str | None = Field(default=None, min_length=8, max_length=128)


class AiChatRunResponse(BaseModel):
    id: str
    session_id: str
    client_request_id: str
    status: str
    user_content: str
    assistant_content: str
    error: str | None
    provider: str
    model: str
    created_at: str
    updated_at: str
    completed_at: str | None
    context: AiWorkbenchContext | None = None
    context_truncated: bool = False
    duration_ms: int = 0
    usage: dict[str, int] | None = None
    repair_count: int = 0
    validation_error_count: int = 0


class AiChatResponse(BaseModel):
    session_id: str
    message: AiChatMessageResponse | None
    messages: list[AiChatMessageResponse]
    run: AiChatRunResponse | None = None
