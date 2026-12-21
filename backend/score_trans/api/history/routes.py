from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse

from ...exec.history.actions import HistoryActions
from ...models.history.recognition import RecognitionFeed, RecognitionPhaseRequest
from ...models.history.schemas import (
    BatchCreateRequest,
    BatchJianpuTextUpdate,
    BatchListItem,
    BatchPageOrderRequest,
    BatchRenderStateResponse,
    BatchRenderStateUpdate,
    BatchResponse,
    BatchSaveRequest,
    DeleteAllResponse,
    HistoryDisplayName,
    JianpuSnapshotItem,
    PageResponse,
    PageUpdate,
)
from ..streams import status_frames
from ..dependencies import get_history_actions
from ..responses import require_found

router = APIRouter(prefix="/history", tags=["history"])


@router.get("/recognition", response_model=RecognitionFeed)
def recognition_feed(
    actions: HistoryActions = Depends(get_history_actions),
) -> RecognitionFeed:
    return actions.recognition.feed()


@router.get("/recognition/{task_id}/overlay/{event_id}", response_class=Response)
def recognition_overlay(
    task_id: str,
    event_id: int,
    actions: HistoryActions = Depends(get_history_actions),
) -> Response:
    image = require_found(
        actions.recognition.overlay(task_id, event_id),
        "Recognition overlay unavailable",
    )
    return Response(
        image, media_type="image/png", headers={"Cache-Control": "no-store"}
    )


@router.get("/recognition/events")
async def recognition_events(
    after: int = Query(default=0, ge=0),
    actions: HistoryActions = Depends(get_history_actions),
) -> StreamingResponse:
    return StreamingResponse(
        status_frames(actions.recognition.stream(after)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/recognition/{task_id}/phase")
def record_recognition_phase(
    task_id: str,
    req: RecognitionPhaseRequest,
    actions: HistoryActions = Depends(get_history_actions),
) -> dict[str, bool]:
    actions.recognition.record_phase(task_id, req)
    return {"ok": True}


@router.get("", response_model=list[BatchListItem])
def list_history(
    limit: int | None = Query(default=None, ge=1, le=2**63 - 1),
    before_id: int | None = Query(default=None, ge=1, le=2**63 - 1),
    actions: HistoryActions = Depends(get_history_actions),
) -> list[BatchListItem]:
    return actions.list_history(limit=limit, before_id=before_id)


@router.post("", response_model=BatchResponse, status_code=201)
def create_batch(
    req: BatchCreateRequest,
    actions: HistoryActions = Depends(get_history_actions),
) -> BatchResponse:
    return actions.create_batch(req)


@router.get("/count")
def count_history(actions: HistoryActions = Depends(get_history_actions)) -> int:
    return actions.count_batches()


@router.get("/{batch_id}", response_model=BatchResponse)
def get_history(
    batch_id: int,
    include_musicxml: bool = True,
    actions: HistoryActions = Depends(get_history_actions),
) -> BatchResponse:
    return actions.get_history(batch_id, include_musicxml=include_musicxml)


@router.get("/pages/{page_id}", response_model=PageResponse)
def get_history_page(
    page_id: int,
    actions: HistoryActions = Depends(get_history_actions),
) -> PageResponse:
    return actions.get_history_page(page_id)


@router.patch("/pages/{page_id}", response_model=PageResponse)
def update_history_page(
    page_id: int,
    req: PageUpdate,
    actions: HistoryActions = Depends(get_history_actions),
) -> PageResponse:
    return actions.update_history_page(page_id, req)


@router.patch("/{batch_id}/name")
def rename_batch(
    batch_id: int,
    req: HistoryDisplayName,
    actions: HistoryActions = Depends(get_history_actions),
) -> HistoryDisplayName:
    return actions.rename_batch(batch_id, req)


@router.patch("/pages/{page_id}/name")
def rename_page(
    page_id: int,
    req: HistoryDisplayName,
    actions: HistoryActions = Depends(get_history_actions),
) -> HistoryDisplayName:
    return actions.rename_page(page_id, req)


@router.patch("/{batch_id}/jianpu-text", response_model=BatchResponse)
def update_batch_jianpu_text(
    batch_id: int,
    req: BatchJianpuTextUpdate,
    actions: HistoryActions = Depends(get_history_actions),
) -> BatchResponse:
    return actions.update_batch_jianpu_text(batch_id, req)


@router.get("/{batch_id}/jianpu-snapshots", response_model=list[JianpuSnapshotItem])
def list_jianpu_snapshots(
    batch_id: int,
    actions: HistoryActions = Depends(get_history_actions),
) -> list[JianpuSnapshotItem]:
    return actions.list_jianpu_snapshots(batch_id)


@router.patch("/{batch_id}/save-all", response_model=BatchResponse)
def save_batch(
    batch_id: int,
    req: BatchSaveRequest,
    actions: HistoryActions = Depends(get_history_actions),
) -> BatchResponse:
    return actions.save_batch(batch_id, req)


@router.patch("/{batch_id}/render-state", response_model=BatchRenderStateResponse)
def update_batch_render_state(
    batch_id: int,
    req: BatchRenderStateUpdate,
    actions: HistoryActions = Depends(get_history_actions),
) -> BatchRenderStateResponse:
    return actions.update_batch_render_state(batch_id, req)


@router.patch("/{batch_id}/page-order", response_model=BatchResponse)
def reorder_pages(
    batch_id: int,
    req: BatchPageOrderRequest,
    actions: HistoryActions = Depends(get_history_actions),
) -> BatchResponse:
    try:
        return actions.reorder_pages(batch_id, req)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.delete("/{batch_id}")
def delete_history(
    batch_id: int,
    actions: HistoryActions = Depends(get_history_actions),
) -> dict[str, bool]:
    return actions.delete_history(batch_id)


@router.delete("", response_model=DeleteAllResponse)
def delete_all_history(
    actions: HistoryActions = Depends(get_history_actions),
) -> DeleteAllResponse:
    return actions.delete_all_history()
