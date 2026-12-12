import { notice, errorNotice, distinctMessages, type LocalizedMessage } from '../i18n/notice'
import { renderResponsePageIds } from '../utils/batchRender'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import { convertApi } from '../api/convert'
import { buildBatchPersistenceSnapshot } from '../utils/historySavePayload'
import {
  musicXmlBatchExpectation,
  planMusicXmlBatch,
  readyMusicXmlBatch,
  sameMusicXmlBatchSources,
  type ReadyMusicXmlPage,
} from '../utils/musicXmlBatch'
import { historyApi } from '../api/history'
import { ApiError, requireData } from '../api/client'
import type { HistoryBatch, HistoryBatchSaveRequest, HistoryPage, PipelineResponse } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import { hashJianpuText } from '../utils/jianpuTextState'
import { composeJianpuPageText, ensureRecognizedPageTempoHeader, restoreJianpuPageText } from '../utils/jianpuPageSections'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../utils/historyEvents'
import { historyPagePatchFromPage } from '../utils/historyPageState'
import { recognitionApi } from '../api/recognition'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import { type RecognitionTarget, isPreviewable, returnedPipelineOcrText, historyBatchIdForPages } from '../utils/recognitionResults'
interface BatchTranscriptionOptions {
  isClosed: () => boolean
  markPageProcessing: (target: RecognitionTarget, message: LocalizedMessage, percent: number, status?: string) => void
  batchPagesForPage: (pageId: string) => TaskPage[]
  syncStoreFromHistoryPage: (pageId: string, page: HistoryPage) => void
  clearOwnedLiveRecognitionPage: (pageId: string) => void
  recognitionControl: <T>(action: () => Promise<T>) => Promise<T>
  maybeRenderCompletedBatchForPage: (pageId: string, savedBatch?: HistoryBatch) => Promise<void>
}

/** 每批只运行一次按源页顺序的转写。保留未合入页和重试所需的 MusicXML。 */
export function useBatchTranscription({
  isClosed, markPageProcessing, batchPagesForPage, syncStoreFromHistoryPage,
  clearOwnedLiveRecognitionPage, recognitionControl, maybeRenderCompletedBatchForPage,
}: BatchTranscriptionOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const log = useLogStore()
  const message = useMessage()

  const readyOmrPages = new Map<string, ReadyMusicXmlPage>()
  const omrFinalizationInFlight = new Map<string, Promise<void>>()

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
    const inFlight = omrFinalizationInFlight.get(batchId)
    if (inFlight) return inFlight
    const finalize = (async () => {
      try {
        // If the editor changes during conversion, take another current snapshot.
        for (let attempt = 0; attempt < 2; attempt += 1) {
          if (await finalizeMusicXmlSnapshot(pageId, batchId, retry)) return
        }
        if (!isClosed()) throw new ApiError({ key: 'recognize.error.batchChanged' })
      } catch (error: unknown) {
        if (isClosed()) return
        const detail = errorNotice(error)
        log.addLog(notice('recognize.log.finalizeBatchFailed', { detail }), 'warn')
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
          log.addLog(notice('recognize.log.saveHistoryResultFailed', { detail: errorNotice(saveError) }), 'warn')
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

  async function saveUntranscribedPages(pageId: string, batchId: string, detail: LocalizedMessage): Promise<number> {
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
          error_message: distinctMessages([detail, ...(result.warnings ?? [])]),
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
      if (isClosed()) return accepted.size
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
    if (!ready || isClosed()) return true
    const historyBatchId = historyBatchIdForPages(pages)
    if (historyBatchId === null) return true
    const batchText = store.batchJianpuTextFor(batchId)
    const revision = JSON.stringify(store.captureBatchChangeRevision(batchId))
    const isCurrent = () => !isClosed()
      && store.batchJianpuTextFor(batchId) === batchText
      && JSON.stringify(store.captureBatchChangeRevision(batchId)) === revision
      && sameMusicXmlBatchSources(pages, batchPagesForPage(pageId))
    const persisted = await requireData(historyApi.get(historyBatchId))
    if (!isCurrent()) return false
    if (persisted.pages.length !== pages.length || persisted.pages.some(
      (page, index) => page.id !== pages[index]?.historyPageId || page.task_id !== pages[index]?.taskId,
    )) {
      throw new ApiError({ key: 'recognize.error.batchChanged' })
    }
    const sourceChanged = persisted.pages.some((savedPage, index) => {
      const local = pages[index]!
      return local.musicxmlFileId !== (savedPage.musicxml_file_id ?? '')
        || (!!local.workingMusicxml && local.workingMusicxml !== savedPage.working_musicxml)
    })
    if (sourceChanged) {
      throw new ApiError({ key: 'recognize.error.batchChanged' }, 'validation', undefined, 'history_write_conflict')
    }

    const keepDraft = store.isBatchJianpuDirty(batchId)
    const savedText = hasRetryPages || persisted.pending_jianpu_page_ids?.length
      ? persisted.jianpu_text ?? '' : restoreJianpuPageText(persisted.jianpu_text ?? '', pages)
    if (!keepDraft && savedText !== batchText) throw new ApiError({ key: 'recognize.error.batchChanged' })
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
      throw new ApiError({ key: 'recognize.error.omrFormat' })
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
      const warnings = distinctMessages([...(result?.warnings ?? []), ...(doc.warnings ?? [])])
      const preservePreview = !keepDraft && !retainedIds.has(page.id) && index === firstScoreIndex && (result
        ? splitJianpuAndOcr(result.jianpu_text).jianpuText.trim() === doc.jianpu_text.trim()
        : page.jianpuText === text && page.textHash === textHash)
      const svgFileIds = preservePreview
        ? (result ? renderResponsePageIds(result.render_pages) : page.svgFileIds)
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
          progressMessage: { key: 'recognize.progress.done' },
        } : {}),
        jianpuText: text,
        jianpuDirty: false,
        textHash,
        textAnchors: anchors,
        textAnchorBaselineText: text,
        textAnchorBaselineAnchors: anchors,
        svgFileId: svgFileIds[0] ?? '',
        svgFileIds,
        errorMessage: warnings.length ? warnings
          : (result || page.status === 'transcription_pending' ? [] : page.errorMessage),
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
    if (isClosed()) return true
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
      for (const warning of page.errorMessage) log.addLog(warning, 'warn')
      if (ready.has(page.id)) log.addLog(notice('recognize.log.recognizeDone', { name: page.inputFileName }))
    }
    if (!keepDraft && !draftChanged) store.setBatchJianpuText(nextText, false, batchId)
    for (const id of pending) store.markBatchJianpuPagePending(id, batchId)
    store.setBatchRenderPageFileIds([], batchId)
    notifyHistoryUpdated()
    void maybeRenderCompletedBatchForPage(pageId, saved)
    return true
  }

  return {
    readyOmrPages, stagePipelineResult, finalizeReadyMusicXmlBatch,
    retryBatchTranscription,
  }
}
