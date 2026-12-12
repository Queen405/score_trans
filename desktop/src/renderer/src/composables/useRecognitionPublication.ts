import { notice, errorNotice, type LocalizedMessage, type Notice } from '../i18n/notice'
import { computed, reactive } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import { renderApi } from '../api/render'
import { syntaxApi } from '../api/syntax'
import { historyApi } from '../api/history'
import { requireData, ApiError } from '../api/client'
import { isRenderAborted } from '../utils/renderAbort'
import type { HistoryBatch, InstrumentProfile, SyntaxDiagnostic } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { composeJianpuPageText, ensureRecognizedTempoHeader, restoreJianpuPageText } from '../utils/jianpuPageSections'
import { buildBatchRenderRequests, renderResponsePageOcrTexts } from '../utils/batchRender'
import { isRecognitionBatchReadyForRender, recognitionBatchPagesForPage } from '../utils/recognitionHistory'
import { notifyHistoryUpdated } from '../utils/historyEvents'
import { getLiveRecognitionHistoryPageId } from '../utils/liveRecognitionState'
import { publicationKey, resolveJianpuLayoutConfig } from '../utils/jianpuLayout'
import { t } from '../i18n'
import type { Ref } from 'vue'
import { type RecognitionTarget, instrumentProfileFromText, historyBatchIdForPages } from '../utils/recognitionResults'
interface RecognitionPublicationOptions {
  instrumentProfile: Ref<InstrumentProfile>
  recognitionWaitControllers: Set<AbortController>
  isClosed: () => boolean
}

/** 识别完成后按批次校验和排版，版本变化时丢弃旧结果。自动出版与交互预览使用各自的校验策略。 */
export function useRecognitionPublication({ instrumentProfile, recognitionWaitControllers, isClosed }: RecognitionPublicationOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const log = useLogStore()

  type PublicationStatus =
    | { phase: 'checking' }
    | { phase: 'blocked'; errorCount: number; firstError: SyntaxDiagnostic }
    | { phase: 'failed'; detail: LocalizedMessage }
    | { phase: 'done'; warningCount: number }

  const batchRenderInFlight = new Map<string, Promise<void>>()
  const publicationStatuses = reactive(new Map<string, { revision: string; status: PublicationStatus }>())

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

  function publicationStatusText(state: PublicationStatus): Notice {
    switch (state.phase) {
      case 'blocked': return notice('recognize.publication.blocked', { n: state.errorCount, detail: state.firstError.message })
      case 'failed': return notice('recognize.publication.failed', { detail: state.detail })
      case 'done': return state.warningCount
        ? notice('recognize.publication.doneWithWarnings', { n: state.warningCount })
        : notice('recognize.publication.done')
      case 'checking': return notice('recognize.publication.checking')
    }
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
      const isCurrent = () => !isClosed() && !controller.signal.aborted
        && revision === publicationInputRevision(batchId)
      const record = (status: PublicationStatus) => {
        if (revision !== undefined && isCurrent()) publicationStatuses.set(batchId, { revision, status })
      }
      try {
        if (!savedBatch) await syncBatchJianpuTextForPage(pageId)
        if (isClosed()) return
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
        if (!ids.length) throw new ApiError({ key: 'recognize.publication.empty' })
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
        if (isRenderAborted(error) || isClosed() || (revision !== undefined && !isCurrent())) return
        const status = { phase: 'failed' as const, detail: errorNotice(error) }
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
      log.addLog(notice('recognize.log.clearRenderFailed', { detail: errorNotice(error) }), 'warn')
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
      log.addLog(notice('recognize.log.saveBatchJianpuFailed', { detail: errorNotice(error) }), 'warn')
    }
  }

  return {
    activePublicationError, maybeRenderCompletedBatchForPage,
    clearBatchRenderPagesForTargets, clearBatchRenderPagesForPage, batchPagesForPage,
    syncBatchJianpuTextForPage,
  }
}
