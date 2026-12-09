import { apiFetch, authenticatedFetch, fetchMediaBlob, getBaseURL } from './client'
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
    let reader: ReadableStreamDefaultReader<Uint8Array> | undefined
    const decoder = new TextDecoder()
    let buffer = ''
    try {
      renewDeadline()
      const response = await authenticatedFetch(
        getBaseURL() + '/history/recognition/events?after=' + after,
        { cache: 'no-store', signal: AbortSignal.any([signal, watchdog.signal]) },
      )
      if (!response.ok || !response.body) throw new Error('Recognition event stream unavailable')
      reader = response.body.getReader()
      for (;;) {
        const { done, value } = await reader.read()
        if (done) return
        renewDeadline()
        buffer += decoder.decode(value, { stream: true })
        let split = buffer.indexOf('\n\n')
        while (split !== -1) {
          const event = buffer.slice(0, split)
          buffer = buffer.slice(split + 2)
          if (event.startsWith('data: ')) onFeed(JSON.parse(event.slice(6)) as RecognitionFeed)
          split = buffer.indexOf('\n\n')
        }
      }
    } finally {
      clearTimeout(deadline)
      if (reader) {
        await reader.cancel().catch(() => {})
        reader.releaseLock()
      }
    }
  },
}
