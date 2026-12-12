import { computed, ref, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useRecognitionStore } from '../stores/recognition'
import { useSettingsStore } from '../stores/settings'
import { type JianpuLayoutConfig } from '../utils/jianpuLayout'
import { useLogStore } from '../stores/log'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import { filesApi } from '../api/files'
import type { HistoryBatchListItem, HistoryBatch, HistoryPage } from '../models/types'
import type { TaskPage, TaskPageStatus } from '../models/workspace'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { parseJianpuPageSections, restoreJianpuPageText, serializeJianpuPageSections } from '../utils/jianpuPageSections'
import { liveRecognitionTaskPatch } from '../utils/liveRecognitionState'
import { createRequestEpoch } from '../utils/asyncCoordination'
import { isPreviewableHistoryFile } from '../utils/historyPageState'
import { listenHistoryPagePatched, listenHistoryUpdated, type HistoryPagePatchDetail } from '../utils/historyEvents'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import type { Ref } from 'vue'
import type { usePublicationState } from './usePublicationState'

interface HistoryBrowserOptions {
  publication: ReturnType<typeof usePublicationState>
  persistUnsavedBeforeReplace: (action: 'restore') => Promise<boolean>
  flashCurrentPageSection: (source: string) => void
  hasPendingMeasureEdit: () => boolean
  editorTransposing: Readonly<Ref<boolean>>
  editMode: Ref<boolean>
}


