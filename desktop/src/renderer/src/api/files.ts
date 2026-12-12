import {
  apiFailure,
  apiFetch,
  apiSuccess,
  sendForm,
  type UploadEvents,
  type ApiResult,
} from './client'
import type { UploadResponse } from '../models/types'

export type ImageRotationDirection = 'left' | 'right'

export const filesApi = {
  upload(file: File, events: UploadEvents): Promise<ApiResult<UploadResponse>> {
    const body = new FormData()
    body.append('file', file)
    return sendForm('/files/upload', body, events)
  },

  async existsMany(fileIds: string[]): Promise<ApiResult<Record<string, boolean>>> {
    const uniqueIds = [...new Set(fileIds.filter(Boolean))]
    if (!uniqueIds.length) return apiSuccess({})
    const response = await apiFetch<{ files: Record<string, boolean> }>('/files/exists', {
      method: 'POST',
      json: { file_ids: uniqueIds },
    })
    if (response.error) return apiFailure(response.error)
    return apiSuccess(response.data.files)
  },

  rotate(fileId: string, direction: ImageRotationDirection): Promise<ApiResult<UploadResponse>> {
    return apiFetch(`/files/${encodeURIComponent(fileId)}/rotate`, { method: 'POST', json: { direction } })
  },
}
