from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from ...exec.correct.actions import CorrectActions
from ...models.correct.measure_region import MeasureRegion
from ...models.correct.schemas import (
    CorrectionRequest,
    CorrectionResponse,
    EntitiesResponse,
)
from ..dependencies import get_correct_actions

router = APIRouter(prefix="/correct", tags=["correct"])


@router.get("/measure-regions")
async def measure_regions(
    omr_file_id: str,
    actions: CorrectActions = Depends(get_correct_actions),
) -> list[MeasureRegion]:
    return await asyncio.to_thread(actions.measure_regions, omr_file_id)


@router.get("/entities", response_model=EntitiesResponse)
async def get_entities(
    omr_file_id: str,
    source_map_file_id: str,
    actions: CorrectActions = Depends(get_correct_actions),
) -> EntitiesResponse:
    return await asyncio.to_thread(
        actions.get_entities, omr_file_id, source_map_file_id
    )


@router.post("/apply", response_model=CorrectionResponse)
async def apply_corrections(
    req: CorrectionRequest,
    actions: CorrectActions = Depends(get_correct_actions),
) -> CorrectionResponse:
    return await asyncio.to_thread(actions.apply_corrections, req)
