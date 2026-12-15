import type { Engine } from '../api/engines'
import { notice, errorNotice } from '../i18n/notice'
import { onUnmounted, ref } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import { pipelineApi } from '../api/pipeline'
import { aiApi } from '../api/ai'
import { taskSession } from './taskSession'
import { historyApi } from '../api/history'
import { saveRecognitionPage } from './recognition/pageWrites'
import { filesApi } from '../api/files'
import { ApiError, requireData } from '../api/client'
import type { InstrumentProfile, TaskResultResponse } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { composeJianpuPageText } from '../utils/jianpuPageSections'
import { buildHistoryBatchSnapshot } from '../utils/recognitionHistory'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../utils/historyEvents'
import { historyPagePatchFromPage } from '../utils/historyPageState'
import {
  clearLiveRecognitionPage,
  isLiveRecognitionSubmitting,
  liveRecognitionTaskPatch,
  registerLiveRecognitionPage,
  trackLiveRecognitionSubmission,
  updateLiveRecognitionPage,
} from '../utils/liveRecognitionState'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import {
  isPreviewable, instrumentProfileFromText, isPipelineResponse, isAiTranscribeResponse,
  type RecognitionMode, type RecognitionTarget,
} from '../utils/recognitionResults'
import { useRecognitionResults } from './useRecognitionResults'
import { useBatchTranscription } from './useBatchTranscription'
import { useRecognitionPublication } from './useRecognitionPublication'
import { useRecognitionPages } from './useRecognitionPages'

