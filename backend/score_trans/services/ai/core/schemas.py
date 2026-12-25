from __future__ import annotations

from pydantic import BaseModel, Field

from ....models.common.messages import LocalizedMessage


class VisionPageResult(BaseModel):
    title: str | None = None
    key: str | None = None
    meter: str | None = None
    tempo: str | int | None = None
    jianpu_text: str
    warnings: list[str] = Field(default_factory=list)
    confidence: float | None = Field(default=None, ge=0, le=1)
    local_warnings: list[LocalizedMessage] = Field(default_factory=list, exclude=True)
