import { apiFetch, type ApiResult } from './client'
import type {
  HistoryBatch,
  HistoryBatchJianpuTextUpdateRequest,
  HistoryBatchListItem,
  HistoryBatchPageOrderRequest,
  HistoryBatchRenderStateResponse,
  HistoryBatchRenderStateUpdateRequest,
  HistoryBatchSaveRequest,
  HistoryCreateRequest,
  HistoryDisplayName,
  HistoryPage,
  HistoryPageUpdateRequest,
  JianpuSnapshotItem,
} from '../models/types'
import { createKeyedAsyncQueue } from '../utils/asyncCoordination'

const pageUpdateQueue = createKeyedAsyncQueue<number>()

export const historyApi = {
  list(limit: number, beforeId?: number): Promise<ApiResult<HistoryBatchListItem[]>> {
    const query = new URLSearchParams({ limit: String(limit) })
    if (beforeId !== undefined) query.set('before_id', String(beforeId))
    return apiFetch('/history?' + query)
  },

  count(): Promise<ApiResult<number>> {
    return apiFetch('/history/count')
  },

  get(id: number, includeMusicxml = true): Promise<ApiResult<HistoryBatch>> {
    return apiFetch(`/history/${id}?include_musicxml=${includeMusicxml ? 'true' : 'false'}`)
  },

  getPage(id: number, signal?: AbortSignal): Promise<ApiResult<HistoryPage>> {
    return apiFetch(`/history/pages/${id}`, { signal })
  },

  create(req: HistoryCreateRequest): Promise<ApiResult<HistoryBatch>> {
    return apiFetch('/history', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  updatePage(id: number, req: HistoryPageUpdateRequest): Promise<ApiResult<HistoryPage>> {
    return pageUpdateQueue.enqueue(id, () =>
      apiFetch(`/history/pages/${id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(req),
      }),
    )
  },

  renameBatch(id: number, req: HistoryDisplayName): Promise<ApiResult<HistoryDisplayName>> {
    return apiFetch(`/history/${id}/name`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  renamePage(id: number, req: HistoryDisplayName): Promise<ApiResult<HistoryDisplayName>> {
    return apiFetch(`/history/pages/${id}/name`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  updateBatchJianpuText(id: number, req: HistoryBatchJianpuTextUpdateRequest): Promise<ApiResult<HistoryBatch>> {
    return apiFetch(`/history/${id}/jianpu-text`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  listJianpuSnapshots(id: number): Promise<ApiResult<JianpuSnapshotItem[]>> {
    return apiFetch(`/history/${id}/jianpu-snapshots`)
  },

  saveBatch(id: number, req: HistoryBatchSaveRequest): Promise<ApiResult<HistoryBatch>> {
    return apiFetch(`/history/${id}/save-all`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  updateRenderState(id: number, req: HistoryBatchRenderStateUpdateRequest): Promise<ApiResult<HistoryBatchRenderStateResponse>> {
    return apiFetch(`/history/${id}/render-state`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  reorderPages(id: number, req: HistoryBatchPageOrderRequest): Promise<ApiResult<HistoryBatch>> {
    return apiFetch(`/history/${id}/page-order`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(req),
    })
  },

  deleteOne(id: number): Promise<ApiResult<{ ok: boolean }>> {
    return apiFetch(`/history/${id}`, { method: 'DELETE' })
  },

  deleteAll(): Promise<ApiResult<{ deleted_count: number }>> {
    return apiFetch('/history', { method: 'DELETE' })
  },
}
