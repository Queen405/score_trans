import { computed, onUnmounted, reactive, ref } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import { pipelineApi } from '../api/pipeline'
import { convertApi } from '../api/convert'
import { buildBatchPersistenceSnapshot } from '../utils/historySavePayload'
import {
  musicXmlBatchExpectation,
  planMusicXmlBatch,
  readyMusicXmlBatch,
  sameMusicXmlBatchSources,
  type ReadyMusicXmlPage,
} from '../utils/musicXmlBatch'
import { renderApi } from '../api/render'
import { syntaxApi } from '../api/syntax'
import { aiApi } from '../api/ai'
import { tasksApi } from '../api/tasks'
import { historyApi } from '../api/history'
import { filesApi } from '../api/files'
import { ApiError, requireData } from '../api/client'
import { isRenderAborted } from '../utils/renderAbort'
import type {
  AiTranscribeResponse,
  AiTranscribedPage,
  HistoryBatch,
  HistoryBatchSaveRequest,
  HistoryPage,
  InstrumentProfile,
  PipelineResponse,
  TaskStatusEvent,
  TaskResultResponse,
  SyntaxDiagnostic,
} from '../models/types'
import type { TaskPage, TaskPageStatus } from '../models/workspace'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import { hashJianpuText } from '../utils/jianpuTextState'
import {
  composeJianpuPageText,
  ensureRecognizedPageTempoHeader,
  ensureRecognizedTempoHeader,
  restoreJianpuPageText,
} from '../utils/jianpuPageSections'
import { buildBatchRenderRequests, renderResponsePageOcrTexts } from '../utils/batchRender'
import { buildHistoryBatchSnapshot, isRecognitionBatchReadyForRender, recognitionBatchPagesForPage } from '../utils/recognitionHistory'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../utils/historyEvents'
import { historyPagePatchFromPage } from '../utils/historyPageState'
import {
  clearLiveRecognitionPage,
  getLiveRecognitionHistoryPageId,
  isLiveRecognitionSubmitting,
  liveRecognitionTaskPatch,
  registerLiveRecognitionPage,
  trackLiveRecognitionSubmission,
  updateLiveRecognitionPage,
} from '../utils/liveRecognitionState'
import { publicationKey, resolveJianpuLayoutConfig } from '../utils/jianpuLayout'
import { recognitionApi } from '../api/recognition'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'

type RecognitionMode = 'omr' | 'ai'

interface RecognitionTarget {
  pageId: string
  inputFileName: string
  inputFileId: string
  instrumentProfile: InstrumentProfile
}

interface PageResult {
  input_file_name: string
  input_file_id: string
  musicxml_file_id: string
  jianpu_text: string
  ocr_text: string
  svg_file_id: string
  overlay_svg_file_id: string
  overlay_file_id?: string
  source_map_file_id?: string
  text_hash?: string
  text_anchors?: PipelineResponse['text_anchors']
  text_anchor_baseline_text?: string
  text_anchor_baseline_anchors?: PipelineResponse['text_anchors']
  text_attachments?: PipelineResponse['text_attachments']
  status: string
  error_message: string
  omr_file_id?: string
  musicxml_text?: string
}

