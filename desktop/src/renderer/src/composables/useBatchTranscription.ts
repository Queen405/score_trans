import { notice, errorNotice, type LocalizedMessage } from '../i18n/notice'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import type { ReadyMusicXmlPage } from '../utils/musicXmlBatch'
import { ApiError } from '../api/client'
import type { PipelineResponse } from '../models/types'
import { recognitionApi } from '../api/recognition'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import type { RecognitionTarget } from '../utils/recognitionResults'
import { captureTranscription, convertTranscription } from './recognition/prepareTranscription'
import { commitTranscription } from './recognition/commitTranscription'
import { saveUntranscribedPages } from './recognition/pendingTranscriptions'
import type { BatchTranscriptionOptions, TranscriptionContext } from './recognition/transcriptionContext'

async function finalizeMusicXmlSnapshot(
  ctx: TranscriptionContext, pageId: string, batchId: string, retry: boolean,
): Promise<boolean> {
  const run = captureTranscription(ctx, pageId, batchId, retry)
  if (!run) return true
  const change = await convertTranscription(ctx, run)
  if (!change) return false
  return commitTranscription(ctx, run, change)
}

function useFinalizationFailure(ctx: TranscriptionContext) {
  const { log, isClosed, batchPagesForPage, readyOmrPages } = ctx
  const message = useMessage()
  return async function report(pageId: string, batchId: string, error: unknown): Promise<void> {
    if (isClosed()) return
    const detail = errorNotice(error)
    log.addLog(notice('recognize.log.finalizeBatchFailed', { detail }), 'warn')
    if (error instanceof ApiError && error.code === 'history_write_conflict') {
      message.warning(t('recognize.error.batchChanged'))
      return
    }
    try {
      const saved = await saveUntranscribedPages(ctx, pageId, batchId, detail)
      if (saved) {
        message.warning(t('recognize.transcription.savedForRetry', { n: saved }))
        return
      }
    } catch (saveError: unknown) {
      log.addLog(notice('recognize.log.saveHistoryResultFailed', { detail: errorNotice(saveError) }), 'warn')
    }
    for (const page of batchPagesForPage(pageId)) {
      const task = readyOmrPages.get(page.id)
      if (task) void recognitionApi.phase(task.taskId, 'failed')
    }
    message.error(t('recognize.log.finalizeBatchFailed', { detail }))
  }
}

/** 同一批次的识别完成通知共用一个提交。等待期间发生编辑时，重新获取一次快照。 */
export function useBatchTranscription(options: BatchTranscriptionOptions) {
  const { isClosed, markPageProcessing, batchPagesForPage } = options
  const store = useWorkspaceStore()
  const readyOmrPages = new Map<string, ReadyMusicXmlPage>()
  const message = useMessage()
  const warnPreview = (warning: LocalizedMessage) => { message.warning(t(warning.key)) }
  const ctx = { ...options, store, readyOmrPages, settings: useSettingsStore(), log: useLogStore(), warnPreview }
  const report = useFinalizationFailure(ctx)
  const inFlight = new Map<string, Promise<void>>()

  async function stagePipelineResult(
    target: RecognitionTarget,
    taskId: string,
    result: PipelineResponse,
  ): Promise<void> {
    const page = store.pages.find((entry) => entry.id === target.pageId)
    if (page?.taskId !== taskId || isClosed()) return
    readyOmrPages.set(page.id, { taskId, result })
    markPageProcessing(target, { key: 'recognize.progress.finalizingBatch' }, 99, 'completed')
    await finalizeReadyMusicXmlBatch(page.id)
  }

  async function finalizeReadyMusicXmlBatch(pageId: string, retry = false): Promise<void> {
    const batchId = batchPagesForPage(pageId)[0]?.batchId
    if (!batchId || isClosed()) return
    const current = inFlight.get(batchId)
    if (current) return current
    const job = finalize(ctx, pageId, batchId, retry)
      .catch(error => report(pageId, batchId, error))
      .finally(() => { if (inFlight.get(batchId) === job) inFlight.delete(batchId) })
    inFlight.set(batchId, job)
    return job
  }

  return { readyOmrPages, stagePipelineResult, finalizeReadyMusicXmlBatch,
    retryBatchTranscription: () => retryPending(ctx, finalizeReadyMusicXmlBatch) }
}

async function finalize(ctx: TranscriptionContext, pageId: string, batchId: string, retry: boolean): Promise<void> {
  for (let attempt = 0; attempt < 2; attempt++) {
    if (await finalizeMusicXmlSnapshot(ctx, pageId, batchId, retry)) return
  }
  if (!ctx.isClosed()) throw new ApiError({ key: 'recognize.error.batchChanged' })
}

async function retryPending(
  { store }: TranscriptionContext, finalizeReadyMusicXmlBatch: (pageId: string, retry: boolean) => Promise<void>,
): Promise<void> {
  if (store.isBusy || store.backgroundTaskCount > 0) return
  const page = store.currentBatchPages.find((entry) => entry.status === 'transcription_pending')
  if (!page) return
  store.beginBackgroundTask()
  try {
    await finalizeReadyMusicXmlBatch(page.id, true)
  } finally {
    store.endBackgroundTask()
  }
}
