import { notice, errorNotice } from '../i18n/notice'
import { computed, watch } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { isRenderLayoutStale } from '../utils/jianpuLayout'
import { useLogStore } from '../stores/log'
import { usePublicationRender } from './usePublicationRender'
import { historyApi } from '../api/history'
import { ApiError, requireData } from '../api/client'
import { syntaxApi } from '../api/syntax'
import { filesApi } from '../api/files'
import type { BatchRenderResponse } from '../models/types'
import PublicationPreview from '../components/PublicationPreview.vue'
import { loadRenderPageIndex } from './useViewPersistence'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { isRenderAborted } from '../utils/renderAbort'
import { restoreJianpuPageText } from '../utils/jianpuPageSections'
import { renderResponsePageIds, renderResponsePageOcrTexts } from '../utils/batchRender'
import type { WorkspacePersistence } from './persistence/coordinator'
import { useMessage } from 'naive-ui'
import type { Ref } from 'vue'
import type { usePublicationState } from './usePublicationState'
import type { useMeasureJournal } from './useMeasureJournal'

interface FinalRenderOptions {
  publication: ReturnType<typeof usePublicationState>
  journal: ReturnType<typeof useMeasureJournal>
  canRenderCurrentScore: Readonly<Ref<boolean>>
  svgPreviewRef: Readonly<Ref<InstanceType<typeof PublicationPreview> | null>>
  jianpuText: Ref<string>
  flushPendingEdits: (mode?: 'save' | 'preview' | 'persist') => Promise<boolean>
  workspacePersistence: WorkspacePersistence
  handleJianpuOutputBlocked: (action: 'render', error: unknown) => boolean
}

function useFinalPageNavigation(
  { isViewingFinal, finalSvgFileIds, finalRenderPageIndex }: FinalRenderOptions['publication'],
  flushPendingEdits: FinalRenderOptions['flushPendingEdits'],
) {
  const store = useWorkspaceStore()

  async function canLeavePage(): Promise<boolean> {
    const batchId = store.currentBatchId
    return isViewingFinal.value && await flushPendingEdits('preview') && batchId === store.currentBatchId
  }

  async function selectFinalRenderPage(index: number): Promise<void> {
    const target = finalSvgFileIds.value[index]
    if (!target || index === finalRenderPageIndex.value || !(await canLeavePage())) return
    if (isViewingFinal.value && finalSvgFileIds.value[index] === target) finalRenderPageIndex.value = index
  }

  async function showSourceView(): Promise<void> {
    if (await canLeavePage()) isViewingFinal.value = false
  }

  return { selectFinalRenderPage, showSourceView }
}

