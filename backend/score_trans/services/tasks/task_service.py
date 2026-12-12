from __future__ import annotations

import asyncio
import logging
import math
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

from ...dao.tasks.task_dao import TaskDao
from ...models.common.messages import LocalizedMessage, msg
from ...models.tasks.entities import TaskProgress, TaskStatus
from ...models.tasks.schemas import TaskBatchStatusResponse, TaskStatusEvent

DEFAULT_TASK_TTL_SECONDS = 3600.0
DEFAULT_SUBSCRIBER_QUEUE_SIZE = 128

_logger = logging.getLogger(__name__)


def status_event(progress: TaskProgress) -> TaskStatusEvent:
    return TaskStatusEvent(
        task_id=progress.task_id,
        status=progress.status.value,
        stage=progress.stage,
        percent=progress.percent,
        message=progress.message,
        error=progress.error,
        updated_at=progress.updated_at,
    )


def _sse_event(progress: TaskProgress) -> str:
    return "data: " + status_event(progress).model_dump_json() + "\n\n"


class TaskManager:
    """Manages background tasks with SSE progress streaming, SQLite persistence, and global event broadcasting."""

    def __init__(
        self,
        *,
        terminal_ttl_seconds: float = DEFAULT_TASK_TTL_SECONDS,
        subscriber_queue_size: int = DEFAULT_SUBSCRIBER_QUEUE_SIZE,
        time_func=time.time,
        dao: TaskDao | None = None,
    ) -> None:
        if subscriber_queue_size <= 0:
            raise ValueError("subscriber_queue_size 必须大于 0")
        self._tasks: dict[str, TaskProgress] = {}
        self._terminal_ttl_seconds = terminal_ttl_seconds
        self._time = time_func
        self._dao = dao or TaskDao()
        self._subscriber_queue_size = subscriber_queue_size
        # Global broadcast channel for all task state changes
        self._subscribers: list[asyncio.Queue[str]] = []
        self._maintenance = asyncio.Lock()
        self._last_write: dict[str, float] = {}
        self._recover_tasks()

    def _recover_tasks(self) -> None:
        """Recover non-expired tasks from SQLite on startup."""
        try:
            now = self._time()
            self._dao.delete_expired(now)
            active = self._dao.load_active(now)
            for progress in active:
                if progress.status not in (TaskStatus.COMPLETED, TaskStatus.FAILED):
                    message = msg("progress.restart")
                    progress.status = TaskStatus.FAILED
                    progress.message = message
                    progress.error = message
                    progress.updated_at = now
                    progress.expires_at = now + self._terminal_ttl_seconds
                    self._persist(progress)
                self._tasks[progress.task_id] = progress
            if active:
                _logger.info("Recovered %d task(s) from SQLite", len(active))
        except Exception:
            _logger.warning("Failed to recover tasks from SQLite", exc_info=True)

    @asynccontextmanager
    async def cache_maintenance(self) -> AsyncGenerator[None, None]:
        """清理时暂停注册新任务。排队中的 OMR 也持有输入文件。"""
        async with self._maintenance:
            if any(
                task.status in (TaskStatus.PENDING, TaskStatus.RUNNING)
                for task in self._tasks.values()
            ):
                raise ValueError("识别任务尚未结束，请稍后清理缓存")
            yield

    async def create_task(self) -> str:
        async with self._maintenance:
            await self.cleanup_expired()
            task_id = uuid.uuid4().hex[:12]
            now = self._time()
            progress = TaskProgress(task_id=task_id, created_at=now, updated_at=now)
            self._tasks[task_id] = progress
        await asyncio.to_thread(self._persist, progress)
        self._broadcast(progress)
        return task_id

    async def get_detail(self, task_id: str) -> TaskProgress | None:
        progress = self._tasks.get(task_id)
        if progress is None:
            progress = await asyncio.to_thread(self._dao.load, task_id)
        if progress is None or (
            progress.expires_at is not None and progress.expires_at <= self._time()
        ):
            return None
        return replace(progress)

    async def batch_status(self, task_ids: list[str]) -> TaskBatchStatusResponse:
        ids = list(dict.fromkeys(task_ids))
        now = self._time()
        statuses = {}
        for task_id in ids:
            progress = self._tasks.get(task_id)
            if progress is not None and (
                progress.expires_at is None or progress.expires_at > now
            ):
                statuses[task_id] = status_event(progress)
        missing = [task_id for task_id in ids if task_id not in statuses]
        if missing:
            for item in await asyncio.to_thread(self._dao.load_statuses, missing, now):
                statuses[item.task_id] = item
        return TaskBatchStatusResponse(
            statuses=[statuses[task_id] for task_id in ids if task_id in statuses],
            missing_task_ids=[task_id for task_id in ids if task_id not in statuses],
        )

    async def update(self, task_id: str, **kwargs: Any) -> None:
        previous = self._tasks.get(task_id)
        if previous is None or previous.status in (
            TaskStatus.COMPLETED,
            TaskStatus.FAILED,
        ):
            return
        status = TaskStatus(kwargs.get("status", previous.status))
        if previous.status == TaskStatus.RUNNING and status == TaskStatus.PENDING:
            return
        now = self._time()
        kwargs["status"] = status
        progress = replace(previous, **kwargs)
        progress.updated_at = max(now, math.nextafter(previous.updated_at, math.inf))
        terminal = status in (TaskStatus.COMPLETED, TaskStatus.FAILED)
        if terminal:
            progress.expires_at = now + self._terminal_ttl_seconds
        # 事件循环内先发布不可变快照，迟到的线程只能写入自己的版本。
        self._tasks[task_id] = progress
        if (
            terminal
            or status != previous.status
            or now - self._last_write.get(task_id, -math.inf) >= 0.25
        ):
            self._last_write[task_id] = now
            await asyncio.to_thread(self._persist, progress)
        if self._tasks.get(task_id) is progress:
            self._broadcast(progress)

    async def complete(self, task_id: str, result: dict[str, Any]) -> None:
        await self.update(
            task_id,
            status=TaskStatus.COMPLETED,
            percent=100,
            message=msg("progress.taskDone"),
            result=result,
        )

    async def fail(self, task_id: str, error: LocalizedMessage) -> None:
        await self.update(task_id, status=TaskStatus.FAILED, error=error, message=error)

    async def global_events(self) -> AsyncGenerator[str, None]:
        """Yield SSE events for ALL task state changes. Used by the frontend for real-time updates."""
        sub: asyncio.Queue[str] = asyncio.Queue(maxsize=self._subscriber_queue_size)
        self._subscribers.append(sub)
        try:
            # Send initial snapshot of all active tasks
            for progress in list(self._tasks.values()):
                if progress.expires_at is None or progress.expires_at > self._time():
                    yield _sse_event(progress)
            # Then stream live updates
            while True:
                try:
                    event = await asyncio.wait_for(sub.get(), timeout=5)
                    yield event
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            self._remove_subscriber(sub)

    async def cleanup_expired(self) -> int:
        now = self._time()
        expired = [
            task_id
            for task_id, progress in self._tasks.items()
            if progress.expires_at is not None and progress.expires_at <= now
        ]
        for task_id in expired:
            self._tasks.pop(task_id, None)
            self._last_write.pop(task_id, None)
        if expired:
            await asyncio.to_thread(self._dao.delete_expired, now)
        return len(expired)

    def _persist(self, progress: TaskProgress) -> None:
        """Persist task state to SQLite (best-effort)."""
        try:
            self._dao.save(progress)
        except Exception:
            _logger.warning(
                "Failed to persist task %s", progress.task_id, exc_info=True
            )

    def _broadcast(self, progress: TaskProgress) -> None:
        """Push a task event to all global SSE subscribers."""
        if not self._subscribers:
            return
        event = _sse_event(progress)
        for sub in self._subscribers:
            try:
                sub.put_nowait(event)
            except asyncio.QueueFull:
                try:
                    sub.get_nowait()
                except asyncio.QueueEmpty:
                    pass
                try:
                    sub.put_nowait(event)
                except asyncio.QueueFull:
                    pass

    def _remove_subscriber(self, sub: asyncio.Queue[str]) -> None:
        try:
            self._subscribers.remove(sub)
        except ValueError:
            pass
