import { apiFetch, type ApiResult } from './client'

import type {
  LiveJianpuSvgRequest,
  LiveJianpuSvgResponse,
  LiveJianpuDocumentRequest,
  LiveJianpuDocumentResponse,
  BatchRenderRequest,
  BatchRenderResponse,
  RenderJianpuSvgRequest,
  RenderJianpuSvgResponse,
  RenderJianpuTextSvgRequest,
  RenderJianpuTextSvgResponse,
  MeasurePreviewRequest,
  MeasurePreviewResponse,
  NormalizeJianpuTextRequest,
  NormalizeJianpuTextResponse,
  FinalOutputRequest,
  FinalOutputResponse,
} from '../models/types'

export const renderApi = {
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

  liveJianpuSvg(req: LiveJianpuSvgRequest, signal?: AbortSignal): Promise<ApiResult<LiveJianpuSvgResponse>> {
    return apiFetch("/render/jianpu-live-svg", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req), signal })
  },

  liveJianpuDocument(req: LiveJianpuDocumentRequest, signal?: AbortSignal): Promise<ApiResult<LiveJianpuDocumentResponse>> {
    return apiFetch("/render/jianpu-live-document", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req), signal })
  },

  measurePreview(req: MeasurePreviewRequest, signal?: AbortSignal): Promise<ApiResult<MeasurePreviewResponse>> {
    return apiFetch("/render/measure-preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(req), signal })
  },

  normalizeJianpuText(req: NormalizeJianpuTextRequest): Promise<ApiResult<NormalizeJianpuTextResponse>> {
    return apiFetch('/render/normalize-jianpu-text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },
}