/** 协调一次工作区内的识别任务。按稳定的源页身份等待结果，跨页转写按谱面顺序执行。 */
export function useRecognition() {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()

  const instrumentProfile = ref<InstrumentProfile>('general')
  const selectedPageIds = ref<Set<string>>(new Set())
  type PublicationStatus =
    | { phase: 'checking' }
    | { phase: 'blocked'; errorCount: number; firstError: SyntaxDiagnostic }
    | { phase: 'failed'; detail: string }
    | { phase: 'done'; warningCount: number }

  const batchRenderInFlight = new Map<string, Promise<void>>()
  const publicationStatuses = reactive(new Map<string, { revision: string; status: PublicationStatus }>())
  const readyOmrPages = new Map<string, ReadyMusicXmlPage>()
  const omrFinalizationInFlight = new Map<string, Promise<void>>()
  const ownedTaskIds = new Set<string>()
  const resumingTaskIds = new Set<string>()
  const recognitionWaitControllers = new Set<AbortController>()
  const ownedLiveRecognitionPageIds = new Set<string>()
  let recognitionUnmounted = false

  function registerOwnedLiveRecognitionPage(pageId: string, historyPageId: number | null): void {
    registerLiveRecognitionPage(pageId, historyPageId)
    if (historyPageId) ownedLiveRecognitionPageIds.add(pageId)
  }

  function clearOwnedLiveRecognitionPage(pageId: string): void {
    ownedLiveRecognitionPageIds.delete(pageId)
    clearLiveRecognitionPage(pageId)
  }

  const activePublicationError = computed<SyntaxDiagnostic | null>(() => {
    const batchId = store.currentBatchId
    const pages = store.currentBatchPages
    if (!batchId || pages.some((page) => page.manualJianpu)
      || !isRecognitionBatchReadyForRender(pages.map((page) => page.status))) return null
    const state = publicationStatuses.get(batchId)
    if (state?.status.phase === 'blocked' && state.revision === publicationInputRevision(batchId)) {
      return state.status.firstError
    }
    return null
  })

  function publicationStatusText(state: PublicationStatus): string {
    switch (state.phase) {
      case 'blocked': return t('recognize.publication.blocked', { n: state.errorCount, detail: state.firstError.message })
      case 'failed': return t('recognize.publication.failed', { detail: state.detail })
      case 'done': return state.warningCount
        ? t('recognize.publication.doneWithWarnings', { n: state.warningCount })
        : t('recognize.publication.done')
      case 'checking': return t('recognize.publication.checking')
    }
  }

  onUnmounted(() => {
    recognitionUnmounted = true
    for (const controller of recognitionWaitControllers) controller.abort()
    recognitionWaitControllers.clear()
    for (const pageId of ownedLiveRecognitionPageIds) clearLiveRecognitionPage(pageId)
    ownedLiveRecognitionPageIds.clear()
  })

  function isPreviewable(fileName: string): boolean {
    return /\.(pdf|png|jpe?g|tiff?|webp)$/i.test(fileName)
  }

  function targetFromPage(page: TaskPage, options: { resetInstrumentProfile?: boolean } = {}): RecognitionTarget {
    // Prefer originalFileId for re-recognition if the input temp file was cleaned up
    const fileId = page.originalFileId || page.inputFileId
    const savedProfile = instrumentProfileFromText(page.jianpuText)
    return {
      pageId: page.id,
      inputFileName: page.inputFileName,
      inputFileId: fileId,
      instrumentProfile: options.resetInstrumentProfile
        ? instrumentProfile.value
        : (savedProfile ?? instrumentProfile.value),
    }
  }

  function instrumentProfileFromText(text: string): InstrumentProfile | null {
    const match = text.match(/^\s*instrument\s*=\s*(general|erhu|ruan|zhongruan|guzheng)\s*$/m)
    if (match?.[1] === 'zhongruan') return 'ruan'
    return (match?.[1] as InstrumentProfile | undefined) ?? null
  }

  async function submitRecognitionTargets(targets: RecognitionTarget[], mode: RecognitionMode): Promise<void> {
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
              errorMessage: t('recognize.message.fileLostPatch'),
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
      const detail = errorMessage(error)
      log.addError(t('recognize.log.historyCreateFailed', { detail }))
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
          throw new Error(t('recognize.error.pageMissingHistory', { name: target.inputFileName }))
        }
        registerOwnedLiveRecognitionPage(target.pageId, historyPageId)
        readyOmrPages.delete(target.pageId)
        patchRecognitionPage(target.pageId, {
          historyPageId,
          status: 'processing',
          taskProgressStatus: 'pending',
          progressPercent: 0,
          progressMessage: t('recognize.status.queued'),
          taskId: '',
          ...(isPreviewable(target.inputFileName) ? {
            originalFileId: target.inputFileId,
            originalFileName: target.inputFileName,
          } : {}),
        })
        if (!history.created) {
          await requireData(historyApi.updatePage(historyPageId, {
            status: 'processing',
            task_id: '',
            error_message: '',
          }))
          notifyHistoryPagePatched({
            id: historyPageId,
            patch: {
              status: 'processing',
              error_message: '',
            },
          })
        }
      }
    } catch (error: unknown) {
      for (const target of targets) {
        clearOwnedLiveRecognitionPage(target.pageId)
      }
      const detail = errorMessage(error)
      log.addError(t('recognize.log.historyStatusFailed', { detail }))
      message.error(t('recognize.message.historyStatusFailed', { detail }))
      return
    }

    if (recognitionUnmounted) return
    const label = mode === 'ai' ? t('recognize.mode.ai') : t('recognize.mode.omr')

    for (const target of targets) {
      const historyPageId = historyPageIds.get(target.pageId) ?? null
      store.beginBackgroundTask()
      const run = mode === 'ai'
        ? runAiTarget(target, historyPageId)
        : runPipelineTarget(target, historyPageId)
      void run.finally(() => {
        store.endBackgroundTask()
      })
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
      throw new Error(t('recognize.error.historyIncomplete'))
    }

    const firstTarget = targets[0]
    if (!firstTarget) throw new Error(t('recognize.error.noPageToRecognize'))
    const batchPages = batchPagesForPage(firstTarget.pageId)
    if (!batchPages.length) throw new Error(t('recognize.error.noSourcePage'))
    const batchId = batchPages[0]?.batchId
    if (
      !batchId
      || targets.some((target) => !batchPages.some((page) => page.id === target.pageId))
      || batchPages.some((page) => page.historyPageId !== null)
    ) {
      throw new Error(t('recognize.error.notSameBatch'))
    }

    const selectedPageIds = new Set(targets.map((target) => target.pageId))
    const snapshot = buildHistoryBatchSnapshot(batchPages, selectedPageIds)
    const batchJianpuText = composeJianpuPageText(batchPages)
    const created = await requireData(historyApi.create({
      pages: snapshot.pages,
      jianpu_text: batchJianpuText,
    }))
    if (created.pages.length !== batchPages.length) {
      throw new Error(t('recognize.error.historyPageCountMismatch', {
        expected: batchPages.length,
        actual: created.pages.length,
      }))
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
        errorMessage: '',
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
      if (recognitionUnmounted) throw new ApiError(t('runtime.api.streamCancelled'))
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
    const detail = t('recognize.error.submitInterrupted')
    const { data } = await historyApi.updatePage(historyPageId, {
      status: 'failed', task_id: '', error_message: detail,
    })
    store.patchPageByHistoryPageId(historyPageId, {
      status: 'failed', taskProgressStatus: undefined, errorMessage: detail, progressMessage: detail,
    })
    if (data) notifyHistoryPagePatched(historyPagePatchFromPage(data))
  }

  async function runPipelineTarget(target: RecognitionTarget, historyPageId: number | null): Promise<void> {
    markPageProcessing(target, t('recognize.progress.readInput'), 3)
    let submittedTaskId = ''
    try {
      markPageProcessing(target, t('recognize.progress.submitOmr'), 8)

      const submitted = await submitRecognitionTask(target, historyPageId, () => {
        if (!target.inputFileId) throw new Error(t('recognize.error.noInputFileId'))
        return requireData(pipelineApi.runByFileId({
          file_id: target.inputFileId,
          history_page_id: historyPageId,
          target_key: settings.targetKey,
          accidental_mode: settings.accidentalMode,
          polyphony_mode: settings.polyphonyMode,
          instrument_profile: target.instrumentProfile,
          measure_number_mode: settings.measureNumberMode,
          ...settings.jianpuLayoutRequest,
        }))
      })
      submittedTaskId = submitted.task_id

      if (recognitionUnmounted) return
      const result = await waitForTaskResult(submitted.task_id, target.pageId)
      if (!isPipelineResponse(result)) {
        throw new Error(t('recognize.error.omrFormat'))
      }
      await stagePipelineResult(target, submitted.task_id, result)
    } catch (error: unknown) {
      if (recognitionUnmounted) return
      await failTarget(target, historyPageId, error, t('recognize.fail.recognize'))
    } finally {
      if (submittedTaskId) ownedTaskIds.delete(submittedTaskId)
    }
  }

  async function runAiTarget(target: RecognitionTarget, historyPageId: number | null): Promise<void> {
    markPageProcessing(target, t('recognize.mode.ai'), 5)
    let submittedTaskId = ''
    try {
      const submitted = await submitRecognitionTask(target, historyPageId, () => (
        requireData(aiApi.transcribe({
          file_id: target.inputFileId,
          history_page_id: historyPageId,
          target_key: settings.targetKey,
          accidental_mode: settings.accidentalMode,
          instrument_profile: target.instrumentProfile,
          normalize: true,
        }))
      ))
      submittedTaskId = submitted.task_id

      if (recognitionUnmounted) return
      const response = await waitForTaskResult(submitted.task_id, target.pageId)
      if (!isAiTranscribeResponse(response)) {
        throw new Error(t('recognize.error.aiFormat'))
      }
      if (!response.pages.length) throw new Error(t('recognize.error.aiNoPage'))

      const warnings = collectAiWarnings(response.pages, response.warnings)
      await applyAiResult(target, response, historyPageId, warnings)
    } catch (error: unknown) {
      if (recognitionUnmounted) return
      await failTarget(target, historyPageId, error, t('recognize.fail.aiTranscribe'))
    } finally {
      if (submittedTaskId) ownedTaskIds.delete(submittedTaskId)
    }
  }

  async function waitForTaskResult(taskId: string, pageId: string): Promise<unknown> {
    const controller = new AbortController()
    recognitionWaitControllers.add(controller)
    let completed: TaskResultResponse
    try {
      completed = await requireData(tasksApi.waitForResult(taskId, (event) => {
        updatePageProgress(pageId, event)
      }, controller.signal))
    } finally {
      recognitionWaitControllers.delete(controller)
    }
    if (!completed.result) {
      throw new Error(t('recognize.error.noResult'))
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
      await requireData(historyApi.updatePage(historyPageId, {
        task_id: taskId,
        status: 'processing',
        error_message: '',
      }))
      notifyHistoryPagePatched({
        id: historyPageId,
        patch: {
          task_id: taskId,
          status: 'processing',
          error_message: '',
        },
      })
    } catch (error: unknown) {
      log.addLog(t('recognize.log.saveTaskIdFailed', { detail: errorMessage(error) }), 'warn')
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
      const result = await waitForTaskResult(taskId, page.id)
      if (isPipelineResponse(result)) {
        await stagePipelineResult(target, taskId, result)
        return
      }
      if (isAiTranscribeResponse(result)) {
        if (!result.pages.length) throw new Error(t('recognize.error.aiNoPage'))
        const warnings = collectAiWarnings(result.pages, result.warnings)
        await applyAiResult(target, result, historyPageId, warnings)
        return
      }
      throw new Error(t('recognize.error.unknownResult'))
    } catch (error: unknown) {
      if (recognitionUnmounted) return
      await failTarget(target, historyPageId, error, t('recognize.fail.resume'))
    }
  }

  function isPipelineResponse(value: unknown): value is PipelineResponse {
    if (!value || typeof value !== 'object') return false
    const record = value as Record<string, unknown>
    return typeof record.musicxml_file_id === 'string'
      && typeof record.jianpu_text === 'string'
  }

  function isAiTranscribeResponse(value: unknown): value is AiTranscribeResponse {
    if (!value || typeof value !== 'object') return false
    const record = value as Record<string, unknown>
    return typeof record.merged_jianpu_text === 'string' && Array.isArray(record.pages)
  }

  function patchRecognitionPage(pageId: string, patch: Partial<TaskPage>): void {
    if (store.patchPageById(pageId, patch)) return
    const historyPageId = getLiveRecognitionHistoryPageId(pageId)
    if (historyPageId) {
      store.patchPageByHistoryPageId(historyPageId, patch)
    }
  }

  function updatePageProgress(pageId: string, event: TaskStatusEvent): void {
    if (event.status === 'completed') return
    const failed = event.status === 'failed'
    const patch: Partial<TaskPage> = {
      taskId: event.task_id,
      status: failed ? 'failed' : 'processing',
      taskProgressStatus: event.status,
      progressPercent: Math.max(0, Math.min(99, Math.round(event.percent))),
      progressMessage: taskProgressText(event),
      errorMessage: failed ? taskProgressText(event) : '',
    }
    patchRecognitionPage(pageId, patch)
    updateLiveRecognitionPage(pageId, {
      taskId: event.task_id,
      status: failed ? 'failed' : 'processing',
      taskProgressStatus: event.status,
      progressPercent: patch.progressPercent ?? 0,
      progressMessage: patch.progressMessage ?? '',
      errorMessage: patch.errorMessage ?? '',
    })
    const page = store.pages.find((p) => p.id === pageId)
    const historyPageId = page?.historyPageId ?? getLiveRecognitionHistoryPageId(pageId)
    if (historyPageId) {
      notifyHistoryPagePatched({
        id: historyPageId,
        patch: {
          status: failed ? 'failed' : 'processing',
          error_message: failed ? taskProgressText(event) : '',
        },
      })
    }
  }

  function markPageProcessing(target: RecognitionTarget, messageText: string, percent: number, taskProgressStatus = "pending"): void {
    const patch: Partial<TaskPage> = {
      status: 'processing',
      taskProgressStatus,
      progressPercent: percent,
      progressMessage: messageText,
      errorMessage: '',
    }
    patchRecognitionPage(target.pageId, patch)
    updateLiveRecognitionPage(target.pageId, {
      status: 'processing',
      taskProgressStatus,
      progressPercent: percent,
      progressMessage: messageText,
      errorMessage: '',
    })
    const page = store.pages.find((p) => p.id === target.pageId)
    const historyPageId = page?.historyPageId ?? getLiveRecognitionHistoryPageId(target.pageId)
    if (historyPageId) {
      notifyHistoryPagePatched({
        id: historyPageId,
        patch: { status: 'processing', error_message: '' },
      })
    }
  }

  async function failTarget(
    target: RecognitionTarget,
    historyPageId: number | null,
    error: unknown,
    prefix: string,
  ): Promise<void> {
    let msg = errorMessage(error)
    if (msg === 'Failed to fetch') {
      msg = t('recognize.error.backendDown')
    }
    readyOmrPages.delete(target.pageId)
    if (historyPageId !== null) {
      try {
        const updated = await requireData(historyApi.updatePage(historyPageId, {
          task_id: '', status: 'failed', error_message: msg,
        }))
        notifyHistoryPagePatched(historyPagePatchFromPage(updated))
        notifyHistoryUpdated()
      } catch (error: unknown) {
        log.addLog(t('recognize.log.saveHistoryResultFailed', { detail: errorMessage(error) }), 'warn')
      }
    }
    await clearBatchRenderPagesForPage(target.pageId)
    patchRecognitionPage(target.pageId, {
      taskId: '', status: 'failed', progressPercent: 100,
      progressMessage: msg, errorMessage: msg,
    })
    clearOwnedLiveRecognitionPage(target.pageId)
    void finalizeReadyMusicXmlBatch(target.pageId)
    log.addError(`${prefix}：${target.inputFileName}：${msg}`)
    message.error(`${target.inputFileName}：${msg}`)
  }

  async function persistPageResult(
    target: RecognitionTarget,
    result: PageResult,
    historyPageId: number | null,
  ): Promise<HistoryPage | null> {
    try {
      if (historyPageId) {
        const updated = await requireData(historyApi.updatePage(historyPageId, {
          task_id: '',
          musicxml_file_id: result.musicxml_file_id,
          jianpu_text: result.jianpu_text,
          ocr_text: result.ocr_text,
          svg_file_id: result.svg_file_id,
          overlay_svg_file_id: result.overlay_svg_file_id,
          overlay_file_id: result.overlay_file_id ?? '',
          source_map_file_id: result.source_map_file_id ?? '',
          text_hash: result.text_hash ?? '',
          text_anchors: result.text_anchors ?? [],
          text_anchor_baseline_text: result.text_anchor_baseline_text,
          text_anchor_baseline_anchors: result.text_anchor_baseline_anchors,
          text_attachments: result.text_attachments,
          status: result.status,
          error_message: result.error_message,
          omr_file_id: result.omr_file_id ?? '',
          original_musicxml: result.musicxml_text ?? '',
          working_musicxml: result.musicxml_text ?? '',
          deleted_source_ids: [],
          recognition_candidate_selections: {},
        }))
        syncStoreFromHistoryPage(target.pageId, updated)
        notifyHistoryPagePatched(historyPagePatchFromPage(updated))
        return updated
      } else {
        const created = await requireData(historyApi.create({
          pages: [{
            input_file_name: result.input_file_name,
            input_file_id: result.input_file_id,
            task_id: '',
            musicxml_file_id: result.musicxml_file_id,
            jianpu_text: result.jianpu_text,
            ocr_text: result.ocr_text,
            svg_file_id: result.svg_file_id,
            overlay_svg_file_id: result.overlay_svg_file_id,
            overlay_file_id: result.overlay_file_id ?? '',
            source_map_file_id: result.source_map_file_id ?? '',
            text_hash: result.text_hash ?? '',
            text_anchors: result.text_anchors ?? [],
            text_anchor_baseline_text: result.text_anchor_baseline_text,
            text_anchor_baseline_anchors: result.text_anchor_baseline_anchors,
            text_attachments: result.text_attachments ?? [],
            status: result.status,
            error_message: result.error_message,
            omr_file_id: result.omr_file_id ?? '',
            original_musicxml: result.musicxml_text ?? '',
            working_musicxml: result.musicxml_text ?? '',
            deleted_source_ids: [],
          }],
        }))
        const pageId = created.pages[0]?.id
        if (pageId) {
          store.patchPageById(target.pageId, {
            historyPageId: pageId,
            historyBatchId: created.id,
            ...(created.display_name ? { batchLabel: created.display_name } : {}),
          })
        }
        const createdPage = created.pages[0]
        if (createdPage) {
          syncStoreFromHistoryPage(target.pageId, createdPage)
          notifyHistoryPagePatched(historyPagePatchFromPage(createdPage))
        }
        notifyHistoryUpdated()
        return createdPage ?? null
      }
    } catch (error: unknown) {
      log.addLog(t('recognize.log.saveHistoryResultFailed', { detail: errorMessage(error) }), 'warn')
      return null
    }
  }

  function syncStoreFromHistoryPage(pageId: string, page: HistoryPage): void {
    const existing = store.pages.find((entry) => entry.id === pageId)
      ?? store.pages.find((entry) => entry.historyPageId === page.id)
    const hasTextAnchorBaseline = page.text_anchor_baseline_text !== undefined
      && page.text_anchor_baseline_anchors !== undefined
    const patch = {
      historyPageId: page.id,
      taskId: page.task_id || '',
      musicxmlFileId: page.musicxml_file_id,
      jianpuText: page.jianpu_text,
      ocrText: page.ocr_text,
      svgFileId: page.svg_file_id,
      overlayFileId: page.overlay_file_id || page.overlay_svg_file_id || '',
      sourceMapFileId: page.source_map_file_id ?? '',
      textHash: page.text_hash ?? '',
      textAnchors: page.text_anchors ?? [],
      textAnchorBaselineText: hasTextAnchorBaseline
        ? page.text_anchor_baseline_text
        : page.jianpu_text,
      textAnchorBaselineAnchors: hasTextAnchorBaseline
        ? page.text_anchor_baseline_anchors
        : (page.text_anchors ?? []),
      textAttachments: page.text_attachments ?? [],
      svgFileIds: existing?.svgFileId === page.svg_file_id && existing.svgFileIds.length
        ? existing.svgFileIds : (page.svg_file_id ? [page.svg_file_id] : []),
      historyBatchId: page.batch_id ?? null,
      status: page.status as TaskPageStatus,
      progressPercent: page.status === 'processing' ? 99 : 100,
      progressMessage: page.status === 'completed'
          ? t('recognize.progress.done')
        : page.status === 'transcription_pending'
          ? t('recognize.transcription.pagePending')
          : page.status === 'processing'
            ? (page.error_message || t('recognize.progress.rerendering'))
            : page.error_message,
      errorMessage: page.error_message,
      omrFileId: page.omr_file_id ?? '',
      originalMusicxml: page.original_musicxml ?? '',
      workingMusicxml: page.working_musicxml ?? '',
      deletedSourceIds: page.deleted_source_ids ?? [],
      recognitionCandidateSelections: page.recognition_candidate_selections ?? {},
      ...liveRecognitionTaskPatch(page.id, page.status),
    }
    if (!store.patchPageById(pageId, patch)) {
      store.patchPageByHistoryPageId(page.id, patch)
    }
  }

  async function stagePipelineResult(
    target: RecognitionTarget,
    taskId: string,
    result: PipelineResponse,
  ): Promise<void> {
    const page = store.pages.find((entry) => entry.id === target.pageId)
    if (page?.taskId !== taskId || recognitionUnmounted) return
    readyOmrPages.set(page.id, { taskId, result })
    markPageProcessing(target, t('recognize.progress.finalizingBatch'), 99, 'completed')
    await finalizeReadyMusicXmlBatch(page.id)
  }

  async function finalizeReadyMusicXmlBatch(pageId: string, retry = false): Promise<void> {
    const batchId = batchPagesForPage(pageId)[0]?.batchId
    if (!batchId || recognitionUnmounted) return
    const inFlight = omrFinalizationInFlight.get(batchId)
    if (inFlight) return inFlight
    const finalize = (async () => {
      try {
        // If the editor changes during conversion, take another current snapshot.
        for (let attempt = 0; attempt < 2; attempt += 1) {
          if (await finalizeMusicXmlSnapshot(pageId, batchId, retry)) return
        }
        if (!recognitionUnmounted) throw new Error(t('recognize.error.batchChanged'))
      } catch (error: unknown) {
        if (recognitionUnmounted) return
        const detail = errorMessage(error)
        log.addLog(t('recognize.log.finalizeBatchFailed', { detail }), 'warn')
        if (error instanceof ApiError && error.code === 'history_write_conflict') {
          message.warning(t('recognize.error.batchChanged'))
          return
        }
        try {
          const saved = await saveUntranscribedPages(pageId, batchId, detail)
          if (saved) {
            message.warning(t('recognize.transcription.savedForRetry', { n: saved }))
            return
          }
        } catch (saveError: unknown) {
          log.addLog(t('recognize.log.saveHistoryResultFailed', { detail: errorMessage(saveError) }), 'warn')
        }
        for (const page of batchPagesForPage(pageId)) {
          const task = readyOmrPages.get(page.id)
          if (task) void recognitionApi.phase(task.taskId, 'failed')
        }
        message.error(t('recognize.log.finalizeBatchFailed', { detail }))
      }
    })()
    omrFinalizationInFlight.set(batchId, finalize)
    try {
      await finalize
    } finally {
      if (omrFinalizationInFlight.get(batchId) === finalize) {
        omrFinalizationInFlight.delete(batchId)
      }
    }
  }

  async function saveUntranscribedPages(pageId: string, batchId: string, detail: string): Promise<number> {
    const candidates = batchPagesForPage(pageId)
    const historyBatchId = historyBatchIdForPages(candidates)
    if (candidates[0]?.batchId !== batchId || historyBatchId === null) return 0
    const readyById = new Map(candidates.flatMap((page) => {
      const ready = readyOmrPages.get(page.id)
      return page.historyPageId !== null && ready && ready.taskId === page.taskId
        ? [[page.historyPageId, { page, ready }] as const] : []
    }))
    if (!readyById.size) return 0

    let originalVersions: Map<number, string | null | undefined> | undefined
    for (let attempt = 0; attempt < 2; attempt += 1) {
      const persisted = await requireData(historyApi.get(historyBatchId))
      const versions = (originalVersions ??= new Map(
        persisted.pages.map((page) => [page.id, page.working_musicxml_sha256]),
      ))
      const accepted = new Set<number>()
      const pages: HistoryBatchSaveRequest['pages'] = persisted.pages.map((page) => {
        const entry = readyById.get(page.id)
        const stored = {
          ...page,
          page_id: page.id,
          text_attachments: page.text_attachments ?? [],
          overlay_file_id: page.overlay_file_id || page.overlay_svg_file_id || '',
          source_map_file_id: page.source_map_file_id ?? '',
          text_hash: page.text_hash ?? '',
          text_anchors: page.text_anchors ?? [],
          omr_file_id: page.omr_file_id ?? '',
          deleted_source_ids: page.deleted_source_ids ?? [],
        }
        if (!entry || page.task_id !== entry.ready.taskId || page.input_file_id !== entry.page.inputFileId
            || page.source_rotation !== entry.page.sourceRotation
            || versions.get(page.id) !== page.working_musicxml_sha256
            || (entry.page.workingMusicxml && entry.page.workingMusicxml !== page.working_musicxml)) return stored
        const result = entry.ready.result
        const split = splitJianpuAndOcr(result.jianpu_text)
        accepted.add(page.id)
        return {
          ...stored,
          task_id: '',
          status: 'transcription_pending',
          error_message: [...new Set([detail, ...(result.warnings ?? [])])].join('; '),
          musicxml_file_id: result.musicxml_file_id,
          notation_options: result.notation_options,
          original_musicxml: result.musicxml_text ?? '',
          working_musicxml: result.musicxml_text ?? '',
          jianpu_text: split.jianpuText,
          text_hash: result.text_hash ?? '',
          text_anchors: result.text_anchors ?? [],
          text_anchor_baseline_text: split.jianpuText,
          text_anchor_baseline_anchors: result.text_anchors ?? [],
          text_attachments: result.text_attachments ?? [],
          ocr_text: returnedPipelineOcrText(result) || split.ocrText,
          svg_file_id: result.svg_file_id,
          overlay_file_id: result.overlay_file_id || result.overlay_svg_file_id || '',
          source_map_file_id: result.source_map_file_id ?? '',
          omr_file_id: result.omr_file_id ?? '',
          deleted_source_ids: [],
          recognition_candidate_selections: {},
        }
      })
      if (!accepted.size) return 0
      const response = await historyApi.saveBatch(historyBatchId, {
        source: 'auto',
        expected: musicXmlBatchExpectation(persisted),
        jianpu_text: persisted.jianpu_text ?? '',
        pages,
        render_page_file_ids: [],
        render_page_ocr_texts: persisted.render_page_ocr_texts ?? [],
        render_output_stale: true,
        render_layout_key: '',
        render_layout_override: persisted.render_layout_override,
      })
      if (response.error?.code === 'history_write_conflict' && attempt === 0) continue
      if (response.error) throw response.error
      const saved = response.data
      if (recognitionUnmounted) return accepted.size
      for (const page of saved.pages) {
        if (!accepted.has(page.id)) continue
        const { page: original, ready } = readyById.get(page.id)!
        const local = store.pages.find((candidate) => candidate.id === original.id)
        if (local?.taskId === ready.taskId && local.sourceRotation === original.sourceRotation
            && local.workingMusicxml === original.workingMusicxml) {
          syncStoreFromHistoryPage(original.id, page)
          if (readyOmrPages.get(original.id) === ready) readyOmrPages.delete(original.id)
          clearOwnedLiveRecognitionPage(original.id)
        }
        notifyHistoryPagePatched(historyPagePatchFromPage(page))
      }
      store.setBatchRenderPageFileIds([], batchId)
      notifyHistoryUpdated()
      return accepted.size
    }
    return 0
  }

  async function retryBatchTranscription(): Promise<void> {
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

  async function finalizeMusicXmlSnapshot(pageId: string, batchId: string, retry: boolean): Promise<boolean> {
    const pages = batchPagesForPage(pageId)
    const hasRetryPages = pages.some((page) => page.status === 'transcription_pending')
    const canRetry = retry && hasRetryPages && pages.every((page) => page.status !== 'processing' && page.status !== 'pending')
    const ready = readyMusicXmlBatch(pages, readyOmrPages) ?? (canRetry ? new Map<string, ReadyMusicXmlPage>() : null)
    if (!ready || recognitionUnmounted) return true
    const historyBatchId = historyBatchIdForPages(pages)
    if (historyBatchId === null) return true
    const batchText = store.batchJianpuTextFor(batchId)
    const revision = JSON.stringify(store.captureBatchChangeRevision(batchId))
    const isCurrent = () => !recognitionUnmounted
      && store.batchJianpuTextFor(batchId) === batchText
      && JSON.stringify(store.captureBatchChangeRevision(batchId)) === revision
      && sameMusicXmlBatchSources(pages, batchPagesForPage(pageId))
    const persisted = await requireData(historyApi.get(historyBatchId))
    if (!isCurrent()) return false
    if (persisted.pages.length !== pages.length || persisted.pages.some(
      (page, index) => page.id !== pages[index]?.historyPageId || page.task_id !== pages[index]?.taskId,
    )) {
      throw new Error(t('recognize.error.batchChanged'))
    }
    const sourceChanged = persisted.pages.some((savedPage, index) => {
      const local = pages[index]!
      return local.musicxmlFileId !== (savedPage.musicxml_file_id ?? '')
        || (!!local.workingMusicxml && local.workingMusicxml !== savedPage.working_musicxml)
    })
    if (sourceChanged) {
      throw new ApiError(t('recognize.error.batchChanged'), 'validation', undefined, 'history_write_conflict')
    }

    const keepDraft = store.isBatchJianpuDirty(batchId)
    const savedText = hasRetryPages || persisted.pending_jianpu_page_ids?.length
      ? persisted.jianpu_text ?? '' : restoreJianpuPageText(persisted.jianpu_text ?? '', pages)
    if (!keepDraft && savedText !== batchText) throw new Error(t('recognize.error.batchChanged'))
    const hydrated = pages.map((page, index) => ({
      ...page,
      originalMusicxml: persisted.pages[index]?.original_musicxml ?? page.originalMusicxml,
      workingMusicxml: persisted.pages[index]?.working_musicxml ?? '',
    }))
    const savedOptions = new Map(hydrated.map((page, index) => [page.id, persisted.pages[index]?.notation_options]))
    const pending = new Set(store.batchJianpuPendingPageIdsFor(batchId))
    const savedPending = new Set(persisted.pending_jianpu_page_ids ?? [])
    for (const page of hydrated) {
      if (page.historyPageId !== null && savedPending.has(page.historyPageId)) pending.add(page.id)
    }
    const { inputs, activeBodies, retainedIds } = planMusicXmlBatch(hydrated, batchText, ready, savedOptions, pending)
    const taskIds = [...ready.values()].map(page => page.taskId)
    for (const id of taskIds) await recognitionControl(() => recognitionApi.phase(id, 'transcribing'))
    const firstScoreIndex = inputs.findIndex((page) => page.kind !== 'gap')
    const options = ready.values().next().value?.result.notation_options ?? {
      target_key: settings.targetKey,
      accidental_mode: settings.accidentalMode,
      polyphony_mode: settings.polyphonyMode,
    }
    const converted = await requireData(convertApi.musicxmlBatchToJianpu({
      ...options,
      pages: inputs,
    }))
    if (!isCurrent()) return false

    const convertedById = new Map(converted.pages.map((page) => [page.page_id, page]))
    if (convertedById.size !== inputs.filter((page) => page.kind === 'musicxml').length
        || inputs.some((page) => page.kind === 'musicxml' && !convertedById.has(page.page_id))) {
      throw new Error(t('recognize.error.omrFormat'))
    }
    const nextPages = await Promise.all(hydrated.map(async (page, index) => {
      const doc = convertedById.get(page.id)
      if (!doc) return page
      const result = ready.get(page.id)?.result
      const text = ensureRecognizedPageTempoHeader(doc.jianpu_text, index === firstScoreIndex ? 0 : 1)
      const sourceAnchors = doc.text_anchors ?? []
      const alignment = reconcileTextAnchors(doc.jianpu_text, text, sourceAnchors)
      const anchors = alignment.reconciled
        ? alignment.anchors
        : sourceAnchors.map((anchor) => ({ ...anchor, valid: false }))
      const textHash = text === doc.jianpu_text && doc.text_hash ? doc.text_hash : await hashJianpuText(text)
      const warnings = [...new Set([...(result?.warnings ?? []), ...(doc.warnings ?? [])])]
      const preservePreview = !keepDraft && !retainedIds.has(page.id) && index === firstScoreIndex && (result
        ? splitJianpuAndOcr(result.jianpu_text).jianpuText.trim() === doc.jianpu_text.trim()
        : page.jianpuText === text && page.textHash === textHash)
      const svgFileIds = preservePreview
        ? (result ? renderPageIds(result.render_pages, result.svg_file_id) : page.svgFileIds)
        : []
      if (keepDraft || retainedIds.has(page.id)) {
        pending.add(page.id)
      } else {
        activeBodies[index] = text
      }
      return {
        ...page,
        ...(result ? {
          musicxmlFileId: result.musicxml_file_id,
          musicxmlText: '',
          originalMusicxml: result.musicxml_text ?? '',
          workingMusicxml: result.musicxml_text ?? '',
          overlayFileId: result.overlay_file_id || result.overlay_svg_file_id || '',
          sourceMapFileId: result.source_map_file_id ?? '',
          omrFileId: result.omr_file_id ?? '',
          deletedSourceIds: [],
          recognitionCandidateSelections: {},
          textAttachments: result.text_attachments ?? [],
          ocrText: returnedPipelineOcrText(result) || splitJianpuAndOcr(result.jianpu_text).ocrText,
          originalFileName: isPreviewable(page.inputFileName) ? page.inputFileName : '',
          originalFileId: isPreviewable(page.inputFileName) ? page.inputFileId : '',
        } : {}),
        ...(result || page.status === 'transcription_pending' ? {
          taskId: '',
          status: 'completed' as const,
          progressPercent: 100,
          progressMessage: t('recognize.progress.done'),
        } : {}),
        jianpuText: text,
        jianpuDirty: false,
        textHash,
        textAnchors: anchors,
        textAnchorBaselineText: text,
        textAnchorBaselineAnchors: anchors,
        svgFileId: svgFileIds[0] ?? '',
        svgFileIds,
        errorMessage: warnings.length ? warnings.join('; ')
          : (result || page.status === 'transcription_pending' ? '' : page.errorMessage),
      }
    }))
    if (!isCurrent()) return false

    const nextText = keepDraft ? persisted.jianpu_text ?? '' : composeJianpuPageText(
      nextPages.map((page, index) => ({ ...page, jianpuText: activeBodies[index] })),
    )
    const snapshot = buildBatchPersistenceSnapshot({
      pages: nextPages,
      jianpuText: nextText,
      renderPageFileIds: [],
      renderPageOcrTexts: store.batchRenderPageOcrTextsFor(batchId),
      renderOutputStale: true,
      renderLayoutKey: '',
      renderLayoutOverride: store.batchLayoutOverrideFor(batchId),
      source: 'auto',
      pendingPageIds: pending,
      notationOptions: new Map(inputs.filter((page) => page.kind === 'musicxml')
        .map((page) => [page.page_id, page.options ?? options])),
    })
    if (snapshot.kind !== 'update') return true
    for (const id of taskIds) await recognitionControl(() => recognitionApi.phase(id, 'saving'))
    if (!isCurrent()) return false
    const saved = await requireData(historyApi.saveBatch(historyBatchId, {
      ...snapshot.request,
      expected: musicXmlBatchExpectation(persisted),
    }))
    const draftChanged = !isCurrent()
    if (recognitionUnmounted) return true
    for (const page of nextPages) {
      if (!convertedById.has(page.id)) continue
      const current = store.pages.find((entry) => entry.id === page.id)
      const previous = pages.find((entry) => entry.id === page.id)
      if (current?.taskId !== previous?.taskId || current?.sourceRotation !== previous?.sourceRotation
          || current?.workingMusicxml !== previous?.workingMusicxml || current?.musicxmlFileId !== previous?.musicxmlFileId) continue
      store.patchPageById(page.id, page)
      readyOmrPages.delete(page.id)
      clearOwnedLiveRecognitionPage(page.id)
      if (draftChanged) pending.add(page.id)
      const savedPage = saved.pages.find((entry) => entry.id === page.historyPageId)
      if (savedPage) notifyHistoryPagePatched(historyPagePatchFromPage(savedPage))
      for (const warning of convertedById.get(page.id)?.warnings ?? []) log.addLog(warning, 'warn')
      if (ready.has(page.id)) log.addLog(t('recognize.log.recognizeDone', { name: page.inputFileName }))
    }
    if (!keepDraft && !draftChanged) store.setBatchJianpuText(nextText, false, batchId)
    for (const id of pending) store.markBatchJianpuPagePending(id, batchId)
    store.setBatchRenderPageFileIds([], batchId)
    notifyHistoryUpdated()
    void maybeRenderCompletedBatchForPage(pageId, saved)
    return true
  }

  async function applyAiResult(
    target: RecognitionTarget,
    response: AiTranscribeResponse,
    historyPageId: number | null,
    warnings: string[],
  ): Promise<void> {
      const taskId = store.pages.find(page => page.id === target.pageId)?.taskId
      const batchPageIndex = batchPagesForPage(target.pageId)
        .findIndex((page) => page.id === target.pageId)
      const mergedJianpuText = ensureRecognizedPageTempoHeader(
        response.merged_jianpu_text,
        batchPageIndex,
      )
      const svgFileId = ''
      const svgFileIds: string[] = []
      patchRecognitionPage(target.pageId, {
        inputFileName: target.inputFileName,
        inputFileId: target.inputFileId,
        originalFileName: target.inputFileName,
        originalFileId: target.inputFileId,
        musicxmlFileId: '',
        musicxmlText: '',
        jianpuText: mergedJianpuText,
        textAnchors: [],
        textAnchorBaselineText: mergedJianpuText,
        textAnchorBaselineAnchors: [],
        ocrText: '',
        jianpuDirty: false,
        svgFileId,
        svgFileIds,
        taskId: '',
        status: 'completed',
        progressPercent: 100,
        progressMessage: t('recognize.progress.aiDone'),
        errorMessage: warnings.join('; '),
      })
      const pageResult: PageResult = {
        input_file_name: target.inputFileName,
        input_file_id: target.inputFileId,
        musicxml_file_id: '',
        jianpu_text: mergedJianpuText,
        ocr_text: '',
        svg_file_id: svgFileId,
        overlay_svg_file_id: '',
        text_anchors: [],
        text_anchor_baseline_text: mergedJianpuText,
        text_anchor_baseline_anchors: [],
        status: 'completed',
        error_message: warnings.join('; '),
      }
      if (taskId) await recognitionApi.phase(taskId, 'saving')
      const savedPage = await persistPageResult(target, pageResult, historyPageId)
      await syncBatchJianpuTextForPage(target.pageId)
      if (taskId && !savedPage) await recognitionApi.phase(taskId, 'failed')
      if (savedPage) notifyHistoryUpdated()
      void finalizeReadyMusicXmlBatch(target.pageId)
      void maybeRenderCompletedBatchForPage(target.pageId)
      clearOwnedLiveRecognitionPage(target.pageId)
      if (warnings.length) {
        log.addLog(t('recognize.log.aiDone', { name: target.inputFileName }))
        message.warning(warnings.slice(0, 3).join('; '))
      } else {
        log.addLog(t('recognize.log.aiDone', { name: target.inputFileName }))
        message.success(t('recognize.message.aiDone', { name: target.inputFileName }))
      }
    }

  function collectAiWarnings(pages: AiTranscribedPage[], responseWarnings: string[] | undefined): string[] {
    return [
      ...(responseWarnings ?? []),
      ...pages.flatMap((page) => [...(page.validation_errors ?? []), ...(page.warnings ?? [])]),
    ]
  }

  function taskProgressText(event: TaskStatusEvent): string {
    if (event.status === 'pending') return t('recognize.status.queued')
    if (event.status === 'failed') return event.error || event.message || t('recognize.progress.taskFailed')
    return event.message || event.stage || t('recognize.progress.processing')
  }

  function renderPageIds(pages: PipelineResponse['render_pages'], fallback: string): string[] {
    const ids = (pages ?? []).map((page) => page.svg_file_id).filter(Boolean)
    return ids.length ? ids : (fallback ? [fallback] : [])
  }

  function publicationInputRevision(batchId: string): string {
    return JSON.stringify([
      store.batchJianpuTextFor(batchId),
      store.captureBatchChangeRevision(batchId),
      store.batchJianpuPendingPageIdsFor(batchId),
      store.pages.filter((page) => page.batchId === batchId).map((page) => [
        page.id, page.historyPageId, page.status, page.taskId, page.inputFileId,
        page.sourceRotation, page.musicxmlFileId, page.jianpuText, page.textHash, page.ocrText,
      ]),
      resolveJianpuLayoutConfig(settings.jianpuLayoutRequest, store.batchLayoutOverrideFor(batchId)),
      settings.targetKey, settings.accidentalMode, settings.measureNumberMode, instrumentProfile.value,
    ])
  }

  async function maybeRenderCompletedBatchForPage(pageId: string, savedBatch?: HistoryBatch): Promise<void> {
    const batchPages = batchPagesForPage(pageId)
    const batchId = batchPages[0]?.batchId
    if (!batchId || !isRecognitionBatchReadyForRender(batchPages.map((page) => page.status))) return

    const currentRender = batchRenderInFlight.get(batchId)
    if (currentRender) return currentRender

    const controller = new AbortController()
    recognitionWaitControllers.add(controller)
    const render = (async () => {
      let revision: string | undefined
      const isCurrent = () => !recognitionUnmounted && !controller.signal.aborted
        && revision === publicationInputRevision(batchId)
      const record = (status: PublicationStatus) => {
        if (revision !== undefined && isCurrent()) publicationStatuses.set(batchId, { revision, status })
      }
      try {
        if (!savedBatch) await syncBatchJianpuTextForPage(pageId)
        if (recognitionUnmounted) return
        const currentPages = batchPagesForPage(pageId)
        if (currentPages[0]?.batchId !== batchId
            || !isRecognitionBatchReadyForRender(currentPages.map((page) => page.status))
            || store.batchJianpuPendingPageIdsFor(batchId).length) return

        const batchText = store.batchJianpuTextFor(batchId)
        const sourcePages = buildBatchRenderRequests(currentPages, {
          jianpuText: batchText,
          fallbackTitle: t('recognize.render.jianpuTitle'),
        })
        if (!sourcePages.length) return
        const pages = sourcePages.map((page, index) => ({
          ...page,
          text_anchors: currentPages[index]?.textAnchors ?? [],
        }))
        const layoutOverride = store.batchLayoutOverrideFor(batchId)
        const layoutConfig = resolveJianpuLayoutConfig(settings.jianpuLayoutRequest, layoutOverride)
        const historyBatchId = historyBatchIdForPages(currentPages)
        revision = publicationInputRevision(batchId)
        record({ phase: 'checking' })
        const saved = savedBatch ?? (historyBatchId
          ? await requireData(historyApi.get(historyBatchId, false))
          : null)
        if (!isCurrent()) return
        if (saved) {
          const savedText = saved.jianpu_text ?? ''
          if (!saved.render_state_revision || saved.pending_jianpu_page_ids?.length
              || (savedText !== batchText && restoreJianpuPageText(savedText, currentPages) !== batchText)
              || saved.pages.length !== currentPages.length
              || saved.pages.some((page, index) => {
                const local = currentPages[index]
                return local?.historyPageId !== page.id || local.taskId !== page.task_id
                  || local.musicxmlFileId !== page.musicxml_file_id || local.textHash !== (page.text_hash ?? '')
              })) return
        }

        const validation = await requireData(
          syntaxApi.validate({ jianpu_text: batchText, purpose: 'publication' }, controller.signal),
        )
        if (!isCurrent()) return
        const errors = validation.diagnostics.filter((entry) => entry.severity === 'error')
        const firstError = errors[0]
        if (firstError) {
          const status = { phase: 'blocked' as const, errorCount: errors.length, firstError }
          record(status)
          log.addLog(publicationStatusText(status), 'warn')
          return
        }

        const result = await requireData(renderApi.batchA4({
          pages,
          source_pages: sourcePages,
          strict_syntax: true,
          render_page_ocr_texts: batchRenderPageOcrTextsForRequest(batchId),
          target_key: settings.targetKey,
          accidental_mode: settings.accidentalMode,
          instrument_profile: currentPages
            .map((page) => instrumentProfileFromText(page.jianpuText))
            .find((profile): profile is InstrumentProfile => profile !== null)
            ?? instrumentProfile.value,
          measure_number_mode: settings.measureNumberMode,
          initial_measure_number: 1,
          ...layoutConfig,
        }, controller.signal))
        if (!isCurrent()) return
        const ids = result.pages.map((page) => page.svg_file_id).filter(Boolean)
        if (!ids.length) throw new Error(t('recognize.publication.empty'))
        const layoutKey = publicationKey(layoutConfig, settings, 1)
        const ocrTexts = renderResponsePageOcrTexts(result.pages)
        if (historyBatchId !== null && saved) {
          await requireData(historyApi.updateRenderState(historyBatchId, {
            render_page_file_ids: ids,
            render_page_ocr_texts: ocrTexts,
            render_output_stale: false,
            render_layout_key: layoutKey,
            render_layout_override: layoutOverride,
            expected_render_state_revision: saved.render_state_revision,
          }))
          notifyHistoryUpdated()
        }
        if (!isCurrent()) return
        store.setBatchRenderPageFileIds(ids, batchId, layoutKey)
        store.setBatchRenderPageOcrTexts(ocrTexts, false, batchId)
        store.markBatchRenderPageOcrClean(batchId)
        const status = {
          phase: 'done' as const,
          warningCount: validation.diagnostics.filter((entry) => entry.severity === 'warning').length,
        }
        record(status)
        log.addLog(publicationStatusText(status), status.warningCount ? 'warn' : 'info')
      } catch (error: unknown) {
        if (isRenderAborted(error) || recognitionUnmounted || (revision !== undefined && !isCurrent())) return
        const status = { phase: 'failed' as const, detail: errorMessage(error) }
        record(status)
        log.addLog(publicationStatusText(status), 'warn')
      } finally {
        const state = publicationStatuses.get(batchId)
        if (state?.revision === revision && state?.status.phase === 'checking') {
          publicationStatuses.delete(batchId)
        }
      }
    })()
    batchRenderInFlight.set(batchId, render)
    try {
      await render
    } finally {
      recognitionWaitControllers.delete(controller)
      if (batchRenderInFlight.get(batchId) === render) {
        batchRenderInFlight.delete(batchId)
      }
    }
  }

  async function clearBatchRenderPagesForTargets(
    targets: RecognitionTarget[],
    options: { preserveJianpuText?: boolean } = {},
  ): Promise<void> {
    const batchIds = new Set<string>()
    for (const target of targets) {
      const page = store.pages.find((entry) => entry.id === target.pageId)
      if (page?.batchId) batchIds.add(page.batchId)
    }
    for (const batchId of batchIds) {
      if (!options.preserveJianpuText && !store.isBatchJianpuDirty(batchId)) {
        store.setBatchJianpuText('', false, batchId)
      }
      await clearBatchRenderPages(batchId)
    }
  }

  async function clearBatchRenderPagesForPage(pageId: string): Promise<void> {
    const page = store.pages.find((entry) => entry.id === pageId)
    if (!page?.batchId) return
    await clearBatchRenderPages(page.batchId)
  }

  async function clearBatchRenderPages(batchId: string): Promise<void> {
    store.setBatchRenderPageFileIds([], batchId)
    const historyBatchId = historyBatchIdForPages(store.pages.filter((page) => page.batchId === batchId))
    if (!historyBatchId) return
    try {
      await requireData(historyApi.updateRenderState(historyBatchId, {
        render_page_file_ids: [],
        render_page_ocr_texts: store.batchRenderPageOcrTextsFor(batchId),
        render_output_stale: true,
        render_layout_key: '',
        render_layout_override: store.batchLayoutOverrideFor(batchId),
      }))
      notifyHistoryUpdated()
    } catch (error: unknown) {
      log.addLog(t('recognize.log.clearRenderFailed', { detail: errorMessage(error) }), 'warn')
    }
  }

  function batchPagesForPage(pageId: string): TaskPage[] {
    return recognitionBatchPagesForPage(
      store.pages,
      pageId,
      getLiveRecognitionHistoryPageId(pageId),
    )
  }

  function batchRenderPageOcrTextsForRequest(batchId: string | undefined) {
    if (!batchId) return []
    const entries = store.batchRenderPageOcrTextsFor(batchId)
    if (store.isBatchRenderPageOcrDirty(batchId)) return entries
    return entries.filter((item) => item.ocr_text.trim())
  }

  function returnedPipelineOcrText(result: PipelineResponse): string {
    return result.ocr_text || result.render_pages?.find((page) => page.ocr_text)?.ocr_text || ''
  }

  async function syncBatchJianpuTextForPage(pageId: string): Promise<void> {
    const batchPages = batchPagesForPage(pageId)
    const batchId = batchPages[0]?.batchId
    if (!batchId) return
    if (store.isBatchJianpuDirty(batchId) || store.batchJianpuPendingPageIdsFor(batchId).length) {
      store.markBatchJianpuPagePending(pageId, batchId)
      return
    }
    const text = ensureRecognizedTempoHeader(composeJianpuPageText(batchPages))
    store.setBatchJianpuText(text, false, batchId)
    const historyBatchId = historyBatchIdForPages(batchPages)
    if (!historyBatchId) return
    try {
      await requireData(historyApi.updateBatchJianpuText(historyBatchId, { jianpu_text: text, source: 'auto' }))
    } catch (error: unknown) {
      log.addLog(t('recognize.log.saveBatchJianpuFailed', { detail: errorMessage(error) }), 'warn')
    }
  }

  function historyBatchIdForPages(batchPages: TaskPage[]): number | null {
    return batchPages.find((page) => page.historyBatchId != null)?.historyBatchId ?? null
  }

  function errorMessage(error: unknown): string {
    return error instanceof Error ? error.message : String(error)
  }

  return {
    instrumentProfile, selectedPageIds, activePublicationError, isPreviewable,
    targetFromPage, instrumentProfileFromText, submitRecognitionTargets,
    resumeInterruptedRecognitionTasks, retryBatchTranscription, errorMessage,
  }
}