/** 协调一次工作区内的识别任务。按稳定的源页身份等待结果，跨页转写按谱面顺序执行。 */
export function useRecognition() {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()

  const instrumentProfile = ref<InstrumentProfile>('general')
  const selectedPageIds = ref<Set<string>>(new Set())
  const ownedTaskIds = new Set<string>()
  const resumingTaskIds = new Set<string>()
  const recognitionWaitControllers = new Set<AbortController>()
  const ownedLiveRecognitionPageIds = new Set<string>()
  let recognitionUnmounted = false
  const isClosed = () => recognitionUnmounted
  const {
    patchRecognitionPage, updatePageProgress, markPageProcessing,
    syncStoreFromHistoryPage,
  } = useRecognitionPages()

  const {
    activePublicationError, maybeRenderCompletedBatchForPage,
    clearBatchRenderPagesForTargets, clearBatchRenderPagesForPage, batchPagesForPage,
    syncBatchJianpuTextForPage,
  } = useRecognitionPublication({ instrumentProfile, recognitionWaitControllers, isClosed })

  const {
    readyOmrPages, stagePipelineResult, finalizeReadyMusicXmlBatch,
    retryBatchTranscription,
  } = useBatchTranscription({
    isClosed, markPageProcessing, batchPagesForPage, syncStoreFromHistoryPage,
    clearOwnedLiveRecognitionPage, recognitionControl, maybeRenderCompletedBatchForPage,
  })

  const { failTarget, applyAiResult } = useRecognitionResults({
    readyOmrPages, clearBatchRenderPagesForPage, patchRecognitionPage,
    clearOwnedLiveRecognitionPage, finalizeReadyMusicXmlBatch, syncStoreFromHistoryPage,
    batchPagesForPage, syncBatchJianpuTextForPage, maybeRenderCompletedBatchForPage,
  })

  function registerOwnedLiveRecognitionPage(pageId: string, historyPageId: number | null): void {
    registerLiveRecognitionPage(pageId, historyPageId)
    if (historyPageId) ownedLiveRecognitionPageIds.add(pageId)
  }

  function clearOwnedLiveRecognitionPage(pageId: string): void {
    ownedLiveRecognitionPageIds.delete(pageId)
    clearLiveRecognitionPage(pageId)
  }

  onUnmounted(() => {
    recognitionUnmounted = true
    for (const controller of recognitionWaitControllers) controller.abort()
    recognitionWaitControllers.clear()
    for (const pageId of ownedLiveRecognitionPageIds) clearLiveRecognitionPage(pageId)
    ownedLiveRecognitionPageIds.clear()
  })

  function targetFromPage(page: TaskPage, options: { resetInstrumentProfile?: boolean } = {}): RecognitionTarget {
    // Prefer originalFileId for re-recognition if the input temp file was cleaned up
    const fileId = page.originalFileId || page.inputFileId
    const savedProfile = instrumentProfileFromText(page.jianpuText)
    return {
      pageId: page.id,
      inputFileName: page.inputFileName,
      inputFileId: fileId,
      instrumentProfile: (!options.resetInstrumentProfile && savedProfile) || instrumentProfile.value,
    }
  }

  async function submitRecognitionTargets(targets: RecognitionTarget[], mode: RecognitionMode, engine?: Engine): Promise<void> {
    if (mode === 'ai' && !settings.aiApiKeySet) {
      settings.notifyApiKeyMissing('ai')
      return
    }
    if (mode === 'omr' && settings.enableOmrOcr && !settings.ocrApiKeySet) {
      settings.notifyApiKeyMissing('ocr')
      return
    }
    // Check file existence before starting recognition
    const fileIds = targets.map((t) => t.inputFileId).filter(Boolean)
    if (fileIds.length) {
      try {
        const exists = await requireData(filesApi.existsMany(fileIds))
        const missing = targets.filter((t) => !exists[t.inputFileId])
        if (missing.length) {
          message.error(
            t('recognize.message.fileLost', {
              n: missing.length,
              names: missing.map((tg) => tg.inputFileName).join(', '),
            }),
          )
          for (const tg of missing) {
            store.patchPageById(tg.pageId, {
              status: 'failed',
              errorMessage: [{ key: 'recognize.message.fileLostPatch' }],
            })
          }
          // Only continue with files that still exist
          targets = targets.filter((t) => exists[t.inputFileId])
          if (!targets.length) return
        }
      } catch {
        // If backend is down, failTarget will catch it later
      }
    }

    // Only seal the batch if any target belongs to an unsealed batch (new upload scenario)
    const hasUnsealedPage = targets.some((t) => {
      const page = store.pages.find((p) => p.id === t.pageId)
      return page && !page.batchSealed
    })
    let history: PreparedHistory
    if (recognitionUnmounted) return
    try {
      history = await prepareHistory(targets)
    } catch (error: unknown) {
      const detail = errorNotice(error)
      log.addError(notice('recognize.log.historyCreateFailed', { detail }))
      message.error(t('recognize.message.historyCreateFailed', { detail }))
      return
    }
    if (recognitionUnmounted) return
    if (hasUnsealedPage) store.sealCurrentBatch()
    const historyPageIds = history.pageIds
    await clearBatchRenderPagesForTargets(targets, {
      preserveJianpuText: true,
    })

    // Update existing history pages to 'processing' for re-recognition
    try {
      for (const target of targets) {
        if (recognitionUnmounted) return
        const historyPageId = historyPageIds.get(target.pageId)
        if (!historyPageId) {
          throw new ApiError({ key: 'recognize.error.pageMissingHistory', params: { name: target.inputFileName } })
        }
        registerOwnedLiveRecognitionPage(target.pageId, historyPageId)
        readyOmrPages.delete(target.pageId)
        patchRecognitionPage(target.pageId, {
          historyPageId,
          status: 'processing',
          taskProgressStatus: 'pending',
          progressPercent: 0,
          progressMessage: { key: 'recognize.status.queued' },
          taskId: '',
          ...(isPreviewable(target.inputFileName) ? {
            originalFileId: target.inputFileId,
            originalFileName: target.inputFileName,
          } : {}),
        })
        if (!history.created) {
          await requireData(saveRecognitionPage(historyPageId, {
            status: 'processing',
            task_id: '',
            error_message: [],
          }))
          notifyHistoryPagePatched({
            id: historyPageId,
            patch: {
              status: 'processing',
              error_message: [],
            },
          })
        }
      }
    } catch (error: unknown) {
      for (const target of targets) {
        clearOwnedLiveRecognitionPage(target.pageId)
      }
      const detail = errorNotice(error)
      log.addError(notice('recognize.log.historyStatusFailed', { detail }))
      message.error(t('recognize.message.historyStatusFailed', { detail }))
      return
    }

    if (recognitionUnmounted) return
    const label = mode === 'ai' ? t('recognize.mode.ai') : t('recognize.mode.omr')

    for (const target of targets) {
      const historyPageId = historyPageIds.get(target.pageId) ?? null
      store.beginBackgroundTask()
      void runTarget(target, historyPageId, mode, engine).finally(() => store.endBackgroundTask())
    }

    message.success(t('recognize.message.submitted', { n: targets.length, label }))
  }

  interface PreparedHistory {
    pageIds: Map<string, number>
    created: boolean
  }

  async function prepareHistory(targets: RecognitionTarget[]): Promise<PreparedHistory> {
    const pageIds = new Map<string, number>()
    // Reuse existing historyPageId for re-recognition
    for (const target of targets) {
      const page = store.pages.find((p) => p.id === target.pageId)
      if (page?.historyPageId) {
        pageIds.set(target.pageId, page.historyPageId)
      }
    }
    if (pageIds.size === targets.length) {
      return { pageIds, created: false }
    }
    if (pageIds.size) {
      throw new ApiError({ key: 'recognize.error.historyIncomplete' })
    }

    const firstTarget = targets[0]
    if (!firstTarget) throw new ApiError({ key: 'recognize.error.noPageToRecognize' })
    const batchPages = batchPagesForPage(firstTarget.pageId)
    if (!batchPages.length) throw new ApiError({ key: 'recognize.error.noSourcePage' })
    const batchId = batchPages[0]?.batchId
    if (
      !batchId
      || targets.some((target) => !batchPages.some((page) => page.id === target.pageId))
      || batchPages.some((page) => page.historyPageId !== null)
    ) {
      throw new ApiError({ key: 'recognize.error.notSameBatch' })
    }

    const selectedPageIds = new Set(targets.map((target) => target.pageId))
    const snapshot = buildHistoryBatchSnapshot(batchPages, selectedPageIds)
    const batchJianpuText = composeJianpuPageText(batchPages)
    const created = await requireData(historyApi.create({
      pages: snapshot.pages,
      jianpu_text: batchJianpuText,
    }))
    if (created.pages.length !== batchPages.length) {
      throw new ApiError({ key: 'recognize.error.historyPageCountMismatch', params: {
        expected: batchPages.length,
        actual: created.pages.length,
      } })
    }

    created.pages.forEach((historyPage, index) => {
      const sourcePage = batchPages[index]
      if (!sourcePage) return
      const selected = selectedPageIds.has(sourcePage.id)
      if (selected && !recognitionUnmounted) registerOwnedLiveRecognitionPage(sourcePage.id, historyPage.id)
      store.patchPageById(sourcePage.id, {
        historyPageId: historyPage.id,
        historyBatchId: created.id,
        ...(created.display_name ? { batchLabel: created.display_name } : {}),
        status: selected ? 'processing' : 'unrecognized',
        errorMessage: [],
      })
      if (selected) pageIds.set(sourcePage.id, historyPage.id)
    })
    store.setBatchJianpuText(batchJianpuText, false, batchId)
    notifyHistoryUpdated()
    return { pageIds, created: true }
  }

  let recognitionControlTail: Promise<void> = Promise.resolve()
  function recognitionControl<T>(action: () => Promise<T>): Promise<T> {
    const result = recognitionControlTail.then(() => {
      if (recognitionUnmounted) throw new ApiError({ key: 'runtime.api.streamCancelled' })
      return action()
    })
    recognitionControlTail = result.then(() => {}, () => {})
    return result
  }

  function submitRecognitionTask(
    target: RecognitionTarget,
    historyPageId: number | null,
    submit: () => Promise<{ task_id: string }>,
  ): Promise<{ task_id: string }> {
    return recognitionControl(() => trackLiveRecognitionSubmission(historyPageId, async () => {
      let submitted: { task_id: string }
      try {
        submitted = await submit()
      } catch (error) {
        if (recognitionUnmounted && historyPageId) {
          await failInterruptedSubmission(historyPageId)
        }
        throw error
      }
      ownedTaskIds.add(submitted.task_id)
      await persistRecognitionTaskId(target.pageId, historyPageId, submitted.task_id)
      if (!store.patchPageByHistoryPageId(historyPageId, { taskId: submitted.task_id })) {
        patchRecognitionPage(target.pageId, { taskId: submitted.task_id })
      }
      updateLiveRecognitionPage(target.pageId, { taskId: submitted.task_id })
      return submitted
    }))
  }

  async function failInterruptedSubmission(historyPageId: number): Promise<void> {
    const detail = { key: 'recognize.error.submitInterrupted' }
    const { data } = await saveRecognitionPage(historyPageId, {
      status: 'failed', task_id: '', error_message: [detail],
    })
    store.patchPageByHistoryPageId(historyPageId, {
      status: 'failed', taskProgressStatus: undefined, errorMessage: [detail], progressMessage: detail,
    })
    if (data) notifyHistoryPagePatched(historyPagePatchFromPage(data))
  }

  async function runTarget(
    target: RecognitionTarget, historyPageId: number | null, mode: RecognitionMode, engine?: Engine,
  ): Promise<void> {
    const ai = mode === 'ai'
    markPageProcessing(target, { key: ai ? 'recognize.mode.ai' : 'recognize.progress.readInput' }, ai ? 5 : 3)
    let submittedTaskId = ''
    try {
      if (!ai) markPageProcessing(target, { key: 'recognize.progress.submitOmr' }, 8)
      const submitted = await submitRecognitionTask(target, historyPageId, () => {
        if (!ai && !target.inputFileId) throw new ApiError({ key: 'recognize.error.noInputFileId' })
        const input = {
          file_id: target.inputFileId,
          history_page_id: historyPageId,
          target_key: settings.targetKey,
          accidental_mode: settings.accidentalMode,
          instrument_profile: target.instrumentProfile,
        }
        if (ai) return requireData(aiApi.transcribe({ ...input, normalize: true }))
        return requireData(pipelineApi.runByFileId({
          omr_engine: engine,
          ...input,
          polyphony_mode: settings.polyphonyMode,
          measure_number_mode: settings.measureNumberMode,
          ...settings.jianpuLayoutRequest,
        }))
      })
      submittedTaskId = submitted.task_id
      if (!recognitionUnmounted) await receiveResult(target, historyPageId, submittedTaskId, mode)
    } catch (error: unknown) {
      if (recognitionUnmounted) return
      await failTarget(target, historyPageId, error, ai ? 'issue.aiFailed' : 'issue.recognitionFailed')
    } finally {
      if (submittedTaskId) ownedTaskIds.delete(submittedTaskId)
    }
  }

  /** 首次识别必须匹配提交时的模式。恢复任务只按返回类型分发，不能沿用当前工具栏的选择。 */
  async function receiveResult(
    target: RecognitionTarget, historyPageId: number | null, taskId: string, mode?: RecognitionMode,
  ): Promise<void> {
    const result = await waitForTaskResult(taskId, target.pageId)
    if (mode !== 'ai' && isPipelineResponse(result)) {
      return stagePipelineResult(target, taskId, result)
    }
    if (mode !== 'omr' && isAiTranscribeResponse(result)) {
      return applyAiResult(target, result, historyPageId)
    }
    if (mode === 'ai') throw new ApiError({ key: 'recognize.error.aiFormat' })
    if (mode === 'omr') throw new ApiError({ key: 'recognize.error.omrFormat' })
    throw new ApiError({ key: 'recognize.error.unknownResult' })
  }

  async function waitForTaskResult(taskId: string, pageId: string): Promise<NonNullable<TaskResultResponse['result']>> {
    const controller = new AbortController()
    recognitionWaitControllers.add(controller)
    let completed: TaskResultResponse
    try {
      completed = await requireData(taskSession.waitForResult(taskId, (event) => {
        updatePageProgress(pageId, event)
      }, controller.signal))
    } finally {
      recognitionWaitControllers.delete(controller)
    }
    if (!completed.result) {
      throw new ApiError({ key: 'recognize.error.noResult' })
    }
    return completed.result
  }

  async function persistRecognitionTaskId(
    pageId: string,
    historyPageId: number | null,
    taskId: string,
  ): Promise<void> {
    if (!historyPageId) return
    try {
      const patch = { task_id: taskId, status: 'processing' as const, error_message: [] }
      await requireData(saveRecognitionPage(historyPageId, patch))
      notifyHistoryPagePatched({ id: historyPageId, patch })
    } catch (error: unknown) {
      log.addLog(notice('recognize.log.saveTaskIdFailed', { detail: errorNotice(error) }), 'warn')
      updateLiveRecognitionPage(pageId, { taskId })
    }
  }

  async function resumeInterruptedRecognitionTasks(): Promise<void> {
    let stagedPageId: string | undefined
    for (const page of store.currentBatchPages) {
      const taskId = page.taskId
      if (page.status === 'processing' && !taskId && page.historyPageId
          && !ownedLiveRecognitionPageIds.has(page.id)
          && !isLiveRecognitionSubmitting(page.historyPageId)
          && !Object.keys(liveRecognitionTaskPatch(page.historyPageId, page.status)).length) {
        const historyPageId = page.historyPageId
        void trackLiveRecognitionSubmission(historyPageId, () => failInterruptedSubmission(historyPageId))
        continue
      }
      if (page.status === 'processing' && readyOmrPages.get(page.id)?.taskId === taskId) {
        stagedPageId = page.id
        continue
      }
      if (
        page.status !== 'processing'
        || !taskId
        || ownedTaskIds.has(taskId)
        || resumingTaskIds.has(taskId)
      ) {
        continue
      }
      resumingTaskIds.add(taskId)
      store.beginBackgroundTask()
      void resumeInterruptedRecognitionTask(page, taskId).finally(() => {
        resumingTaskIds.delete(taskId)
        store.endBackgroundTask()
      })
    }
    if (stagedPageId) void finalizeReadyMusicXmlBatch(stagedPageId)
  }

  async function resumeInterruptedRecognitionTask(page: TaskPage, taskId: string): Promise<void> {
    const target = targetFromPage(page)
    const historyPageId = page.historyPageId
    if (historyPageId) {
      registerOwnedLiveRecognitionPage(page.id, historyPageId)
      updateLiveRecognitionPage(page.id, { taskId })
    }
    try {
      await receiveResult(target, historyPageId, taskId)
    } catch (error: unknown) {
      if (recognitionUnmounted) return
      await failTarget(target, historyPageId, error, 'issue.resumeFailed')
    }
  }

  return {
    instrumentProfile, selectedPageIds, activePublicationError,
    targetFromPage, instrumentProfileFromText, submitRecognitionTargets,
    resumeInterruptedRecognitionTasks, retryBatchTranscription,
  }
}
