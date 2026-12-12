from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..common.messages import LocalizedMessage


class TaskStatusEvent(BaseModel):
    task_id: str
    status: str
    stage: str
    percent: int
    updated_at: float
    message: LocalizedMessage | None = None
    error: LocalizedMessage | None = None


class TaskResultResponse(TaskStatusEvent):
    result: dict[str, Any] | None = None


class TaskBatchStatusRequest(BaseModel):
    task_ids: list[str] = Field(min_length=1, max_length=200)


class TaskBatchStatusResponse(BaseModel):
    statuses: list[TaskStatusEvent]
    missing_task_ids: list[str]


class TaskSubmitResponse(BaseModel):
    task_id: str
    status: str = "pending"
