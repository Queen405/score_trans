import {
  ApiError,
  authenticatedFetch,
  apiFetch,
  BASE_URL,
  requireData,
  toApiResult,
  type ApiResult,
} from './client'
import type { TaskBatchStatusResponse, TaskResultResponse, TaskStatusEvent } from '../models/types'
import { dispatchTaskProgress } from '../utils/taskEventState'
import { t } from '../i18n'

const HEALTHY_POLL_MS = 5_000
const FALLBACK_POLL_MS = 2_000
const MAX_FAILURES = 30
const MAX_BATCH = 200
const HEARTBEAT_TIMEOUT_MS = 15_000

interface Waiter {
  progress?: (event: TaskStatusEvent) => void
  resolve: (event: TaskResultResponse) => void
  reject: (error: Error) => void
  detach: () => void
}

interface Entry {
  id: string
  waiters: Set<Waiter>
  latest?: TaskStatusEvent
  resultFailures: number
  retryAt: number
  fetching?: AbortController
}

let session: TaskSession | null = null

export const tasksApi = {
  waitForResult(
    taskId: string,
    onEvent?: (event: TaskStatusEvent) => void,
    signal?: AbortSignal,
  ): Promise<ApiResult<TaskResultResponse>> {
    if (signal?.aborted) return toApiResult(Promise.reject(new ApiError({ key: 'runtime.api.streamCancelled' })))
    session ??= new TaskSession()
    return toApiResult(session.wait(taskId, onEvent, signal))
  },
}

class TaskSession {
  private readonly controller = new AbortController()
  private readonly entries = new Map<string, Entry>()
  private healthy = false
  private started = false
  private polling = false
  private pollAgain = false
  private pollFailures = 0
  private pollTimer: ReturnType<typeof setTimeout> | undefined
  private resultTimer: ReturnType<typeof setTimeout> | undefined
  private pumping = false

  wait(id: string, progress?: Waiter['progress'], signal?: AbortSignal): Promise<TaskResultResponse> {
    let entry = this.entries.get(id)
    if (!entry) {
      entry = { id, waiters: new Set(), resultFailures: 0, retryAt: 0 }
      this.entries.set(id, entry)
    }
    const target = entry
    const result = new Promise<TaskResultResponse>((resolve, reject) => {
      const cancel = () => {
        if (!target.waiters.delete(waiter)) return
        waiter.detach()
        reject(new ApiError({ key: 'runtime.api.streamCancelled' }))
        if (!target.waiters.size) this.remove(target)
      }
      const waiter: Waiter = {
        resolve, reject, progress,
        detach: () => signal?.removeEventListener('abort', cancel),
      }
      target.waiters.add(waiter)
      signal?.addEventListener('abort', cancel, { once: true })
      if (target.latest && target.latest.status !== 'completed') this.notify(waiter, target.latest)
    })
    if (!this.started) {
      this.started = true
      void this.connect()
    }
    this.schedulePoll(50)
    return result
  }

  private notify(waiter: Waiter, status: TaskStatusEvent): void {
    try {
      dispatchTaskProgress(status, waiter.progress)
    } catch (error) {
      console.error(t('runtime.api.progressCallbackFailed'), error)
    }
  }

  private remove(entry: Entry): void {
    if (this.entries.get(entry.id) !== entry) return
    this.entries.delete(entry.id)
    entry.fetching?.abort()
    if (this.entries.size) return
    this.controller.abort()
    clearTimeout(this.pollTimer)
    clearTimeout(this.resultTimer)
    if (session === this) session = null
  }

  private finish(entry: Entry, value: TaskResultResponse | Error): void {
    if (this.entries.get(entry.id) !== entry) return
    for (const waiter of entry.waiters) {
      waiter.detach()
      if (value instanceof Error) waiter.reject(value)
      else waiter.resolve(value)
    }
    entry.waiters.clear()
    this.remove(entry)
  }

  private accept(status: TaskStatusEvent, expected?: Entry): void {
    if (this.controller.signal.aborted) return
    const entry = this.entries.get(status.task_id)
    if (!entry || (expected && entry !== expected)) return
    const previous = entry.latest
    // Terminal tasks cannot regress even if a reconnect or a delayed poll
    // delivers an older progress snapshot.
    if (previous?.status === 'completed' || previous?.status === 'failed') return
    const terminal = status.status === 'completed' || status.status === 'failed'
    if (!terminal && previous && status.updated_at <= previous.updated_at) return
    entry.latest = status
    if (status.status === 'failed') {
      this.finish(entry, new ApiError(status.error ?? status.message ?? { key: 'runtime.api.taskFailed' }))
    } else if (status.status === 'completed') {
      void this.pumpResults()
    } else {
      for (const waiter of entry.waiters) this.notify(waiter, status)
    }
  }

  private schedulePoll(delay: number): void {
    if (this.controller.signal.aborted) return
    if (this.polling) {
      this.pollAgain = true
      return
    }
    clearTimeout(this.pollTimer)
    this.pollTimer = setTimeout(() => void this.poll(), delay)
  }

