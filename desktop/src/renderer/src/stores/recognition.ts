import { defineStore } from 'pinia'
import { computed, ref, shallowRef } from 'vue'
import { recognitionApi, type RecognitionEvent } from '../api/recognition'

export function recognitionEventActive(event: RecognitionEvent): boolean {
  return event.status !== 'saved' && event.status !== 'failed'
}

export const useRecognitionStore = defineStore('recognition', () => {
  const events = shallowRef<RecognitionEvent[]>([])
  const connected = ref(false)
  let controller: AbortController | null = null
  const latestByPage = computed(() => {
    const latest = new Map<number, RecognitionEvent>()
    const currentTask = new Map<number, string>()
    for (const event of events.value) {
      if (event.status === 'queued' || !currentTask.has(event.page_id)) {
        currentTask.set(event.page_id, event.task_id)
      }
      if (currentTask.get(event.page_id) === event.task_id) {
        latest.set(event.page_id, event)
      }
    }
    return latest
  })
  const previews = computed(() => {
    const result = new Map<string, number>()
    for (const event of events.value) {
      if (event.stage === 'retry' || !recognitionEventActive(event)) result.delete(event.task_id)
      if (event.has_overlay) result.set(event.task_id, event.id)
    }
    return result
  })

  function merge(next: RecognitionEvent[]): void {
    if (!next.length) return
    const ordered = new Map(events.value.map((event) => [event.id, event]))
    for (const event of next) ordered.set(event.id, event)
    events.value = [...ordered.values()].sort((a, b) => a.id - b.id)
  }

  async function start(): Promise<void> {
    if (controller) return
    const connection = new AbortController()
    controller = connection
    const { signal } = connection
    while (!signal.aborted) {
      try {
        const snapshot = await recognitionApi.feed(signal)
        if (!snapshot.data) throw new Error('Recognition session unavailable')
        events.value = snapshot.data.events
        connected.value = true
        await recognitionApi.stream(snapshot.data.cursor, signal, (feed) => merge(feed.events))
      } catch {
        // Reload the session snapshot on reconnect, including after backend restart.
      } finally {
        connected.value = false
      }
      if (!signal.aborted) await new Promise(resolve => window.setTimeout(resolve, 900))
    }
  }

  function stop(): void {
    controller?.abort()
    controller = null
  }

  function forgetBatch(batchId?: number): void {
    events.value = batchId === undefined ? [] : events.value.filter(event => event.batch_id !== batchId)
  }

  return { events, connected, latestByPage, previews, start, stop, forgetBatch }
})
