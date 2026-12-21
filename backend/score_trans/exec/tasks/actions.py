from __future__ import annotations

from collections.abc import AsyncGenerator, Callable
from typing import Any

from ...models.common.messages import LocalizedMessage, msg
from ...models.tasks.entities import TaskStatus
from ...models.tasks.schemas import (
    TaskBatchStatusResponse,
    TaskResultResponse,
    TaskStatusEvent,
)
from ...services.tasks.task_service import TaskManager, status_event
from .background import SyncTask, TaskRuntime, run_sync_task
from .recognition import RecognitionTrace
from .review_queue import ReviewQueue


class TaskActions:
    def __init__(self, manager: TaskManager | None = None) -> None:
        self.manager = manager or TaskManager()
        self.runtime = TaskRuntime()
        self.reviews = ReviewQueue(self)

    async def create_task(self) -> str:
        return await self.manager.create_task()

    async def schedule_omr(
        self,
        task_id: str,
        action: SyncTask,
        initial_limit: Callable[[], int],
        trace: RecognitionTrace | None = None,
    ) -> None:
        limiter = await self.runtime.omr_limit(initial_limit)
        self.runtime.schedule(
            task_id,
            run_sync_task(task_id, self, action, omr_limiter=limiter, trace=trace),
        )

    async def get_event(self, task_id: str) -> TaskResultResponse | None:
        progress = await self.manager.get_detail(task_id)
        if progress is None:
            return None
        return TaskResultResponse(
            **status_event(progress).model_dump(), result=progress.result
        )

    async def batch_status(self, task_ids: list[str]) -> TaskBatchStatusResponse:
        return await self.manager.batch_status(task_ids)

    async def update(self, task_id: str, **kwargs: Any) -> None:
        await self.manager.update(task_id, **kwargs)

    async def start(
        self,
        task_id: str,
        *,
        stage: str = "start",
        message: LocalizedMessage | None = None,
    ) -> None:
        await self.update(
            task_id,
            status=TaskStatus.RUNNING,
            stage=stage,
            percent=0,
            message=message or msg("progress.taskStart"),
        )

    async def complete(self, task_id: str, result: dict) -> None:
        await self.manager.complete(task_id, result)

    async def fail(self, task_id: str, error: LocalizedMessage) -> None:
        await self.manager.fail(task_id, error)

    def global_events(self) -> AsyncGenerator[TaskStatusEvent | None, None]:
        return self.manager.global_events()
