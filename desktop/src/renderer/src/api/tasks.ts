import { consumeStream } from './sse'
import { ApiError, authenticatedFetch, apiFetch, getBaseURL, toApiResult, type ApiResult } from './client'
import type { TaskBatchStatusResponse, TaskResultResponse, TaskStatusEvent } from '../models/types'

export const tasksApi = {
  status(ids: string[], signal: AbortSignal): Promise<ApiResult<TaskBatchStatusResponse>> {
    return apiFetch('/tasks/status', { method: 'POST', json: { task_ids: ids }, signal })
  },

  result(id: string, signal: AbortSignal): Promise<ApiResult<TaskResultResponse>> {
    return apiFetch('/tasks/' + encodeURIComponent(id), { signal })
  },

  subscribe(
    signal: AbortSignal,
    connected: () => void,
    onEvent: (event: TaskStatusEvent) => void,
  ): Promise<ApiResult<void>> {
    return toApiResult(consumeStream<TaskStatusEvent>({
      signal, connected, open: openTaskStream, idleMs: 15_000,
      receive: ({ data }) => {
        if (typeof data.task_id === 'string' && Number.isFinite(data.updated_at)) onEvent(data)
      },
    }))
  },
}

async function openTaskStream(signal: AbortSignal): Promise<ReadableStream<Uint8Array>> {
  const response = await authenticatedFetch(getBaseURL() + '/tasks/events', {
    headers: { Accept: 'text/event-stream' },
    cache: 'no-store',
    signal,
  })
  if (!response.ok || !response.body) throw new ApiError({ key: 'runtime.api.streamUnsupported' })
  return response.body
}
