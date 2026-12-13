import type { Ref } from 'vue'
import type { HistoryBatch, HistoryPage } from '../models/types'
import type { JianpuLayoutConfig } from '../utils/jianpuLayout'
import { restoreSourcePage, restoredFileRefs, type RestoredFileRefs } from '../utils/historyPageState'
import { liveRecognitionTaskPatch } from '../utils/liveRecognitionState'
import { useWorkspaceStore } from '../stores/workspace'

export interface HistoryPageNameClick {
  pageId: number
  previousBatchId: string | null
  previousPageId: string | null
  previousRestoredPages: Map<number, RestoredFileRefs>
  wasViewingFinal: boolean
  previousRenderPageIndex: number
  selection: number
  deferred: boolean
  previewSourceId: string | null
  openedBatchId: string | null
  retainedBatchIds: string[]
  finishRestore: (() => void) | null
}

interface SelectionOptions {
  expandedBatchId: Readonly<Ref<number | null>>
  hasPendingEditorAction: () => boolean
  persistUnsavedBeforeReplace: (action: 'restore') => Promise<boolean>
}

/** 同批次复用工作区的源页和正文，历史列表提供的快照只用来识别目标。 */
export function useHistoryPageSelection({
  expandedBatchId, hasPendingEditorAction, persistUnsavedBeforeReplace,
}: SelectionOptions) {
  const store = useWorkspaceStore()

  function loadedSourceId(page: HistoryPage): string | undefined {
    const batchId = expandedBatchId.value
    if (batchId == null) return
    return store.currentBatchPages.find(entry =>
      entry.historyBatchId === batchId && entry.historyPageId === page.id,
    )?.id
  }

  function needsConfirmedHistoryPageClick(pages: readonly HistoryPage[], target?: HistoryPage): boolean {
    if (hasPendingEditorAction()) return true
    if (target && loadedSourceId(target) !== undefined) return false
    return store.hasUnsavedChanges
      || store.backgroundTaskCount > 0 || store.activePageTaskCount > 0
      || pages.some((page) => page.status === 'processing' || page.status === 'pending' || page.status === 'waiting')
  }

  async function selectLoadedPage(
    sourceId: string, current: () => boolean, click?: HistoryPageNameClick,
  ): Promise<void> {
    if (store.currentPage?.id === sourceId) return store.showAllRecognitionPages()
    if (hasPendingEditorAction() && !(await persistUnsavedBeforeReplace('restore'))) return
    if (!current() || store.isBusy) return
    if (click) click.previewSourceId = sourceId
    store.showAllRecognitionPages()
    store.selectPageById(sourceId)
  }

  function undoSourcePreview(click: HistoryPageNameClick): void {
    if (!click.previewSourceId || !click.previousPageId) return
    if (store.currentPage?.id !== click.previewSourceId || store.currentBatchId !== click.previousBatchId) return
    if (!store.isBusy && !hasPendingEditorAction()) store.selectPageById(click.previousPageId)
  }

  return { loadedSourceId, selectLoadedPage, needsConfirmedHistoryPageClick, undoSourcePreview }
}

/** 只有更换批次或当前工作区缺少目标页时，才从历史快照重建整个工作区。 */
export function loadHistoryBatch(
  store: ReturnType<typeof useWorkspaceStore>, batch: HistoryBatch, pageIndex: number, retainPreviousBatches: boolean,
): { retainedBatchIds: string[]; layoutVersionChanged: boolean; files: Map<number, RestoredFileRefs> } {
  const engineChanged = !!batch.current_engine_version && batch.engine_version !== batch.current_engine_version
  const renderOutputStale = !!batch.render_output_stale || engineChanged
  const pendingHistoryPageIds = batch.pending_jianpu_page_ids ?? []

  const retainedBatchIds = store.loadBatch(
    batch.pages.map(entry => ({
      ...restoreSourcePage(entry),
      manualJianpu: !!batch.manual_jianpu_id,
      batchLabel: batch.display_name ?? undefined,
      historyBatchId: batch.id,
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
    { retainPreviousBatches },
  )
  const layoutVersionChanged = engineChanged && !batch.render_output_stale
  const files = new Map(batch.pages.map(entry => [entry.id, restoredFileRefs(entry)]))
  return { retainedBatchIds, layoutVersionChanged, files }
}
