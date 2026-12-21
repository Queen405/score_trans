from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile

from ...exec.pipeline.actions import PipelineActions
from ...exec.tasks.actions import TaskActions
from ...models.pipeline.schemas import PipelineByFileIdRequest
from ...models.tasks.schemas import TaskSubmitResponse
from ..dependencies import get_pipeline_actions, get_task_actions
from .form import PipelineForm

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


@router.post("/by-file-id", response_model=TaskSubmitResponse)
async def run_pipeline_by_file_id(
    req: PipelineByFileIdRequest,
    actions: PipelineActions = Depends(get_pipeline_actions),
    tasks: TaskActions = Depends(get_task_actions),
) -> TaskSubmitResponse:
    return await actions.submit_pipeline_task_by_file_id(req, tasks=tasks)


@router.post("", response_model=TaskSubmitResponse)
async def run_pipeline(
    file: UploadFile = File(...),
    form: PipelineForm = Depends(),
    actions: PipelineActions = Depends(get_pipeline_actions),
    tasks: TaskActions = Depends(get_task_actions),
) -> TaskSubmitResponse:
    return await actions.submit_pipeline_task(file, form.options(), tasks=tasks)
