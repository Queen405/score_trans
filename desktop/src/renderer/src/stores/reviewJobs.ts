import { defineStore } from 'pinia'
import { reactive } from 'vue'
import { aiApi } from '../api/ai'
import { ApiError, requireData } from '../api/client'
import { taskSession } from '../composables/taskSession'
import { t } from '../i18n'
import { errorNotice, notice } from '../i18n/notice'
import { useLogStore } from './log'
import type { AiMeasureReviewResponse, ReviewSubmission } from '../models/types'
import { receiveReview, type ReviewDocument, type ReviewTarget } from '../utils/reviewDocument'
import { loadPendingReview, savePendingReview, loadReviewAttention, saveReviewAttention, reviewQueuePrefix as prefix } from '../utils/pendingReview'

export interface ReviewJob extends ReviewDocument {
  id: string
  page: string
  batch: number | null
  paused: boolean
  error: string
  attention?: string[]
}

type Report = (msg: string) => void
type Failure = (job: ReviewJob, key: string, error: unknown, report: Report) => void

function persist(job: ReviewJob, report: Report) {
  if (!job.batch) return
  try {
    savePendingReview(job.batch, job.text, job.diff)
    saveReviewAttention(job.batch, job.text, job.attention ?? [])
    if (!job.pending.length && !job.attention?.length) localStorage.removeItem(prefix + job.batch)
    else {
      const { id, page, pending, text } = job
      localStorage.setItem(prefix + job.batch, JSON.stringify({ id, page, pending, text }))
    }
  } catch {
    report(t('convert.review.storage'))
  }
}

function restoredJob(batch: number, text: string): ReviewJob | undefined {
  const diff = loadPendingReview(batch, text) ?? { items: [] }
  const attention = loadReviewAttention(batch, text)
  const data = JSON.parse(localStorage.getItem(prefix + batch) ?? 'null')
  if (data?.text === text && Array.isArray(data.pending) && data.pending.length) {
    return { ...data, batch, diff, attention, paused: !data.pending.every((p: ReviewTarget) => p.taskId), error: '' }
  }
  if (diff.items.length) return { id: '', batch, page: '', text, pending: [], paused: false, diff, error: '' }
  if (attention.length) return { id: '', batch, page: '', text, pending: [], paused: false, diff, attention, error: '' }
  return undefined
}

function interrupted(error: unknown) {
  return error instanceof ApiError && ['progress.restart', 'progress.shutdown', 'runtime.api.taskMissing'].includes(error.localized.key)
}

function reviewTransport() {
  const controllers = new Map<string, AbortController>()

  function stop(job: ReviewJob) {
    controllers.get(job.id)?.abort()
    controllers.delete(job.id)
    if (job.id && job.pending.length) void aiApi.cancelReview(job.id)
    job.paused = false
    job.pending = []
  }

  function fail(job: ReviewJob, key: string, error: unknown, report: Report) {
    stop(job)
    job.error = [t('convert.review.error'), key, error instanceof Error ? error.message : String(error)].join(' · ')
    persist(job, report)
    useLogStore().addError(notice('convert.review.failedLog', {
      batch: job.batch ?? job.page, measure: key, msg: errorNotice(error),
    }))
    report(job.error)
  }

  async function track(job: ReviewJob, report: Report) {
    const controller = new AbortController()
    controllers.set(job.id, controller)
    await Promise.all(job.pending.map(target => follow(job, target, controller.signal, report, fail)))
    controllers.delete(job.id)
    if (!controller.signal.aborted && job.pending.length) {
      job.paused = true
      persist(job, report)
    }
  }

  return { stop, fail, track }
}

async function follow(job: ReviewJob, target: ReviewTarget, signal: AbortSignal, report: Report, fail: Failure) {
  try {
    const event = await requireData(taskSession.waitForResult(target.taskId!, status => {
      target.running = status.status === 'running'
    }, signal))
    if (signal.aborted) return
    const result = event.result
    if (result?.kind !== 'review' || !result.rows.length || !receiveReview(job, target, result.rows)) {
      throw new Error(t('convert.review.stale'))
    }
    persist(job, report)
    logOutcome(job, target.key, result.rows.map(row => row.status))
  } catch (error) {
    if (signal.aborted) return
    if (interrupted(error)) {
      target.running = false
      target.taskId = undefined
      return
    }
    fail(job, target.key, error, report)
  }
}

function reviewSubmitter({ fail, track }: ReturnType<typeof reviewTransport>) {
  return async function submit(job: ReviewJob, input: Promise<ReviewSubmission>, report: Report) {
    persist(job, report)
    try {
      const request = await input
      if (!job.pending.length) return
      const tasks = await requireData(aiApi.submitReview(request))
      if (!job.pending.length) {
        await aiApi.cancelReview(request.run_id)
        return
      }
      if (tasks.length !== job.pending.length) throw new Error(t('convert.review.missing'))
      tasks.forEach(({ task_id }, i) => { job.pending[i].taskId = task_id })
      persist(job, report)
      await track(job, report)
    } catch (error) {
      if (job.pending.length) fail(job, job.pending[0].key, error, report)
    }
  }
}

export const useReviewJobs = defineStore('reviewJobs', () => {
  const jobs = reactive(new Map<string, ReviewJob>())
  const transport = reviewTransport()
  const { stop, track } = transport
  const submit = reviewSubmitter(transport)

  function forget(batch?: number) {
    for (const [key, job] of jobs) {
      if (batch !== undefined && batch !== job.batch) continue
      stop(job)
      jobs.delete(key)
    }
  }

  function restore(batch: number, text: string, report: Report) {
    const key = String(batch)
    const previous = jobs.get(key)
    if (previous?.text === text) return
    if (previous) {
      stop(previous)
      jobs.delete(key)
    }
    try {
      const job = restoredJob(batch, text)
      if (!job) return
      jobs.set(key, job)
      if (job.pending.length && !job.paused) void track(jobs.get(key)!, report)
    } catch {
      report(t('convert.review.storage'))
    }
  }

  return { jobs, submit, restore, persist, forget, stop }
})

function logOutcome(job: ReviewJob, measure: string, statuses: AiMeasureReviewResponse['status'][]) {
  const params = { batch: job.batch ?? job.page, measure }
  const log = useLogStore()
  if (statuses.includes('incomplete')) {
    log.addLog(notice('convert.review.incompleteLog', params))
    job.attention = [...(job.attention ?? []), measure]
  } else if (statuses.every(s => s === 'clean')) {
    log.addLog(notice('convert.review.cleanLog', params))
  }
}
