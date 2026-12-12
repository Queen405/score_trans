from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from typing import Any

from ...models.common.errors import failure
from ...models.common.messages import LocalizedMessage, msg
from ...models.tasks.entities import ProgressCallback, TaskStatus
from ...services.settings.settings_service import SettingsService
from .actions import TaskActions
from .recognition import RecognitionTrace

SyncTask = Callable[[ProgressCallback], Any]


class OmrTaskLimiter:
    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._active = 0
        self._capacity_changed = asyncio.Condition()

    async def set_limit(self, limit: int) -> None:
        async with self._capacity_changed:
            self._limit = limit
            self._capacity_changed.notify_all()

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        async with self._capacity_changed:
            await self._capacity_changed.wait_for(lambda: self._active < self._limit)
            self._active += 1
        try:
            yield
        finally:
            async with self._capacity_changed:
                self._active -= 1
                self._capacity_changed.notify_all()


def schedule_omr_task(
    app: Any,
    task_id: str,
    tasks: TaskActions,
    action: SyncTask,
    settings: SettingsService,
    trace: RecognitionTrace | None = None,
) -> asyncio.Task[None]:
    limiter = getattr(app.state, "omr_limiter", None)
    if limiter is None:
        limiter = OmrTaskLimiter(settings.omr_max_parallel_pages())
        app.state.omr_limiter = limiter
    return schedule_background_task(
        app,
        task_id,
        run_sync_task(task_id, tasks, action, omr_limiter=limiter, trace=trace),
    )


def schedule_background_task(
    app: Any, task_id: str, coro: Coroutine[Any, Any, None]
) -> asyncio.Task[None]:
    background_tasks = getattr(app.state, "background_tasks", None)
    if background_tasks is None:
        coro.close()
        raise RuntimeError("Background task registry is not initialized")
    if not getattr(app.state, "accepting_background_tasks", True):
        coro.close()
        raise RuntimeError("Application is shutting down; background tasks are closed")

    task = asyncio.create_task(coro, name=f"score-trans:{task_id}")
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)
    return task


async def run_sync_task(
    task_id: str,
    tasks: TaskActions,
    action: SyncTask,
    *,
    omr_limiter: OmrTaskLimiter | None = None,
    trace: RecognitionTrace | None = None,
) -> None:
    loop = asyncio.get_running_loop()
    cancelled = threading.Event()

    def progress(stage: str, percent: int, message: LocalizedMessage) -> None:
        if cancelled.is_set():
            return
        if trace is not None:
            trace.record(
                "running", stage, message, progress=percent if percent >= 0 else None
            )
        future = asyncio.run_coroutine_threadsafe(
            tasks.update(
                task_id,
                status=TaskStatus.RUNNING,
                stage=stage,
                **({"percent": min(99, int(percent))} if percent >= 0 else {}),
                message=message,
            ),
            loop,
        )
        try:
            future.result(timeout=5)
        except Exception:
            return

    async def execute() -> Any:
        await tasks.start(task_id)
        if trace is not None:
            await asyncio.to_thread(
                trace.record, "running", "start", msg("progress.start")
            )
        return await asyncio.to_thread(action, progress)

    try:
        if omr_limiter is not None:
            async with omr_limiter.slot():
                result = await execute()
        else:
            result = await execute()
    except asyncio.CancelledError:
        cancelled.set()
        if trace is not None:
            await asyncio.to_thread(
                trace.record, "failed", "interrupted", msg("progress.interrupted")
            )
        await tasks.fail(task_id, msg("progress.shutdown"))
        raise
    except Exception as exc:
        if trace is not None:
            await asyncio.to_thread(
                trace.record, "failed", "failed", msg("progress.failed")
            )
        await tasks.fail(task_id, failure(exc, trace.engine if trace else "task"))
        return

    if trace is not None:
        message = (
            msg("progress.wait") if trace.engine == "omr" else msg("progress.waitAi")
        )
        await asyncio.to_thread(trace.record, "waiting", "engine_done", message)
    await tasks.complete(task_id, _result_to_dict(result))


def _result_to_dict(result: Any) -> dict[str, Any]:
    if hasattr(result, "model_dump"):
        return result.model_dump(exclude_none=True)
    if hasattr(result, "dict"):
        return result.dict(exclude_none=True)
    if isinstance(result, dict):
        return result
    return {"value": result}