/** 预览允许局部语法错误。导出先验证整谱，返回时再次核对发起请求的批次和修订。 */
export function useFinalRender({
  publication, journal, canRenderCurrentScore, svgPreviewRef, jianpuText,
  flushPendingEdits, workspacePersistence, handleJianpuOutputBlocked,
}: FinalRenderOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()
  const { isRenderingFinal, isViewingFinal, setFinalSvgFileIds, finalRenderPageIndex, finalSvgFileIds, missingRenderIds, layoutEditorOpen, currentLayoutKey, buildCurrentBatchRenderRequest, currentLayoutConfig, previousEngineRender } = publication
  const { measureIndexUnavailable, activeMeasureJournal, clearMeasureJournal } = journal

  const publicationRender = usePublicationRender()
  // The paper render is the primary view; whole-document source is secondary.
  // Measure-level editing lives on the paper itself, so there is no third mode.
  async function showRenderView(): Promise<void> {
    if (isRenderingFinal.value || store.isBusy) return
    const batchId = store.currentBatchId
    if (!(await flushPendingEdits('preview')) || batchId !== store.currentBatchId) return
    activateRenderView()
  }

  function activateRenderView(): void {
    if (!isViewingFinal.value) lastPreviewRenderRevision = null
    setFinalSvgFileIds(store.currentBatchRenderPageFileIds)
    finalRenderPageIndex.value = Math.min(
      loadRenderPageIndex(store.currentBatchId) ?? 0,
      Math.max(0, finalSvgFileIds.value.length - 1),
    )
    isViewingFinal.value = true
  }

  const { selectFinalRenderPage, showSourceView } = useFinalPageNavigation(publication, flushPendingEdits)

  let lastPreviewRenderRevision: string | null = null

  const requiresFinalRender = computed(() => !hasFreshRenderCache() || missingRenderIds.value.size > 0 || measureIndexUnavailable.value)
  const showRenderPending = computed(() => canRenderCurrentScore.value && requiresFinalRender.value && !isRenderingFinal.value)

  function automaticRenderRevision(): string | null {
    if (!isViewingFinal.value || layoutEditorOpen.value || settings.loading || store.isBusy
      || isRenderingFinal.value || !canRenderCurrentScore.value || !requiresFinalRender.value
      || svgPreviewRef.value?.isMeasureEditorOpen()) return null
    // Accepted edits already draw over the cached pages. The user chooses when to repaginate.
    if (activeMeasureJournal.value && !missingRenderIds.value.size) return null
    return renderInputRevision()
  }

  watch(automaticRenderRevision, (revision) => {
    // A failed request or a render with no editable measures must not loop.
    if (revision !== null && revision !== lastPreviewRenderRevision) void generateFinalPreview()
  }, { flush: 'post' })

  async function rebuildFinalPreview(): Promise<void> {
    if (isRenderingFinal.value || store.isBusy) return
    const batchId = store.currentBatchId
    if (!(await flushPendingEdits('preview')) || batchId !== store.currentBatchId || !requiresFinalRender.value) return
    await generateFinalPreview()
  }

  async function generateFinalPreview(): Promise<boolean> {
    if (isRenderingFinal.value || store.isBusy) return false
    lastPreviewRenderRevision = renderInputRevision()
    isRenderingFinal.value = true
    store.setBusy(true)
    try {
      await renderFinalBatch()
      return true
    } catch (error: unknown) {
      if (!isRenderAborted(error) && !handleJianpuOutputBlocked('render', error)) {
        message.error(error instanceof Error ? error.message : String(error))
      }
      return false
    } finally {
      isRenderingFinal.value = false
      store.setBusy(false)
    }
  }

  function hasFreshRenderCache(): boolean {
    return !!store.currentBatchRenderPageFileIds.length && !store.currentBatchRenderOutputStale
      && !isRenderLayoutStale(store.currentBatchRenderLayoutKey, currentLayoutKey.value)
  }

  async function renderExportSvgIds(): Promise<string[]> {
    // A cached preview can contain marked placeholders for broken measures.
    const revision = renderInputRevision()
    const validation = await requireData(syntaxApi.validate({ jianpu_text: jianpuText.value, purpose: 'publication' }))
    if (renderInputRevision() !== revision) throw new DOMException('Render input changed', 'AbortError')
    const firstError = validation.diagnostics.find((item) => item.severity === 'error')
    if (firstError) throw new ApiError(firstError.message, 'validation', undefined, 'jianpu_syntax')

    if (!hasFreshRenderCache()) return renderFinalBatch(true)
    const ids = store.currentBatchRenderPageFileIds
    const data = await requireData(filesApi.existsMany(ids))
    if (renderInputRevision() !== revision || ids !== store.currentBatchRenderPageFileIds) {
      throw new DOMException('Render input changed', 'AbortError')
    }
    if (!hasFreshRenderCache() || ids.some((id) => data[id] !== true)) return renderFinalBatch(true)
    setFinalSvgFileIds(ids)
    return finalSvgFileIds.value
  }

  function renderInputRevision(): string {
    const batchId = store.currentBatchId
    return JSON.stringify([
      batchId, currentLayoutKey.value, jianpuText.value,
      store.captureBatchChangeRevision(batchId),
      store.currentBatchPages.map((page) => [page.id, page.musicxmlFileId, page.textHash, page.ocrText]),
    ])
  }

  async function renderFinalBatch(strictSyntax = false): Promise<string[]> {
    if (store.currentBatchPages.some((page) => page.status === 'transcription_pending')) {
      throw new ApiError({ key: 'recognize.transcription.pending' })
    }
    const batchId = store.currentBatchId
    const requestedLayoutKey = currentLayoutKey.value
    const request = buildCurrentBatchRenderRequest(currentLayoutConfig.value)
    if (!request.pages.length) throw new ApiError({ key: 'convert.message.noRenderContent' })
    const captured = renderInputRevision()
    const stop = watch(renderInputRevision, (revision) => {
      if (revision !== captured) publicationRender.cancel()
    }, { flush: 'sync' })
    try {
      const historyBatchId = store.currentPage?.historyBatchId
      const saved = historyBatchId && batchId && !store.isBatchUnsaved(batchId)
        ? await requireData(historyApi.get(historyBatchId, false))
        : null
      const savedText = saved && saved.jianpu_text !== undefined
        && saved.jianpu_text !== store.currentBatchJianpuText && !saved.pending_jianpu_page_ids?.length
        ? restoreJianpuPageText(saved.jianpu_text, saved.pages.map((page) => ({
          inputFileName: page.input_file_name,
          jianpuText: splitJianpuAndOcr(page.jianpu_text).jianpuText,
        })))
        : saved?.jianpu_text
      const expectedRevision = saved && savedText === store.currentBatchJianpuText
        && saved.pages.every((page, index) => {
          const local = store.currentBatchPages[index]
          return local?.historyPageId === page.id && local.musicxmlFileId === page.musicxml_file_id
            && local.textHash === (page.text_hash ?? '')
        }) && saved.pages.length === store.currentBatchPages.length
        ? saved.render_state_revision
        : undefined
      if (renderInputRevision() !== captured) throw new DOMException('Render input changed', 'AbortError')
      const result = await requireData(publicationRender.batchA4({ ...request, strict_syntax: strictSyntax }))
      if (renderInputRevision() !== captured) throw new DOMException('Render input changed', 'AbortError')
      return applyFinalBatch(result, requestedLayoutKey, batchId,
        !historyBatchId || Boolean(expectedRevision), expectedRevision)
    } finally {
      stop()
    }
  }

  async function applyFinalBatch(
    result: BatchRenderResponse,
    layoutKey: string,
    batchId: string | null,
    persist = true,
    expectedRevision?: string,
  ): Promise<string[]> {
    const ids = renderResponsePageIds(result.pages)
    clearMeasureJournal()
    previousEngineRender.value = null
    measureIndexUnavailable.value = false
    missingRenderIds.value = new Set()
    setFinalSvgFileIds(ids)
    store.setBatchRenderPageFileIds(ids, undefined, layoutKey)
    store.setBatchRenderPageOcrTexts(
      renderResponsePageOcrTexts(result.pages),
      false,
    )
    store.markBatchRenderPageOcrClean()
    if (batchId && persist) {
      try {
        await workspacePersistence.saveRenderState(store, batchId, {
          expectedRenderStateRevision: expectedRevision,
          renderPageFileIds: ids,
          renderPageOcrTexts: store.currentBatchRenderPageOcrTextEntries(),
          renderOutputStale: false,
          renderLayoutKey: layoutKey,
          renderLayoutOverride: store.currentBatchLayoutOverride,
        })
      } catch (error: unknown) {
        log.addLog(
          notice('convert.message.renderStateSaveFailed', { msg: errorNotice(error) }),
          'warn',
        )
      }
    }
    return ids
  }

  return {
    showRenderView, selectFinalRenderPage, showSourceView, requiresFinalRender,
    showRenderPending, rebuildFinalPreview, generateFinalPreview, hasFreshRenderCache,
    renderExportSvgIds,
  }
}
