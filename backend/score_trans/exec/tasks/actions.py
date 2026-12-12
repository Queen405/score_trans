from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import AbstractAsyncContextManager

from ...models.common.messages import LocalizedMessage, msg
from ...models.tasks.entities import TaskStatus
from ...models.tasks.schemas import TaskBatchStatusResponse, TaskResultResponse
from ...services.tasks.task_service import TaskManager, status_event


class TaskActions:
    def __init__(self, manager: TaskManager | None = None) -> None:
        self.manager = manager or TaskManager()

    async def create_task(self) -> str:
        return await self.manager.create_task()

    def cache_maintenance(self) -> AbstractAsyncContextManager[None]:
        return self.manager.cache_maintenance()

    async def get_event(self, task_id: str) -> TaskResultResponse | None:
        progress = await self.manager.get_detail(task_id)
        if progress is None:
            return None
        return TaskResultResponse(
            **status_event(progress).model_dump(), result=progress.result
        )

    async def batch_status(self, task_ids: list[str]) -> TaskBatchStatusResponse:
        return await self.manager.batch_status(task_ids)

    async def update(self, task_id: str, **kwargs) -> None:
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

    def global_events(self) -> AsyncGenerator[str, None]:
        return self.manager.global_events()
