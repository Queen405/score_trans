from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ...models.ai.schemas import (
    AiMeasureReviewRequest,
    AiMeasureReviewResponse,
    ReviewResult,
    ReviewSubmission,
)
from ...models.common.errors import failure
from ...models.common.messages import msg
from ...models.common.types import ReviewEffort
from ...models.tasks.schemas import TaskSubmitResponse

if TYPE_CHECKING:
    from .actions import TaskActions

Inspect = Callable[[AiMeasureReviewRequest], list[AiMeasureReviewResponse]]


@dataclass(slots=True)
class _Run:
    request: ReviewSubmission
    inspect: Inspect
    thinking: bool
    effort: ReviewEffort
    pending: deque[tuple[int, str]]
    active: set[str]


class ReviewQueue:
    """One event-loop scheduler per application. In-flight threads retain their slots until exit."""

    def __init__(self, tasks: TaskActions) -> None:
        self.tasks = tasks
        self.limit = 1
        self.busy = 0
        self.runs: dict[str, _Run] = {}
        self.ready: deque[str] = deque()
        self.last = ""

    def set_limit(self, limit: int) -> None:
        self.limit = limit
        self._dispatch()

    async def submit(
        self,
        req: ReviewSubmission,
        inspect: Inspect,
        *,
        thinking: bool = True,
        effort: ReviewEffort = "high",
    ) -> list[TaskSubmitResponse]:
        if req.run_id in self.runs:
            raise ValueError("Duplicate review")
        ids: list[str] = []
        try:
            for _ in req.measures:
                ids.append(await self.tasks.create_task())
        except BaseException:
            for task_id in ids:
                await self.tasks.fail(task_id, msg("progress.interrupted"))
            raise
        self.runs[req.run_id] = _Run(
            req, inspect, thinking, effort, deque(enumerate(ids)), set()
        )
        self.ready.append(req.run_id)
        self._dispatch()
        return [TaskSubmitResponse(task_id=i) for i in ids]

    def _dispatch(self) -> None:
        runtime = self.tasks.runtime
        while self.ready and self.busy < self.limit and runtime.accepting:
            if self.ready[0] == self.last:
                self.ready.rotate(-1)
            self.last = self.ready.popleft()
            run = self.runs[self.last]
            index, task_id = run.pending.popleft()
            if run.pending:
                self.ready.append(self.last)
            run.active.add(task_id)
            self.busy += 1
            runtime.schedule(task_id, self._execute(run, index, task_id))

    async def _execute(self, run: _Run, index: int, task_id: str) -> None:
        req = run.request
        try:
            await self.tasks.start(task_id, stage="review")
            if self.runs.get(req.run_id) is not run:
                return
            measure = AiMeasureReviewRequest(
                **req.measures[index].model_dump(),
                thinking=run.thinking,
                effort=run.effort,
                document=req.document,
                working_musicxml=req.working_musicxml,
                musicxml_file_id=req.musicxml_file_id,
            )
            rows = await asyncio.to_thread(run.inspect, measure)
            if self.runs.get(req.run_id) is run:
                await self.tasks.complete(task_id, ReviewResult(rows=rows).model_dump())
        except Exception as exc:
            if self.runs.get(req.run_id) is run:
                await self.stop(req.run_id, task_id, exc)
        finally:
            self.busy -= 1
            run.active.discard(task_id)
            if not run.pending and not run.active and self.runs.get(req.run_id) is run:
                del self.runs[req.run_id]
            self._dispatch()

    async def stop(
        self, run_id: str, failed: str = "", error: Exception | None = None
    ) -> bool:
        run = self.runs.pop(run_id, None)
        if not run:
            return False
        if run_id in self.ready:
            self.ready.remove(run_id)
        remaining = run.active.union(task_id for _, task_id in run.pending)
        if error is not None:
            await self.tasks.fail(failed, failure(error, "review"))
            remaining.discard(failed)
        for task_id in remaining:
            await self.tasks.fail(task_id, msg("progress.interrupted"))
        return True

    async def stop_all(self) -> None:
        for run_id in list(self.runs):
            await self.stop(run_id)
