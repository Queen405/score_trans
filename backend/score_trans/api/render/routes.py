from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends

from ..dependencies import get_render_actions
from ...exec.render.actions import RenderActions
from ...models.render.navigation import PageNavigation, PageNavigationRequest
from ...models.render.schemas import (
    BatchMeasurePreviewRequest,
    BatchMeasurePreviewResponse,
    MeasureEditIndexRequest,
    MeasureEditIndexResponse,
    BatchRenderRequest,
    BatchRenderResponse,
    FinalRenderRequest,
    FinalRenderResponse,
    NormalizeJianpuTextRequest,
    NormalizeJianpuTextResponse,
    PreservingLayoutRequest,
    PreservingLayoutResponse,
    RenderJianpuSvgRequest,
    RenderJianpuSvgResponse,
    RenderJianpuTextSvgRequest,
    RenderJianpuTextSvgResponse,
    LiveJianpuSvgRequest,
    LiveJianpuSvgResponse,
)

router = APIRouter(prefix="/render", tags=["render"])


@router.post("/page-navigation", response_model=list[PageNavigation])
async def page_navigation(
    req: PageNavigationRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> list[PageNavigation]:
    return await asyncio.to_thread(actions.page_navigation, req)


@router.post("/jianpu-svg", response_model=RenderJianpuSvgResponse)
async def render_jianpu_svg(
    req: RenderJianpuSvgRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> RenderJianpuSvgResponse:
    return await asyncio.to_thread(actions.render_jianpu_svg, req)


@router.post("/jianpu-text-svg", response_model=RenderJianpuTextSvgResponse)
async def render_jianpu_text_svg(
    req: RenderJianpuTextSvgRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> RenderJianpuTextSvgResponse:
    return await asyncio.to_thread(actions.render_jianpu_text_svg, req)


@router.post("/jianpu-live-svg", response_model=LiveJianpuSvgResponse)
async def render_live_jianpu_svg(
    req: LiveJianpuSvgRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> LiveJianpuSvgResponse:
    return await asyncio.to_thread(actions.render_live_jianpu_svg, req)


@router.post("/normalize-jianpu-text", response_model=NormalizeJianpuTextResponse)
async def normalize_jianpu_text_route(
    req: NormalizeJianpuTextRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> NormalizeJianpuTextResponse:
    return await asyncio.to_thread(actions.normalize_jianpu_text, req)


@router.post("/batch-a4", response_model=BatchRenderResponse)
async def render_batch_a4(
    req: BatchRenderRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> BatchRenderResponse:
    return await asyncio.to_thread(actions.render_batch_a4, req)


@router.post("/measure-edit-index", response_model=MeasureEditIndexResponse)
async def measure_edit_index(
    req: MeasureEditIndexRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> MeasureEditIndexResponse:
    return await asyncio.to_thread(actions.measure_edit_index, req)


@router.post("/batch-measure-preview", response_model=BatchMeasurePreviewResponse)
async def render_batch_measure_preview(
    req: BatchMeasurePreviewRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> BatchMeasurePreviewResponse:
    return await asyncio.to_thread(actions.render_batch_measure_preview, req)


@router.post("/preserving-layout", response_model=PreservingLayoutResponse)
async def render_preserving_layout(
    req: PreservingLayoutRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> PreservingLayoutResponse:
    return await asyncio.to_thread(actions.render_preserving_layout, req)


@router.post("/final-output", response_model=FinalRenderResponse)
async def render_final_output(
    req: FinalRenderRequest,
    actions: RenderActions = Depends(get_render_actions),
) -> FinalRenderResponse:
    return await asyncio.to_thread(actions.render_final_output, req)
