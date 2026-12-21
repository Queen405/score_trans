from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from ..streams import status_frames
from ..dependencies import get_task_actions
from ..responses import require_found
from ...exec.tasks.actions import TaskActions
from ...models.tasks.schemas import (
    TaskBatchStatusRequest,
    TaskBatchStatusResponse,
    TaskResultResponse,
)

router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("/events")
async def global_task_events(
    actions: TaskActions = Depends(get_task_actions),
) -> StreamingResponse:
    """Global SSE stream for ALL task state changes. Frontend shares a single connection while tasks are pending."""
    return StreamingResponse(
        status_frames(actions.global_events()),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/status", response_model=TaskBatchStatusResponse)
async def batch_status(
    req: TaskBatchStatusRequest,
    actions: TaskActions = Depends(get_task_actions),
) -> TaskBatchStatusResponse:
    return await actions.batch_status(req.task_ids)


@router.get("/{task_id}", response_model=TaskResultResponse)
async def get_task(
    task_id: str,
    actions: TaskActions = Depends(get_task_actions),
) -> TaskResultResponse:
    return require_found(await actions.get_event(task_id), "Task not found")
