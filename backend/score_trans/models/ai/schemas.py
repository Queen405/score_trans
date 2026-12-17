from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ReviewCrop(BaseModel):
    original_png: str = Field(
        pattern=r"^data:image/png;base64,[a-zA-Z0-9+/]+=*$", max_length=8000000
    )
    overlay_png: str = Field(
        pattern=r"^data:image/png;base64,[a-zA-Z0-9+/]+=*$", max_length=8000000
    )
    part_id: str = Field(min_length=1, max_length=128)
    number: str = Field(min_length=1, max_length=32)
    offsets: list[int] = Field(min_length=1, max_length=4096)


class ReviewSource(BaseModel):
    working_musicxml: str = Field(default="", max_length=16000000)
    musicxml_file_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    document: str = Field(min_length=1, max_length=4000000)


class AiMeasureReviewRequest(ReviewSource, ReviewCrop):
    """Single measure input for the vision service."""

    thinking: bool = True


class ReviewSubmission(ReviewSource):
    run_id: str = Field(pattern=r"^[a-f0-9-]{36}$")
    measures: list[ReviewCrop] = Field(min_length=1, max_length=2048)


class AiMeasureReviewResponse(BaseModel):
    start: int
    original_text: str
    result: str


class ReviewResult(BaseModel):
    kind: Literal["review"] = "review"
    rows: list[AiMeasureReviewResponse]


class AiChatMessageResponse(BaseModel):
    id: int
    session_id: str
    role: str
    content: str
    created_at: str


class AiChatSessionResponse(BaseModel):
    id: str
    title: str
    created_at: str
    updated_at: str


class AiChatSessionCreateRequest(BaseModel):
    title: str | None = None


class AiChatRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: str | None = None
    jianpu_text: str | None = None
    workspace_page_number: int | None = Field(default=None, ge=1)
    enable_thinking: bool | None = None
