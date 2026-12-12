import { ApiError, requireData, toApiResult, type ApiResult } from '../api/client'
import { tasksApi } from '../api/tasks'
import type { TaskResultResponse, TaskStatusEvent } from '../models/types'
import { advancesTask, dispatchTaskProgress } from '../utils/taskEventState'
import { t } from '../i18n'

const HEALTHY_POLL_MS = 5_000
const FALLBACK_POLL_MS = 2_000
const MAX_FAILURES = 30
const MAX_BATCH = 200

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

function taskFailure(status: TaskStatusEvent): ApiError {
  return new ApiError(status.error ?? status.message ?? { key: 'runtime.api.taskFailed' })
}

let session: TaskSession | null = null

/** 等待者共享连接，只有最后一位离开时才关闭传输。 */
export const taskSession = {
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
    if (!advancesTask(entry.latest, status)) return
    entry.latest = status
    if (status.status === 'failed') {
      this.finish(entry, taskFailure(status))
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

  private async pollBatch(chunk: Entry[]): Promise<void> {
    const expected = new Map(chunk.map(e => [e.id, e]))
    const signal = AbortSignal.any([this.controller.signal, AbortSignal.timeout(8000)])
    const batch = await requireData(tasksApi.status(chunk.map(e => e.id), signal))
    for (const status of batch.statuses) {
      const entry = expected.get(status.task_id)
      if (entry) this.accept(status, entry)
    }
    for (const id of batch.missing_task_ids) {
      const entry = expected.get(id)
      if (entry && entry.latest?.status !== 'completed') this.finish(entry, new ApiError({ key: 'runtime.api.taskMissing' }))
    }
  }

  private async poll(): Promise<void> {
    if (this.polling || this.controller.signal.aborted) return
    this.polling = true
    this.pollAgain = false
    const entries = [...this.entries.values()].filter(e => e.latest?.status !== 'completed')
    try {
      for (let index = 0; index < entries.length; index += MAX_BATCH) {
        if (this.controller.signal.aborted) return
        await this.pollBatch(entries.slice(index, index + MAX_BATCH))
      }
      this.pollFailures = 0
    } catch (error) {
      this.onPollError(entries, error)
    } finally {
      this.polling = false
      this.schedulePoll(this.pollAgain ? 50 : this.healthy ? HEALTHY_POLL_MS : FALLBACK_POLL_MS)
    }
  }

  private onPollError(entries: Entry[], error: unknown): void {
    if (this.controller.signal.aborted || ++this.pollFailures < MAX_FAILURES || this.healthy) return
    const detail = error instanceof Error ? error.message : String(error)
    for (const entry of entries) {
      if (entry.latest?.status !== 'completed') this.finish(entry, new ApiError({ key: 'issue.poll', detail }))
    }
  }

  private nextResult(): Entry | undefined {
    const pending = [...this.entries.values()].filter(e => e.latest?.status === 'completed')
    const ready = pending.find(e => e.retryAt <= Date.now())
    if (!ready && pending.length) {
      const delay = Math.max(0, Math.min(...pending.map(e => e.retryAt)) - Date.now())
      this.resultTimer = setTimeout(() => void this.pumpResults(), delay)
    }
    return ready
  }

  private async pumpResults(): Promise<void> {
    if (this.pumping || this.controller.signal.aborted) return
    this.pumping = true
    clearTimeout(this.resultTimer)
    try {
      while (!this.controller.signal.aborted) {
        const entry = this.nextResult()
        if (!entry) return
        await this.fetchResult(entry)
      }
    } finally {
      this.pumping = false
    }
  }

  private async fetchResult(entry: Entry): Promise<void> {
    const controller = new AbortController()
    entry.fetching = controller
    try {
      const signal = AbortSignal.any([this.controller.signal, controller.signal, AbortSignal.timeout(30_000)])
      const result = await requireData(tasksApi.result(entry.id, signal))
      if (result.status === 'failed') {
        this.finish(entry, taskFailure(result))
      } else if (result.status === 'completed') {
        this.finish(entry, result)
      } else {
        throw new ApiError({ key: 'runtime.api.queryStatusUnavailable' })
      }
    } catch (error) {
      if (!controller.signal.aborted) this.retryResult(entry, error)
    } finally {
      entry.fetching = undefined
    }
  }

  private retryResult(entry: Entry, error: unknown): void {
    if (this.controller.signal.aborted || this.entries.get(entry.id) !== entry) return
    if ((error instanceof ApiError && error.status === 404) || ++entry.resultFailures >= MAX_FAILURES) {
      this.finish(entry, error instanceof Error ? error : new Error(String(error)))
    } else {
      entry.retryAt = Date.now() + FALLBACK_POLL_MS
    }
  }

  private async connect(): Promise<void> {
    const signal = this.controller.signal
    let backoff = 500
    while (!signal.aborted) {
      // 重连时用共享状态查询补齐事件，不能重新提交识别任务。
      await tasksApi.subscribe(signal, () => {
        this.healthy = true
        backoff = 500
        this.schedulePoll(50)
      }, status => this.accept(status))
      this.healthy = false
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