/** 历史面板独占列表、详情和选择序号。双击命名取消临时选择，确认打开后才修复文件。 */
export function useHistoryBrowser({
  publication, persistUnsavedBeforeReplace, flashCurrentPageSection,
  hasPendingMeasureEdit, editorTransposing, editMode,
}: HistoryBrowserOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()
  const recognitionTimeline = useRecognitionStore()
  const { previousEngineRender, isViewingFinal, layoutEditorOpen, finalRenderPageIndex, setFinalSvgFileIds, currentPageSvgIds } = publication

  const historyRenameTarget = ref<{ kind: 'batch' | 'page'; id: number; initialName: string } | null>(null)
  const historyRenameText = ref('')
  const historyRenameSaving = ref(false)
  const historyRenameInput = ref<HTMLInputElement | null>(null)
  const HISTORY_NAME_CLICK_DELAY = 500
  interface HistoryPageNameClick {
    pageId: number
    previousBatchId: string | null
    previousPageId: string | null
    previousRestoredPages: Map<number, HistoryPage>
    wasViewingFinal: boolean
    previousRenderPageIndex: number
    selection: number
    deferred: boolean
    openedBatchId: string | null
    retainedBatchIds: string[]
    finishRestore: (() => void) | null
  }
  const pendingHistoryPageId = ref<number | null>(null)
  let historyPageNameClick: HistoryPageNameClick | null = null
  let historyNameClickTimer: ReturnType<typeof setTimeout> | undefined
  let lastHistoryBatchNameClick: {
    batch: HistoryBatchListItem
    previousBatchId: number | null
    selection: number
    event: MouseEvent
  } | null = null

  const historyOpen = ref(false)
  const histBatches = ref<HistoryBatchListItem[]>([])
  const HISTORY_PAGE_SIZE = 20
  const histLoading = ref(false)
  const historyTotal = ref<number | null>(null)
  const historyHasMore = ref(false)
  const historyListPending = ref(false)
  const historyLoadingMore = ref(false)
  const expandedBatchId = ref<number | null>(null)
  const expandedPages = ref<HistoryPage[]>([])
  const expandedBatchJianpuText = ref('')
  const loadingBatchId = ref<number | null>(null)
  const draggedPageIndex = ref<number | null>(null)
  const dragOverIndex = ref<number | null>(null)
  const isReordering = ref(false)
  let stopHistoryUpdatedListener: (() => void) | null = null
  let stopHistoryPagePatchedListener: (() => void) | null = null
  let historyListRequestSeq = 0
  const historyDetailEpoch = createRequestEpoch()
  let expandedBatchDetail: HistoryBatch | null = null
  let historyDetailVersion = 0
  let restoreSelection = 0
  let restoredPages = new Map<number, HistoryPage>()
  let restoreCheckSeq = 0

  const canReorderBatch = computed(() => {
    if (expandedPages.value.length < 2) return false
    if (loadingBatchId.value !== null || isReordering.value) return false
    return !expandedPages.value.some((page) =>
      page.status === 'pending'
      || page.status === 'processing'
      || page.status === 'waiting',
    )
  })

  onMounted(() => {
    if (!settings.loaded) void settings.load()
    loadHistory()
    stopHistoryUpdatedListener = listenHistoryUpdated(() => {
      expandedBatchDetail = null
      historyDetailVersion++
      void loadHistory(false, { refreshExpanded: false })
    })
    stopHistoryPagePatchedListener = listenHistoryPagePatched(handleHistoryPagePatched)
  })

  onUnmounted(() => {
    cancelHistoryNameClick()
    restoreSelection++






    stopHistoryUpdatedListener?.()
    stopHistoryUpdatedListener = null
    stopHistoryPagePatchedListener?.()
    stopHistoryPagePatchedListener = null
  })

  function toggleHistory() {
    cancelHistoryNameClick()
    lastHistoryBatchNameClick = null
    historyOpen.value = !historyOpen.value
    if (historyOpen.value) loadHistory(false, { refreshExpanded: false })
  }

  async function loadHistory(
    showLoading = true,
    options: { refreshExpanded?: boolean } = {},
  ): Promise<void> {
    const seq = ++historyListRequestSeq
    const refreshExpanded = options.refreshExpanded ?? showLoading
    if (showLoading) {
      histLoading.value = true
    }
    historyListPending.value = true
    historyLoadingMore.value = false
    const limit = Math.max(HISTORY_PAGE_SIZE, histBatches.value.length)
    try {
      void historyApi.count().then(({ data }) => {
        if (seq === historyListRequestSeq) historyTotal.value = data
      })
      const batches = await requireData(historyApi.list(limit))
      if (seq !== historyListRequestSeq) return
      histBatches.value = batches
      historyHasMore.value = batches.length === limit
      syncExpandedBatchSummary()
      const openId = expandedBatchId.value
      if (openId !== null && refreshExpanded) {
        void refreshExpandedBatch(openId, { clear: false, showLoading: false })
      }
    } catch (e: unknown) {
      if (seq === historyListRequestSeq) {
        log.addError(t('convert.history.loadFailed', { msg: e instanceof Error ? e.message : String(e) }))
      }
    } finally {
      if (seq === historyListRequestSeq) {
        histLoading.value = false
        historyListPending.value = false
      }
    }
  }

  function onHistoryScroll(event: Event): void {
    const list = event.currentTarget as HTMLElement
    if (list.scrollHeight - list.clientHeight - list.scrollTop <= 1) void loadMoreHistory()
  }

  async function loadMoreHistory(): Promise<void> {
    const beforeId = histBatches.value.at(-1)?.id
    if (!historyHasMore.value || historyListPending.value || beforeId === undefined) return
    const seq = historyListRequestSeq
    historyListPending.value = true
    historyLoadingMore.value = true
    try {
      const batches = await requireData(historyApi.list(HISTORY_PAGE_SIZE, beforeId))
      if (seq !== historyListRequestSeq) return
      histBatches.value = [...histBatches.value, ...batches]
      historyHasMore.value = batches.length === HISTORY_PAGE_SIZE
    } catch (e: unknown) {
      if (seq === historyListRequestSeq) {
        const msg = e instanceof Error ? e.message : String(e)
        log.addError(t('convert.history.loadFailed', { msg }))
      }
    } finally {
      if (seq === historyListRequestSeq) {
        historyListPending.value = false
        historyLoadingMore.value = false
      }
    }
  }

  async function handleDeleteAll(): Promise<void> {
    await requireData(historyApi.deleteAll())
    store.markAllHistoryBatchesDeleted()
    recognitionTimeline.forgetBatch()
    historyListRequestSeq++
    histLoading.value = false
    historyListPending.value = false
    historyLoadingMore.value = false
    historyHasMore.value = false
    historyTotal.value = 0
    histBatches.value = []
    expandedBatchId.value = null
    expandedPages.value = []
    expandedBatchJianpuText.value = ''
    loadingBatchId.value = null
    historyDetailEpoch.invalidate()
    message.success(t('convert.history.cleared'))
  }

  async function handleDeleteBatch(batchId: number): Promise<void> {
    try {
      await requireData(historyApi.deleteOne(batchId))
      store.markHistoryBatchDeleted(batchId)
      recognitionTimeline.forgetBatch(batchId)
      histBatches.value = histBatches.value.filter((batch) => batch.id !== batchId)
      if (historyTotal.value !== null) historyTotal.value = Math.max(0, historyTotal.value - 1)
      if (expandedBatchId.value === batchId) {
        expandedBatchId.value = null
        expandedPages.value = []
        expandedBatchJianpuText.value = ''
        loadingBatchId.value = null
        historyDetailEpoch.invalidate()
      }
      void loadHistory(false)
      message.success(t('convert.history.deleted'))
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e)
      log.addError(t('convert.history.deleteFailed', { msg }))
      message.error(msg)
    }
  }

  async function toggleBatchExpand(batchId: number): Promise<void> {
    cancelHistoryNameClick()
    expandedBatchDetail = null
    restoreSelection++
    if (expandedBatchId.value === batchId) {
      expandedBatchId.value = null
      expandedPages.value = []
      expandedBatchJianpuText.value = ''
      loadingBatchId.value = null
      historyDetailEpoch.invalidate()
      return
    }
    expandedBatchId.value = batchId
    await refreshExpandedBatch(batchId, { clear: true, showLoading: true })
  }

  async function refreshExpandedBatch(
    batchId: number,
    options: { clear: boolean; showLoading: boolean },
  ): Promise<void> {
    const requestToken = historyDetailEpoch.begin()
    const version = historyDetailVersion
    if (options.clear) {
      expandedPages.value = []
    }
    if (options.showLoading) {
      loadingBatchId.value = batchId
    }
    try {
      const batch: HistoryBatch = await requireData(historyApi.get(batchId, false))
      if (historyDetailEpoch.isCurrent(requestToken) && expandedBatchId.value === batchId) {
        expandedBatchDetail = version === historyDetailVersion ? batch : null
        expandedPages.value = batch.pages
        expandedBatchJianpuText.value = batch.jianpu_text ?? ''
        syncExpandedBatchSummary(batchId)
      }
    } catch (e: unknown) {
      if (historyDetailEpoch.isCurrent(requestToken) && expandedBatchId.value === batchId) {
        log.addError(t('convert.history.detailLoadFailed', { msg: e instanceof Error ? e.message : String(e) }))
        expandedPages.value = []
      }
    } finally {
      if (historyDetailEpoch.isCurrent(requestToken) && loadingBatchId.value === batchId) {
        loadingBatchId.value = null
      }
    }
  }

  function handlePageDragStart(event: DragEvent, index: number): void {
    cancelHistoryNameClick()
    draggedPageIndex.value = index
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move'
      event.dataTransfer.setData('text/plain', String(index))
    }
  }

  function handlePageDragOver(index: number): void {
    dragOverIndex.value = index
  }

  function handlePageDrop(index: number): void {
    const from = draggedPageIndex.value
    draggedPageIndex.value = null
    dragOverIndex.value = null
    if (from === null || from === index) return
    void handleReorder(from, index)
  }

  function handlePageDragEnd(): void {
    draggedPageIndex.value = null
    dragOverIndex.value = null
  }

  async function handleReorder(fromIndex: number, toIndex: number): Promise<void> {
    const batchId = expandedBatchId.value
    if (!batchId) return

    const newPages = [...expandedPages.value]
    const [moved] = newPages.splice(fromIndex, 1)
    newPages.splice(toIndex, 0, moved)

    const pageSources = newPages.map((p) => ({
      inputFileName: p.input_file_name,
      jianpuText: p.jianpu_text,
    }))

    const restoredText = restoreJianpuPageText(expandedBatchJianpuText.value, pageSources)
    const sections = parseJianpuPageSections(restoredText)

    if (sections.length !== newPages.length) {
      message.error(t('convert.history.orderMismatch'))
      return
    }

    const [movedSection] = sections.splice(fromIndex, 1)
    sections.splice(toIndex, 0, movedSection)
    sections.forEach((section, i) => { section.pageIndex = i })

    const newBatchText = serializeJianpuPageSections(sections)
    const orderedPageIds = newPages.map((p) => p.id)
    const pageUpdates = sections.map((section) => ({
      jianpuText: section.body,
    }))

    isReordering.value = true
    try {
      const result = await requireData(historyApi.reorderPages(batchId, {
        jianpu_text: newBatchText,
        pages: orderedPageIds.map((pageId, i) => ({
          page_id: pageId,
          jianpu_text: pageUpdates[i]!.jianpuText,
        })),
      }))

      expandedBatchDetail = result
      expandedPages.value = result.pages
      expandedBatchJianpuText.value = result.jianpu_text ?? newBatchText
      store.reorderBatchPages(batchId, orderedPageIds, pageUpdates, newBatchText)
      message.success(t('convert.history.orderUpdated'))
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e)
      log.addError(t('convert.history.sortFailed', { msg }))
      message.error(t('convert.history.sortFailed', { msg }))
      await refreshExpandedBatch(batchId, { clear: false, showLoading: false })
    } finally {
      isReordering.value = false
    }
  }

  async function handleRestorePage(page: HistoryPage, click?: HistoryPageNameClick): Promise<void> {
    if (store.isBusy) {
      message.warning(t('convert.history.recognizingRestore'))
      return
    }

    const batchId = expandedBatchId.value
    if (!batchId) return

    const selection = ++restoreSelection
    if (click) click.selection = selection
    const previousWorkspace = store.currentBatchId
    const current = () => selection === restoreSelection && expandedBatchId.value === batchId
      && store.currentBatchId === previousWorkspace
    if (!click && !(await persistUnsavedBeforeReplace('restore'))) return
    if (!current()) return
    const revision = () => JSON.stringify(store.captureBatchChangeRevision(previousWorkspace))
    const captured = revision()

    let batch = expandedBatchDetail?.id === batchId ? expandedBatchDetail : null
    if (!batch) {
      try {
        batch = await fetchStableHistoryBatch(batchId)
      } catch (error: unknown) {
        if (current()) log.addError(t('convert.history.refreshDetailFailed', {
          msg: error instanceof Error ? error.message : String(error),
        }))
        return
      }
    }
    if (!batch || !current()) return
    if (revision() !== captured) {
      message.info(t('convert.history.updatingRetry'))
      return
    }
    if (click && (store.isBusy || needsConfirmedHistoryPageClick(batch.pages))) {
      if (historyPageNameClick === click) {
        click.deferred = true
        pendingHistoryPageId.value = page.id
      } else {
        await handleRestorePage(page)
      }
      return
    }

    const allPages = batch.pages
    const pageIndex = allPages.findIndex((entry) => entry.id === page.id)
    if (pageIndex < 0) return
    const engineChanged = !!batch.current_engine_version && batch.engine_version !== batch.current_engine_version
    const renderOutputStale = !!batch.render_output_stale || engineChanged
    const pendingHistoryPageIds = batch.pending_jianpu_page_ids ?? []

    restoredPages = new Map(allPages.map((entry) => [entry.id, entry]))
    const sourcePages = allPages.map((p) => {
      const split = splitJianpuAndOcr(p.jianpu_text || '')
      const hasTextAnchorBaseline = p.text_anchor_baseline_text !== undefined
        && p.text_anchor_baseline_anchors !== undefined
      return { page: p, split, jianpu: split.jianpuText, hasTextAnchorBaseline }
    })

    const preview = click && historyPageNameClick === click ? click : null
    const retainedBatchIds = store.loadBatch(
      sourcePages.map((r) => ({
        manualJianpu: !!batch.manual_jianpu_id,
        batchLabel: batch.display_name ?? undefined,
        inputFileName: r.page.input_file_name,
        inputFileId: r.page.input_file_id,
        originalFileName: isPreviewableHistoryFile(r.page.input_file_name) ? r.page.input_file_name : '',
        originalFileId: isPreviewableHistoryFile(r.page.input_file_name) ? r.page.input_file_id : '',
        sourceDocumentFileId: r.page.source_document_file_id ?? '',
        sourceDocumentName: r.page.source_document_name ?? '',
        sourcePageIndex: r.page.source_page_index ?? -1,
        sourceRotation: r.page.source_rotation ?? 0,
        historyPageId: r.page.id,
        historyBatchId: batchId,
        musicxmlFileId: r.page.musicxml_file_id,
        jianpuText: r.jianpu,
        ocrText: r.page.ocr_text || r.split.ocrText,
        svgFileId: r.page.svg_file_id,
        overlayFileId: r.page.overlay_file_id || r.page.overlay_svg_file_id || '',
        sourceMapFileId: r.page.source_map_file_id ?? '',
        textHash: r.page.text_hash ?? '',
        textAnchors: r.page.text_anchors ?? [],
        textAnchorBaselineText: r.hasTextAnchorBaseline
          ? r.page.text_anchor_baseline_text
          : r.jianpu,
        textAnchorBaselineAnchors: r.hasTextAnchorBaseline
          ? r.page.text_anchor_baseline_anchors
          : (r.page.text_anchors ?? []),
        textAttachments: r.page.text_attachments ?? [],
        svgFileIds: r.page.svg_file_id ? [r.page.svg_file_id] : [],
        taskId: r.page.task_id || '',
        status: r.page.status as TaskPageStatus,
        errorMessage: r.page.error_message,
        omrFileId: r.page.omr_file_id ?? '',
        originalMusicxml: r.page.original_musicxml ?? '',
        workingMusicxml: r.page.working_musicxml ?? '',
        deletedSourceIds: r.page.deleted_source_ids ?? [],
        recognitionCandidateSelections: r.page.recognition_candidate_selections ?? {},
        ...liveRecognitionTaskPatch(r.page.id, r.page.status),
      })),
      pageIndex,
      batch.render_page_file_ids ?? [],
      batch.jianpu_text || '',
      batch.render_page_ocr_texts || [],
      renderOutputStale,
      batch.render_layout_key ?? '',
      (batch.render_layout_override ?? null) as JianpuLayoutConfig | null,
      pendingHistoryPageIds,
      { retainPreviousBatches: !!preview },
    )
    const restoredBatchId = store.currentBatchId
    const layoutVersionChanged = engineChanged && !batch.render_output_stale
    const stillRestored = () => selection === restoreSelection && restoredBatchId === store.currentBatchId
    const flashRestoredPage = () => flashCurrentPageSection(t('convert.log.sourceHistoryRestore'))
    const finishRestore = () => {
      if (!stillRestored()) return
      previousEngineRender.value = layoutVersionChanged
        ? { batchId: restoredBatchId, text: store.currentBatchJianpuText }
        : null
      if (!preview) flashRestoredPage()
      message.success(t('convert.history.restored', { count: allPages.length }))
    }
    isViewingFinal.value = false
    if (preview) {
      // Leave the first click reversible until the single-click timer has elapsed.
      preview.openedBatchId = restoredBatchId
      preview.retainedBatchIds = retainedBatchIds
      preview.finishRestore = finishRestore
      void nextTick(() => {
        if (historyPageNameClick === preview && stillRestored()) flashRestoredPage()
      })
      return
    }
    await nextTick()
    finishRestore()
  }

  async function fetchStableHistoryBatch(batchId: number): Promise<HistoryBatch | null> {
    for (let attempt = 0; attempt < 2; attempt += 1) {
      const requestToken = historyDetailEpoch.begin()
      const batch = await requireData(historyApi.get(batchId, false))
      if (expandedBatchId.value !== batchId) return null
      if (historyDetailEpoch.isCurrent(requestToken)) {
        if (loadingBatchId.value === batchId) loadingBatchId.value = null
        expandedBatchDetail = batch
        expandedPages.value = batch.pages
        expandedBatchJianpuText.value = batch.jianpu_text ?? ''
        return batch
      }
    }
    message.info(t('convert.history.updatingRetry'))
    return null
  }

  watch(() => store.currentPage?.id, () => {
    restoreCheckSeq++
    const id = store.currentPage?.historyPageId
    const entry = id == null ? undefined : restoredPages.get(id)
    if (entry) void validateRestoredBatchFiles([entry])
  }, { flush: 'post' })

  async function validateRestoredBatchFiles(pages: HistoryPage[]): Promise<void> {
    const seq = ++restoreCheckSeq
    const fileIds = pages
      .flatMap((entry) => [
        entry.input_file_id,
        entry.source_document_file_id,
        entry.musicxml_file_id,
        entry.svg_file_id,
        entry.overlay_file_id,
        entry.source_map_file_id,
        entry.omr_file_id,
      ])
      .filter((id): id is string => Boolean(id))
    if (!fileIds.length) return

    try {
      const exists = await requireData(filesApi.existsMany(fileIds))
      if (seq !== restoreCheckSeq) return
      const warnings: string[] = []
      for (const entry of pages) {
        const patch: Partial<TaskPage> = {}
        if (entry.input_file_id && !exists[entry.input_file_id]) {
          patch.inputFileId = ''
          patch.originalFileId = ''
          patch.originalFileName = ''
          warnings.push(`${entry.input_file_name}: ${t('convert.history.fileInvalid')}`)
        }
        if (entry.source_document_file_id && !exists[entry.source_document_file_id]) {
          patch.sourceDocumentFileId = ''
          patch.sourceDocumentName = ''
          patch.sourcePageIndex = -1
          patch.sourceRotation = 0
        }
        if (entry.musicxml_file_id && !exists[entry.musicxml_file_id]) {
          patch.musicxmlFileId = ''
          warnings.push(`${entry.input_file_name}: ${t('convert.history.musicxmlInvalid')}`)
        }
        if (entry.svg_file_id && !exists[entry.svg_file_id]) {
          patch.svgFileId = ''
          patch.svgFileIds = []
          warnings.push(`${entry.input_file_name}: ${t('convert.history.svgInvalid')}`)
        }
        if (entry.overlay_file_id && !exists[entry.overlay_file_id]) {
          patch.overlayFileId = ''
          warnings.push(`${entry.input_file_name}: ${t('convert.history.overlayInvalid')}`)
        }
        if (entry.source_map_file_id && !exists[entry.source_map_file_id]) {
          patch.sourceMapFileId = ''
          patch.textAnchors = []
          patch.deletedSourceIds = []
          warnings.push(`${entry.input_file_name}: ${t('convert.history.clickmapInvalid')}`)
        }
        if (entry.omr_file_id && !exists[entry.omr_file_id]) {
          patch.omrFileId = ''
          patch.deletedSourceIds = []
          warnings.push(`${entry.input_file_name}: ${t('convert.history.omrInvalid')}`)
        }
        if (Object.keys(patch).length) {
          store.patchPageByHistoryPageId(entry.id, patch)
        }
      }
      if (warnings.length) {
        log.addLog(t('convert.history.partialInvalid', { warnings: warnings.join(', ') }), 'warn')
        message.warning(t('convert.history.partialInvalidMsg', { warnings: warnings.join('; ') }))
      }
    } catch (e: unknown) {
      if (seq === restoreCheckSeq) {
        log.addLog(t('convert.history.validateFailed', { msg: e instanceof Error ? e.message : String(e) }), 'warn')
      }
    }
  }

  function replaceExpandedHistoryPage(page: HistoryPage): void {
    const index = expandedPages.value.findIndex((entry) => entry.id === page.id)
    if (index < 0) return
    expandedPages.value = expandedPages.value.map((entry) => (
      entry.id === page.id ? page : entry
    ))
    syncExpandedBatchSummary()
  }

  function handleHistoryPagePatched(detail: HistoryPagePatchDetail): void {
    const batchId = store.pages.find((page) => page.historyPageId === detail.id)?.historyBatchId
    if (batchId != null && batchId !== expandedBatchId.value) return
    expandedBatchDetail = null
    historyDetailEpoch.invalidate()
    if (loadingBatchId.value === expandedBatchId.value) {
      loadingBatchId.value = null
    }
    applyExpandedHistoryPagePatch(detail.id, detail.patch)
  }

  function applyExpandedHistoryPagePatch(
    pageId: number,
    patch: HistoryPagePatchDetail['patch'],
  ): boolean {
    const page = expandedPages.value.find((entry) => entry.id === pageId)
    if (!page) return false
    replaceExpandedHistoryPage({ ...page, ...patch })
    return true
  }

  function syncExpandedBatchSummary(batchId = expandedBatchId.value): void {
    if (batchId === null || !expandedPages.value.length) return
    const status = batchStatus(expandedPages.value.map((page) => page.status))
    const firstFileName = expandedPages.value[0]?.input_file_name ?? ''
    histBatches.value = histBatches.value.map((batch) => (
      batch.id === batchId
        ? {
            ...batch,
            status,
            page_count: expandedPages.value.length,
            first_file_name: firstFileName || batch.first_file_name,
          }
        : batch
    ))
  }

  function historyBatchName(batch: HistoryBatchListItem): string {
    return batch.display_name || batch.first_file_name || t('convert.history.unknown')
  }

  function historyPageName(page: HistoryPage, index: number): string {
    return page.display_name || page.input_file_name || t('convert.history.pageN', { n: index + 1 })
  }

  function handleHistoryBatchNameClick(event: MouseEvent, batch: HistoryBatchListItem): void {
    const previousBatchId = expandedBatchId.value
    void toggleBatchExpand(batch.id)
    if (event.detail === 1) {
      lastHistoryBatchNameClick = { batch, previousBatchId, selection: restoreSelection, event }
    }
  }

  function handleHistoryBatchSecondClick(event: MouseEvent): void {
    const first = lastHistoryBatchNameClick
    lastHistoryBatchNameClick = null
    if (!first || event.detail === 0 || first.selection !== restoreSelection) return
    const expectedBatchId = first.previousBatchId === first.batch.id ? null : first.batch.id
    if (expandedBatchId.value !== expectedBatchId) return

    // Switching batches can move the clicked title when the previous batch collapses.
    const sameSpot = Math.abs(event.clientX - first.event.clientX) <= 4
      && Math.abs(event.clientY - first.event.clientY) <= 4
    const movedTitle = event.target !== first.event.target
      && event.timeStamp - first.event.timeStamp <= HISTORY_NAME_CLICK_DELAY
    if (!sameSpot || (event.detail < 2 && !movedTitle)) return

    event.preventDefault()
    event.stopPropagation()
    void toggleBatchExpand(first.previousBatchId ?? first.batch.id)
    void openHistoryRename('batch', first.batch.id, historyBatchName(first.batch))
  }

  function cancelHistoryNameClick(): void {
    if (historyNameClickTimer !== undefined) clearTimeout(historyNameClickTimer)
    historyNameClickTimer = undefined
    pendingHistoryPageId.value = null
    const click = historyPageNameClick
    historyPageNameClick = null
    if (click?.retainedBatchIds.length) store.releaseInactiveBatches(click.retainedBatchIds)
  }

  function needsConfirmedHistoryPageClick(pages: readonly HistoryPage[]): boolean {
    return store.hasUnsavedChanges || hasPendingMeasureEdit() || editorTransposing.value
      || layoutEditorOpen.value || editMode.value
      || store.backgroundTaskCount > 0 || store.activePageTaskCount > 0
      || pages.some((page) => page.status === 'processing' || page.status === 'pending' || page.status === 'waiting')
  }

  function handleHistoryPageNameClick(event: MouseEvent, page: HistoryPage): void {
    if (event.detail > 1) return
    cancelHistoryNameClick()
    if (event.detail === 0 || store.isBusy) {
      void handleRestorePage(page)
      return
    }

    const click: HistoryPageNameClick = {
      pageId: page.id,
      previousBatchId: store.currentBatchId,
      previousPageId: store.currentPage?.id ?? null,
      previousRestoredPages: restoredPages,
      wasViewingFinal: isViewingFinal.value,
      previousRenderPageIndex: finalRenderPageIndex.value,
      selection: restoreSelection,
      deferred: needsConfirmedHistoryPageClick(expandedPages.value),
      openedBatchId: null,
      retainedBatchIds: [],
      finishRestore: null,
    }
    historyPageNameClick = click
    historyNameClickTimer = setTimeout(() => {
      if (historyPageNameClick !== click) return
      cancelHistoryNameClick()
      if (click.deferred && click.selection === restoreSelection) {
        void handleRestorePage(page)
      } else {
        click.finishRestore?.()
      }
    }, HISTORY_NAME_CLICK_DELAY)

    if (click.deferred) {
      pendingHistoryPageId.value = page.id
    } else {
      void handleRestorePage(page, click)
    }
  }

  async function renameHistoryPage(page: HistoryPage, name: string): Promise<void> {
    const click = historyPageNameClick
    let restoredPreviousPage = false
    if (click?.pageId === page.id && click.selection === restoreSelection) {
      restoreSelection++
      if (click.openedBatchId !== null && store.currentBatchId === click.openedBatchId
        && !store.isBusy && !needsConfirmedHistoryPageClick([])) {
        restoredPages = click.previousRestoredPages
        if (click.previousBatchId === null) {
          store.discardCurrentBatch()
        } else {
          store.selectBatch(click.previousBatchId)
          if (click.previousPageId) store.selectPageById(click.previousPageId)
          store.releaseInactiveBatches([click.openedBatchId])
        }
        // Keep the other retained batches when the first click is being undone.
        historyPageNameClick = null
        restoredPreviousPage = true
      }
    }
    await openHistoryRename('page', page.id, name)
    if (restoredPreviousPage && click?.wasViewingFinal && store.currentBatchId === click.previousBatchId) {
      const ids = store.currentBatchRenderPageFileIds
      setFinalSvgFileIds(ids.length ? ids : currentPageSvgIds())
      finalRenderPageIndex.value = click.previousRenderPageIndex
      isViewingFinal.value = true
    }
  }

  function isHistoryRenaming(kind: 'batch' | 'page', id: number): boolean {
    const target = historyRenameTarget.value
    return target?.kind === kind && target.id === id
  }

  function setHistoryRenameInput(element: unknown): void {
    historyRenameInput.value = element instanceof HTMLInputElement ? element : null
  }

  async function openHistoryRename(kind: 'batch' | 'page', id: number, name: string): Promise<void> {
    const click = historyPageNameClick
    if (click && click.openedBatchId === null && click.selection === restoreSelection) {
      restoreSelection++
    }
    cancelHistoryNameClick()
    lastHistoryBatchNameClick = null
    if (isHistoryRenaming(kind, id) || historyRenameSaving.value || (kind === 'page' && isReordering.value)) return
    historyRenameText.value = name
    historyRenameTarget.value = { kind, id, initialName: name }
    await nextTick()
    if (!isHistoryRenaming(kind, id)) return
    historyRenameInput.value?.focus()
    historyRenameInput.value?.select()
  }

  function handleHistoryRenameKey(event: KeyboardEvent): void {
    if (event.isComposing) return
    if (event.key === 'Enter') {
      event.preventDefault()
      void saveHistoryRename()
    } else if (event.key === 'Escape') {
      event.preventDefault()
      if (!historyRenameSaving.value) historyRenameTarget.value = null
    }
  }

  async function saveHistoryRename(): Promise<void> {
    const target = historyRenameTarget.value
    if (!target || historyRenameSaving.value) return
    const name = historyRenameText.value.trim()
    if (name === target.initialName.trim()) {
      historyRenameTarget.value = null
      return
    }
    historyRenameSaving.value = true
    try {
      const rename = target.kind === 'batch' ? historyApi.renameBatch : historyApi.renamePage
      const { display_name } = await requireData(rename(target.id, { display_name: name || null }))
      if (target.kind === 'batch') {
        if (display_name) {
          for (const page of store.pages) {
            if (page.historyBatchId === target.id) store.patchPageById(page.id, { batchLabel: display_name })
          }
        }
        histBatches.value = histBatches.value.map((batch) => (
          batch.id === target.id ? { ...batch, display_name } : batch
        ))
        if (expandedBatchDetail?.id === target.id) {
          expandedBatchDetail = { ...expandedBatchDetail, display_name }
        }
        if (historyListPending.value) void loadHistory(false, { refreshExpanded: false })
      } else {
        handleHistoryPagePatched({ id: target.id, patch: { display_name } })
      }
      historyRenameTarget.value = null
    } catch (error: unknown) {
      const detail = error instanceof Error ? error.message : String(error)
      message.error(t('convert.history.renameFailed', { msg: detail }))
    } finally {
      historyRenameSaving.value = false
    }
  }

  function historySourceLabel(batch: HistoryBatchListItem): string {
    return batch.source_types?.map((type) => t(`convert.history.sourceTypes.${type}`)).join(' / ')
      || t('convert.history.sourceTypes.unknown')
  }

  function batchStatus(statuses: string[]): string {
    if (statuses.some((status) => status === 'failed')) return 'failed'
    if (statuses.some((status) => status === 'processing' || status === 'pending')) return 'processing'
    if (statuses.some((status) => status === 'waiting' || status === 'transcription_pending')) return 'waiting'
    return 'completed'
  }

  function formatTime(iso: string): string {
    if (!iso) return ''
    const d = new Date(iso.replace(' ', 'T'))
    if (isNaN(d.getTime())) return iso
    const p = (n: number) => String(n).padStart(2, '0')
    return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
  }

  function historyStatusClass(status: string): string {
    if (status === 'completed') return 'ok'
    if (status === 'processing' || status === 'pending' || status === 'waiting' || status === 'transcription_pending') return 'processing'
    if (status === 'unrecognized') return 'unrecognized'
    return 'err'
  }

  async function handleHistoryPageClick(page: HistoryPage): Promise<void> {
    cancelHistoryNameClick()
    await handleRestorePage(page)
  }
  function invalidateHistorySelection() {
    restoreSelection++
    cancelHistoryNameClick()
  }

  return {
    invalidateHistorySelection, historyRenameText, historyRenameSaving, pendingHistoryPageId, historyOpen,
    histBatches, histLoading, historyTotal, historyHasMore, historyListPending,
    historyLoadingMore, expandedBatchId, expandedPages, loadingBatchId, draggedPageIndex,
    dragOverIndex, canReorderBatch, toggleHistory, loadHistory, onHistoryScroll,
    loadMoreHistory, handleDeleteAll, handleDeleteBatch, toggleBatchExpand,
    handlePageDragStart, handlePageDragOver, handlePageDrop, handlePageDragEnd,
    historyBatchName, historyPageName, handleHistoryBatchNameClick,
    handleHistoryBatchSecondClick, cancelHistoryNameClick, handleHistoryPageNameClick,
    renameHistoryPage, isHistoryRenaming, setHistoryRenameInput, openHistoryRename,
    handleHistoryRenameKey, saveHistoryRename, historySourceLabel, formatTime,
    historyStatusClass, handleHistoryPageClick,
  }
}