  private async poll(): Promise<void> {
    if (this.polling || this.controller.signal.aborted) return
    this.polling = true
    this.pollAgain = false
    const entries = [...this.entries.values()].filter(e => e.latest?.status !== 'completed')
    try {
      for (let index = 0; index < entries.length; index += MAX_BATCH) {
        if (this.controller.signal.aborted) return
        const chunk = entries.slice(index, index + MAX_BATCH)
        const expected = new Map(chunk.map(e => [e.id, e]))
        const batch = await requireData(apiFetch<TaskBatchStatusResponse>('/tasks/status', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ task_ids: chunk.map(e => e.id) }),
          signal: AbortSignal.any([this.controller.signal, AbortSignal.timeout(8000)]),
        }))
        for (const status of batch.statuses) {
          const entry = expected.get(status.task_id)
          if (entry) this.accept(status, entry)
        }
        for (const id of batch.missing_task_ids) {
          const entry = expected.get(id)
          if (entry && entry.latest?.status !== 'completed') this.finish(entry, new ApiError({ key: 'runtime.api.taskMissing' }))
        }
      }
      this.pollFailures = 0
    } catch (error) {
      if (!this.controller.signal.aborted && ++this.pollFailures >= MAX_FAILURES && !this.healthy) {
        const message = error instanceof Error ? error.message : String(error)
        for (const entry of entries) {
          if (entry.latest?.status !== 'completed') this.finish(entry, new ApiError({ key: 'issue.poll', detail: message }))
        }
      }
    } finally {
      this.polling = false
      this.schedulePoll(this.pollAgain ? 50 : this.healthy ? HEALTHY_POLL_MS : FALLBACK_POLL_MS)
    }
  }

  private async pumpResults(): Promise<void> {
    if (this.pumping || this.controller.signal.aborted) return
    this.pumping = true
    clearTimeout(this.resultTimer)
    try {
      while (!this.controller.signal.aborted) {
        const pending = [...this.entries.values()].filter(e => e.latest?.status === 'completed')
        const entry = pending.find(e => e.retryAt <= Date.now())
        if (!entry) {
          if (pending.length) {
            const delay = Math.max(0, Math.min(...pending.map(e => e.retryAt)) - Date.now())
            this.resultTimer = setTimeout(() => void this.pumpResults(), delay)
          }
          return
        }
        const controller = new AbortController()
        entry.fetching = controller
        try {
          const result = await requireData(apiFetch<TaskResultResponse>('/tasks/' + encodeURIComponent(entry.id), {
            signal: AbortSignal.any([this.controller.signal, controller.signal, AbortSignal.timeout(30_000)]),
          }))
          if (result.status === 'failed') {
            this.finish(entry, new ApiError(result.error ?? result.message ?? { key: 'runtime.api.taskFailed' }))
          } else if (result.status === 'completed') {
            this.finish(entry, result)
          } else {
            throw new ApiError({ key: 'runtime.api.queryStatusUnavailable' })
          }
        } catch (error) {
          if (this.controller.signal.aborted || controller.signal.aborted || this.entries.get(entry.id) !== entry) continue
          if ((error instanceof ApiError && error.status === 404) || ++entry.resultFailures >= MAX_FAILURES) {
            this.finish(entry, error instanceof Error ? error : new Error(String(error)))
          } else {
            entry.retryAt = Date.now() + FALLBACK_POLL_MS
          }
        } finally {
          entry.fetching = undefined
        }
      }
    } finally {
      this.pumping = false
    }
  }

  private async connect(): Promise<void> {
    const signal = this.controller.signal
    let backoff = 500
    while (!signal.aborted) {
      const watchdog = new AbortController()
      const connectionSignal = AbortSignal.any([signal, watchdog.signal])
      let deadline: ReturnType<typeof setTimeout> | undefined
      const renew = () => {
        clearTimeout(deadline)
        deadline = setTimeout(() => watchdog.abort(), HEARTBEAT_TIMEOUT_MS)
      }
      let reader: ReadableStreamDefaultReader<Uint8Array> | undefined
      try {
        renew()
        const response = await authenticatedFetch(BASE_URL() + '/tasks/events', {
          headers: { Accept: 'text/event-stream' },
          cache: 'no-store',
          signal: connectionSignal,
        })
        if (!response.ok || !response.body) throw new ApiError({ key: 'runtime.api.streamUnsupported' })
        reader = response.body.getReader()
        if (signal.aborted) break
        this.healthy = true
        backoff = 500
        this.schedulePoll(50)
        const decoder = new TextDecoder()
        let buffer = ''
        while (!signal.aborted) {
          const { done, value } = await reader.read()
          if (done) break
          renew()
          buffer += decoder.decode(value, { stream: true })
          const blocks = buffer.split(/\r?\n\r?\n/)
          buffer = blocks.pop() ?? ''
          for (const block of blocks) {
            const status = parseStatus(block)
            if (status) this.accept(status)
          }
        }
      } catch {
        // The shared status query remains available while reconnecting.
      } finally {
        clearTimeout(deadline)
        watchdog.abort()
        this.healthy = false
        if (reader) {
          await reader.cancel().catch(() => {})
          reader.releaseLock()
        }
      }
      if (signal.aborted) return
      this.schedulePoll(0)
      await abortableDelay(backoff, signal)
      backoff = Math.min(5000, backoff * 2)
    }
  }
}

function abortableDelay(ms: number, signal: AbortSignal): Promise<void> {
  if (signal.aborted) return Promise.resolve()
  return new Promise(resolve => {
    const done = () => {
      clearTimeout(timer)
      signal.removeEventListener('abort', done)
      resolve()
    }
    const timer = setTimeout(done, ms)
    signal.addEventListener('abort', done, { once: true })
  })
}

function parseStatus(block: string): TaskStatusEvent | null {
  const data = block.split(/\r?\n/).filter(line => line.startsWith('data:')).map(line => line.slice(5).trim()).join('\n')
  if (!data) return null
  try {
    const status = JSON.parse(data) as TaskStatusEvent
    return typeof status.task_id === 'string' && Number.isFinite(status.updated_at) ? status : null
  } catch {
    return null
  }
}
