from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field

from ...models.common.messages import LocalizedMessage
from ..ai.schemas import AiTranscribeResponse, ReviewResult
from ..pipeline.schemas import PipelineResponse
from ..recognize.schemas import RecognizeResponse


class TaskStatusEvent(BaseModel):
    task_id: str
    status: str
    stage: str
    percent: int
    updated_at: float
    message: LocalizedMessage | None = None
    error: LocalizedMessage | None = None


# 结果仅出现在任务详情中。进度广播和批量状态查询不携带谱面正文。
TaskResult = Annotated[
    ReviewResult | AiTranscribeResponse | PipelineResponse | RecognizeResponse,
    Field(discriminator="kind"),
]


class TaskResultResponse(TaskStatusEvent):
    result: TaskResult | None = None


class TaskBatchStatusRequest(BaseModel):
    task_ids: list[str] = Field(min_length=1, max_length=200)


class TaskBatchStatusResponse(BaseModel):
    statuses: list[TaskStatusEvent]
    missing_task_ids: list[str]


class TaskSubmitResponse(BaseModel):
    task_id: str
    status: str = "pending"
