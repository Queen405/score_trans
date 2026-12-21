from __future__ import annotations

import asyncio
from pathlib import Path
from threading import Event
from uuid import uuid4

from score_trans.dao.tasks.task_dao import TaskDao
from score_trans.exec.tasks.actions import TaskActions
from score_trans.models.ai.schemas import (
    AiMeasureReviewRequest,
    AiMeasureReviewResponse,
    ReviewCrop,
    ReviewSubmission,
)
from score_trans.services.tasks.task_service import TaskManager


def submission(name: str) -> ReviewSubmission:
    image = "data:image/png;base64,YQ=="
    return ReviewSubmission(
        run_id=str(uuid4()),
        document="1 | 1 |",
        musicxml_file_id=name,
        measures=[
            ReviewCrop(
                original_png=image,
                heads=[],
                part_id=name,
                number=str(n),
                offsets=[4 * n],
            )
            for n in range(2)
        ],
    )


async def drain(tasks: TaskActions) -> None:
    while tasks.runtime.pending:
        await asyncio.gather(*tasks.runtime.pending)


def test_review_round_robin_and_isolated_failure(tmp_path: Path) -> None:
    tasks = TaskActions(TaskManager(dao=TaskDao(tmp_path / "tasks.db")))
    calls: list[str] = []
    efforts: list[str] = []
    gate = Event()

    def inspect(req: AiMeasureReviewRequest) -> list[AiMeasureReviewResponse]:
        calls.append(req.part_id + req.number)
        efforts.append(req.effort)
        assert gate.wait(5)
        if req.part_id == "B":
            raise ValueError("invalid score")
        return [
            AiMeasureReviewResponse(
                status="suggestion", start=req.offsets[0], original_text="1", result="2"
            )
        ]

    async def exercise() -> None:
        a = await tasks.reviews.submit(submission("A"), inspect)
        b = await tasks.reviews.submit(submission("B"), inspect, effort="max")
        assert tasks.reviews.busy == 1
        gate.set()
        await drain(tasks)
        assert calls == ["A0", "B0", "A1"]
        assert efforts == ["high", "max", "high"]
        for task in a:
            event = await tasks.get_event(task.task_id)
            assert event and event.result and event.result.kind == "review"
        for task in b:
            event = await tasks.get_event(task.task_id)
            assert event and event.status == "failed"
        assert not tasks.reviews.runs

    asyncio.run(exercise())


def test_cancel_keeps_active_thread_slots_until_completion(tmp_path: Path) -> None:
    tasks = TaskActions(TaskManager(dao=TaskDao(tmp_path / "tasks.db")))
    started = [Event(), Event()]
    gate = Event()

    def inspect(req: AiMeasureReviewRequest) -> list[AiMeasureReviewResponse]:
        started[int(req.number)].set()
        assert gate.wait(5)
        return []

    async def exercise() -> None:
        tasks.reviews.set_limit(2)
        run = submission("X")
        submitted = await tasks.reviews.submit(run, inspect)
        for event in started:
            assert await asyncio.to_thread(event.wait, 3)
        await tasks.reviews.stop(run.run_id)
        tasks.reviews.set_limit(1)
        await tasks.reviews.submit(submission("Y"), inspect)
        assert tasks.reviews.busy == 2
        gate.set()
        await drain(tasks)
        assert tasks.reviews.busy == 0
        for task in submitted:
            result = await tasks.get_event(task.task_id)
            assert result and result.status == "failed" and result.result is None

    asyncio.run(exercise())
