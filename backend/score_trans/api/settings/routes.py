from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from ...exec.settings.engines import engines
from ...models.engines import EngineAction, Engines
from ...exec.settings.actions import SettingsActions
from ...exec.tasks.actions import TaskActions
from ...models.settings.schemas import (
    CacheCleanupResponse,
    CacheSizeResponse,
    SettingsResponse,
    SettingsUpdateRequest,
)
from ..dependencies import get_settings_actions, get_task_actions

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("", response_model=SettingsResponse)
async def get_settings(
    ocr_provider: str | None = None,
    ai_provider: str | None = None,
    assistant_provider: str | None = None,
    actions: SettingsActions = Depends(get_settings_actions),
) -> SettingsResponse:
    return await asyncio.to_thread(
        actions.get_settings,
        ocr_provider=ocr_provider,
        ai_provider=ai_provider,
        assistant_provider=assistant_provider,
    )


@router.put("", response_model=SettingsResponse)
async def update_settings(
    req: SettingsUpdateRequest,
    tasks: TaskActions = Depends(get_task_actions),
    actions: SettingsActions = Depends(get_settings_actions),
) -> SettingsResponse:
    return await actions.apply_settings(req, tasks)


@router.get("/cache/size", response_model=CacheSizeResponse)
async def cache_size(
    actions: SettingsActions = Depends(get_settings_actions),
) -> CacheSizeResponse:
    return await asyncio.to_thread(actions.cache_size)


@router.delete("/cache", response_model=CacheCleanupResponse)
async def clear_cache(
    actions: SettingsActions = Depends(get_settings_actions),
    tasks: TaskActions = Depends(get_task_actions),
) -> CacheCleanupResponse:
    return await actions.clear_cache_when_idle(tasks)


@router.get("/engines")
async def engine_status() -> Engines:
    return await asyncio.to_thread(engines)


@router.post("/engines")
async def engine_action(req: EngineAction) -> Engines:
    return await asyncio.to_thread(engines, req)
