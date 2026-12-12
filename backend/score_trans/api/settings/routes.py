from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Request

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
):
    return await asyncio.to_thread(
        actions.get_settings,
        ocr_provider=ocr_provider,
        ai_provider=ai_provider,
        assistant_provider=assistant_provider,
    )


@router.put("", response_model=SettingsResponse)
async def update_settings(
    req: SettingsUpdateRequest,
    request: Request,
    actions: SettingsActions = Depends(get_settings_actions),
):
    if req.omr_max_parallel_pages is None:
        return await asyncio.to_thread(actions.update_settings, req)

    async with request.app.state.omr_settings_lock:
        settings = await asyncio.to_thread(actions.update_settings, req)
        limiter = getattr(request.app.state, "omr_limiter", None)
        if limiter is not None:
            await limiter.set_limit(settings.omr_max_parallel_pages)
        return settings


@router.get("/cache/size", response_model=CacheSizeResponse)
async def cache_size(actions: SettingsActions = Depends(get_settings_actions)):
    return await asyncio.to_thread(actions.cache_size)


@router.delete("/cache", response_model=CacheCleanupResponse)
async def clear_cache(
    actions: SettingsActions = Depends(get_settings_actions),
    tasks: TaskActions = Depends(get_task_actions),
):
    async with tasks.cache_maintenance():
        return await asyncio.to_thread(actions.clear_cache)
