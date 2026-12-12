import { readServerEvents } from './sse'
import { apiSuccess, apiFailure, apiFetch, authenticatedFetch, fetchMediaBlob, getBaseURL } from './client'
import type { components } from '../models/openapi'

export type RecognitionEvent = components['schemas']['RecognitionEvent']
type RecognitionFeed = components['schemas']['RecognitionFeed']
type RecognitionPhase = components['schemas']['RecognitionPhaseRequest']['phase']

export const recognitionApi = {
  feed(signal?: AbortSignal) {
    return apiFetch<RecognitionFeed>('/history/recognition', { signal })
  },
  overlay(taskId: string, eventId: number, signal?: AbortSignal) {
    return fetchMediaBlob(
      getBaseURL() + '/history/recognition/' + encodeURIComponent(taskId) + '/overlay/' + eventId,
      signal,
    )
  },
  phase(taskId: string, phase: RecognitionPhase) {
    return apiFetch<{ ok: boolean }>('/history/recognition/' + encodeURIComponent(taskId) + '/phase', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      signal: AbortSignal.timeout(1500),
      body: JSON.stringify({ phase }),
    })
  },
  async stream(after: number, signal: AbortSignal, onFeed: (feed: RecognitionFeed) => void) {
    const watchdog = new AbortController()
    let deadline: ReturnType<typeof setTimeout> | undefined
    const renewDeadline = () => {
      clearTimeout(deadline)
      deadline = setTimeout(() => watchdog.abort(), 6_000)
    }
    const connection = AbortSignal.any([signal, watchdog.signal])
    try {
      renewDeadline()
      const response = await authenticatedFetch(
        getBaseURL() + '/history/recognition/events?after=' + after,
        { cache: 'no-store', signal: connection },
      )
      if (!response.ok || !response.body) throw new Error('Recognition event stream unavailable')
      await readServerEvents<RecognitionFeed>(response.body, connection, ({ data }) => {
        if (Array.isArray(data.events)) onFeed(data)
      }, renewDeadline)
      return apiSuccess(undefined)
    } catch (error) {
      return apiFailure(error)
    } finally {
      clearTimeout(deadline)
    }
  },
}
