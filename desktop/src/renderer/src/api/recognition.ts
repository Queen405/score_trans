import { consumeStream } from './sse'
import { type ApiResult, toApiResult, apiFetch, authenticatedFetch, fetchMediaBlob, getBaseURL } from './client'
import type { components } from '../models/openapi'

export type RecognitionEvent = components['schemas']['RecognitionEvent']
type RecognitionFeed = components['schemas']['RecognitionFeed']
type RecognitionPhase = components['schemas']['RecognitionPhaseRequest']['phase']

export const recognitionApi = {
  feed(signal?: AbortSignal): Promise<ApiResult<RecognitionFeed>> {
    return apiFetch<RecognitionFeed>('/history/recognition', { signal })
  },
  overlay(taskId: string, eventId: number, signal?: AbortSignal): Promise<ApiResult<Blob>> {
    return fetchMediaBlob(
      getBaseURL() + '/history/recognition/' + encodeURIComponent(taskId) + '/overlay/' + eventId,
      signal,
    )
  },
  phase(taskId: string, phase: RecognitionPhase): Promise<ApiResult<{ ok: boolean }>> {
    return apiFetch<{ ok: boolean }>('/history/recognition/' + encodeURIComponent(taskId) + '/phase', {
      method: 'POST',
      json: { phase },
      signal: AbortSignal.timeout(1500),
    })
  },
  stream(after: number, signal: AbortSignal, onFeed: (feed: RecognitionFeed) => void): Promise<ApiResult<void>> {
    return toApiResult(consumeStream<RecognitionFeed>({
      signal,
      idleMs: 6_000,
      open: connection => openFeed(after, connection),
      receive: ({ data }) => { if (Array.isArray(data.events)) onFeed(data) },
    }))
  },
}

async function openFeed(after: number, signal: AbortSignal): Promise<ReadableStream<Uint8Array>> {
  const response = await authenticatedFetch(
    getBaseURL() + '/history/recognition/events?after=' + after,
    { cache: 'no-store', signal },
  )
  if (!response.ok || !response.body) throw new Error('Recognition event stream unavailable')
  return response.body
}
