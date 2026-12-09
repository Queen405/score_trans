import { apiFetch, type ApiResult } from './client'

import type {
  LiveJianpuSvgRequest,
  LiveJianpuSvgResponse,
  BatchRenderRequest,
  BatchRenderResponse,
  BatchMeasurePreviewRequest,
  BatchMeasurePreviewResponse,
  RenderJianpuSvgRequest,
  RenderJianpuSvgResponse,
  RenderJianpuTextSvgRequest,
  RenderJianpuTextSvgResponse,
  NormalizeJianpuTextRequest,
  NormalizeJianpuTextResponse,
  FinalOutputRequest,
  FinalOutputResponse,
} from '../models/contracts'
import type { components } from '../models/openapi'

export type MeasureEditBox = components['schemas']['MeasureEditBox']
type MeasureEditIndexRequest = components['schemas']['MeasureEditIndexRequest']
type MeasureEditIndexResponse = components['schemas']['MeasureEditIndexResponse']

export type PageNavigation = components['schemas']['PageNavigation']

export const renderApi = {
  pageNavigation(svgFileIds: string[], signal: AbortSignal): Promise<ApiResult<PageNavigation[]>> {
    return apiFetch('/render/page-navigation', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ svg_file_ids: svgFileIds, build_missing: true }),
      signal,
    })
  },

  jianpuSvg(req: RenderJianpuSvgRequest, signal?: AbortSignal): Promise<ApiResult<RenderJianpuSvgResponse>> {
    return apiFetch('/render/jianpu-svg', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
      signal,
    })
  },

  jianpuTextSvg(req: RenderJianpuTextSvgRequest, signal?: AbortSignal): Promise<ApiResult<RenderJianpuTextSvgResponse>> {
    return apiFetch('/render/jianpu-text-svg', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
      signal,
    })
  },

  finalOutput(req: FinalOutputRequest, signal?: AbortSignal): Promise<ApiResult<FinalOutputResponse>> {
    return apiFetch('/render/final-output', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
      signal,
    })
  },

  batchA4(req: BatchRenderRequest, signal?: AbortSignal): Promise<ApiResult<BatchRenderResponse>> {
    return apiFetch('/render/batch-a4', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
      signal,
    })
  },

  measureEditIndex(req: MeasureEditIndexRequest, signal: AbortSignal): Promise<ApiResult<MeasureEditIndexResponse>> {
    return apiFetch('/render/measure-edit-index', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
      signal,
    })
  },

  batchMeasurePreview(req: BatchMeasurePreviewRequest, signal?: AbortSignal): Promise<ApiResult<BatchMeasurePreviewResponse>> {
    return apiFetch('/render/batch-measure-preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
      signal,
    })
  },

  liveJianpuSvg(req: LiveJianpuSvgRequest, signal?: AbortSignal): Promise<ApiResult<LiveJianpuSvgResponse>> {
    return apiFetch("/render/jianpu-live-svg", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req), signal })
  },

  normalizeJianpuText(req: NormalizeJianpuTextRequest): Promise<ApiResult<NormalizeJianpuTextResponse>> {
    return apiFetch('/render/normalize-jianpu-text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },
}
