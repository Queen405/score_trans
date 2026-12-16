import { apiFetch, type ApiResult } from './client'
import type { CorrectionRequest, CorrectionResponse, EntitiesResponse, MeasureRegion } from '../models/types'

const BASE = '/correct'

export const correctApi = {
  measureRegions(omrFileId: string, signal: AbortSignal): Promise<ApiResult<MeasureRegion[]>> {
    const params = new URLSearchParams({ omr_file_id: omrFileId })
    return apiFetch(`${BASE}/measure-regions?${params}`, { signal })
  },

  getEntities(
    omrFileId: string,
    sourceMapFileId: string,
    signal?: AbortSignal,
  ): Promise<ApiResult<EntitiesResponse>> {
    const params = new URLSearchParams({
      omr_file_id: omrFileId,
      source_map_file_id: sourceMapFileId,
    })
    return apiFetch(`${BASE}/entities?${params}`, { signal })
  },

  apply(req: CorrectionRequest): Promise<ApiResult<CorrectionResponse>> {
    return apiFetch(`${BASE}/apply`, { method: 'POST', json: req })
  },
}
