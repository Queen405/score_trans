from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Callable, Coroutine
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any

from ...models.common.errors import failure
from ...models.common.messages import LocalizedMessage, msg
from ...models.tasks.entities import ProgressCallback, TaskStatus
from ...models.tasks.schemas import TaskResult
from .recognition import RecognitionTrace

if TYPE_CHECKING:
    from .actions import TaskActions

SyncTask = Callable[[ProgressCallback], TaskResult]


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


class TaskRuntime:
    """同一应用中的识别请求和设置写入共享一个并发上限。"""

    def __init__(self) -> None:
        self.pending: set[asyncio.Task[None]] = set()
        self.accepting = True
        self.settings_lock = asyncio.Lock()
        self.limiter: OmrTaskLimiter | None = None

    async def omr_limit(self, initial_limit: Callable[[], int]) -> OmrTaskLimiter:
        # 首次加载与设置更新串行，避免旧值在并发写入完成后覆盖新值。
        if self.limiter is None:
            async with self.settings_lock:
                if self.limiter is None:
                    self.limiter = OmrTaskLimiter(
                        await asyncio.to_thread(initial_limit)
                    )
        return self.limiter

    def schedule(
        self, task_id: str, coro: Coroutine[Any, Any, None]
    ) -> asyncio.Task[None]:
        if not self.accepting:
            coro.close()
            raise RuntimeError(
                "Application is shutting down; background tasks are closed"
            )
        task = asyncio.create_task(coro, name=f"score-trans:{task_id}")
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)
        return task

    async def shutdown(self) -> None:
        self.accepting = False
        tracked = self.pending.copy()
        if tracked:
            try:
                await asyncio.gather(*tracked, return_exceptions=True)
            finally:
                self.pending.difference_update(tracked)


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

    async def execute() -> TaskResult:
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
        payload = result.model_dump(exclude_none=True)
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
    await tasks.complete(task_id, payload)
