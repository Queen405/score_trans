import { notice, errorNotice } from '../i18n/notice'
import { useHistoryList } from './useHistoryList'
import { useRestoredFiles } from './useRestoredFiles'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { type JianpuLayoutConfig } from '../utils/jianpuLayout'
import { useLogStore } from '../stores/log'
import { liveRecognitionTaskPatch } from '../utils/liveRecognitionState'
import { t } from '../i18n'
import { useMessage } from 'naive-ui'
import type { usePublicationState } from './usePublicationState'
import { nextTick, onMounted, onUnmounted, ref, type Ref } from 'vue'
import type { HistoryBatchListItem, HistoryBatch, HistoryPage } from '../models/types'
import { restoreSourcePage } from '../utils/historyPageState'
import { listenHistoryPagePatched, listenHistoryUpdated } from '../utils/historyEvents'
import { useHistoryDetails } from './useHistoryDetails'
import { useHistoryReorder } from './useHistoryReorder'
import { useHistoryRename } from './useHistoryRename'
import { useHistoryDeletion } from './useHistoryDeletion'

interface HistoryBrowserOptions {
  publication: ReturnType<typeof usePublicationState>
  persistUnsavedBeforeReplace: (action: 'restore') => Promise<boolean>
  flashCurrentPageSection: (source: string) => void
  hasPendingMeasureEdit: () => boolean
  editorTransposing: Readonly<Ref<boolean>>
  editMode: Ref<boolean>
}

/** 历史面板只协调当前选择与工作区恢复。单击可以预览，双击重命名时撤回临时选择。 */
export function useHistoryBrowser({
  publication, persistUnsavedBeforeReplace, flashCurrentPageSection,
  hasPendingMeasureEdit, editorTransposing, editMode,
}: HistoryBrowserOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()
  const { previousEngineRender, isViewingFinal, layoutEditorOpen, finalRenderPageIndex, setFinalSvgFileIds, currentPageSvgIds } = publication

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
  let stopHistoryUpdatedListener: (() => void) | null = null
  let stopHistoryPagePatchedListener: (() => void) | null = null
  let restoreSelection = 0
  let restoredPages = new Map<number, HistoryPage>()
  useRestoredFiles(id => restoredPages.get(id))

  const list = useHistoryList((refresh): void => { details.refreshSummary(refresh) })
  const details = useHistoryDetails(list)
  const { expandedBatchId, expandedPages, fetchStableHistoryBatch } = details
  const deletion = useHistoryDeletion(list, details)
  const { isReordering, ...reorder } = useHistoryReorder(details, cancelHistoryNameClick)
  const { beginRename, ...rename } = useHistoryRename(details, isReordering)

  onMounted(() => {
    if (!settings.loaded) void settings.load()
    list.loadHistory()
    stopHistoryUpdatedListener = listenHistoryUpdated(() => {
      details.invalidateDetails()
      void list.loadHistory(false, { refreshExpanded: false })
    })
    stopHistoryPagePatchedListener = listenHistoryPagePatched(details.handleHistoryPagePatched)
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
    if (historyOpen.value) list.loadHistory(false, { refreshExpanded: false })
  }

  async function toggleBatchExpand(batchId: number) {
    invalidateHistorySelection()
    await details.changeExpandedBatch(batchId)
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

    let batch: HistoryBatch | null
    try {
      batch = await fetchStableHistoryBatch(batchId)
    } catch (error: unknown) {
      if (current()) log.addError(notice('convert.history.refreshDetailFailed', {
        msg: errorNotice(error),
      }))
      return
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
    const preview = click && historyPageNameClick === click ? click : null
    const retainedBatchIds = store.loadBatch(
      allPages.map(entry => ({
        ...restoreSourcePage(entry),
        manualJianpu: !!batch.manual_jianpu_id,
        batchLabel: batch.display_name ?? undefined,
        historyBatchId: batchId,
        ...liveRecognitionTaskPatch(entry.id, entry.status),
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
    const flashRestoredPage = () => flashCurrentPageSection('convert.log.sourceHistoryRestore')
    const finishRestore = () => {
      if (!stillRestored()) return
      previousEngineRender.value = layoutVersionChanged
        ? { batchId: restoredBatchId, text: store.currentBatchJianpuText }
        : null
      if (!preview) flashRestoredPage()
      const restored = allPages[pageIndex]
      for (const reason of restored?.error_message ?? []) {
        log.addLog(notice('issue.historyEntry', { name: restored.input_file_name, reason }),
          restored.status === 'failed' ? 'error' : 'warn')
      }
      message.success(t('convert.history.restored', { count: allPages.length }))
    }
    isViewingFinal.value = false
    if (preview) {
      // 确认单击前保留原批次，让双击重命名可以撤销这次打开。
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
        // 撤销预览只释放临时打开的批次。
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

  async function openHistoryRename(kind: 'batch' | 'page', id: number, name: string): Promise<void> {
    const click = historyPageNameClick
    if (click && click.openedBatchId === null && click.selection === restoreSelection) {
      restoreSelection++
    }
    cancelHistoryNameClick()
    lastHistoryBatchNameClick = null
    await beginRename(kind, id, name)
  }

  function historySourceLabel(batch: HistoryBatchListItem): string {
    return batch.source_types?.map((type) => t(`convert.history.sourceTypes.${type}`)).join(' / ')
      || t('convert.history.sourceTypes.unknown')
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
    ...list, ...deletion, ...rename, ...reorder,
    invalidateHistorySelection, pendingHistoryPageId, historyOpen,
    expandedBatchId, expandedPages, loadingBatchId: details.loadingBatchId,
    toggleHistory, toggleBatchExpand, historyBatchName, historyPageName,
    handleHistoryBatchNameClick, handleHistoryBatchSecondClick, cancelHistoryNameClick,
    handleHistoryPageNameClick, renameHistoryPage, openHistoryRename, historySourceLabel,
    formatTime, historyStatusClass, handleHistoryPageClick,
  }
}
