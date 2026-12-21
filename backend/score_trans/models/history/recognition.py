from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from ..common.messages import LocalizedMessage

RecognitionEngine = Literal["omr", "ai"]
RecognitionStatus = Literal["queued", "running", "waiting", "saved", "failed"]
RecognitionPhase = Literal["transcribing", "saving", "failed"]


class RecognitionEvent(BaseModel):
    id: int
    task_id: str
    batch_id: int
    page_id: int
    page_number: int
    file_name: str
    engine: RecognitionEngine
    time: float
    status: RecognitionStatus
    stage: str
    message: LocalizedMessage
    progress: int | None = None
    has_overlay: bool = False


class RecognitionFeed(BaseModel):
    cursor: int
    events: list[RecognitionEvent]


class RecognitionPhaseRequest(BaseModel):
    phase: RecognitionPhase
