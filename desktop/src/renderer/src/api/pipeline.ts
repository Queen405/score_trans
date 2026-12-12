import { apiFetch, type ApiResult } from './client'
import type { PipelineByFileIdRequest, TaskSubmitResponse } from '../models/types'

export const pipelineApi = {
  runByFileId(req: PipelineByFileIdRequest): Promise<ApiResult<TaskSubmitResponse>> {
    return apiFetch('/pipeline/by-file-id', { method: 'POST', json: req })
  },
}
