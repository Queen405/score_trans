import { notice, errorNotice } from '../i18n/notice'
import { ref, computed } from 'vue'
import type { HistoryDetails } from './useHistoryDetails'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import { planPageOrder } from '../utils/historyPageOrder'
import { t } from '../i18n'
import { useMessage } from 'naive-ui'

/** 拖动只属于开始时的批次。保存结果可以更新原批次，但不能替换用户后来展开的详情。 */
export function useHistoryReorder(details: HistoryDetails, cancelHistoryNameClick: () => void, blocked = () => false, clearPreview?: () => void) {
  const { expandedBatchId, expandedPages, loadingBatchId } = details
  const store = useWorkspaceStore()
  const message = useMessage()
  const log = useLogStore()
  const draggedPageIndex = ref<number | null>(null)
  const dragOverIndex = ref<number | null>(null)
  const isReordering = ref(false)
  const canReorderBatch = computed(() => {
    if (store.isBusy || blocked() || expandedPages.value.length < 2) return false
    if (loadingBatchId.value !== null || isReordering.value) return false
    return !expandedPages.value.some((page) =>
      page.status === 'pending'
      || page.status === 'processing'
      || page.status === 'waiting',
    )
  })
  let draggedBatchId: number | null = null
  function handlePageDragStart(event: DragEvent, index: number): void {
    cancelHistoryNameClick()
    draggedBatchId = expandedBatchId.value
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
    if (draggedBatchId !== expandedBatchId.value || !canReorderBatch.value || from === null || from === index) return
    void handleReorder(from, index)
  }

  function handlePageDragEnd(): void {
    draggedPageIndex.value = null
    dragOverIndex.value = null
  }

  async function handleReorder(fromIndex: number, toIndex: number): Promise<void> {
    const batchId = expandedBatchId.value
    if (!batchId) return

    const plan = prepareOrder(store, details, batchId, fromIndex, toIndex)
    if (!plan) {
      message.error(t('convert.history.orderMismatch'))
      return
    }
    const { saved, currentLocal, draft } = plan
    isReordering.value = true
    try {
      const result = await requireData(historyApi.reorderPages(batchId, saved))
      details.acceptReorder(result, saved.jianpu_text)
      // 回执到达时重新读取编辑器，保留等待期间的编辑及未保存标记。
      const active = currentLocal()
      const edited = !!active && store.isBatchJianpuDirty(active)
      const latest = edited ? draft(active) : saved
      if (!latest) {
        message.error(t('convert.history.orderMismatch'))
        return
      }
      store.reorderBatchPages(batchId, latest.pages.map(p => p.page_id),
        latest.pages.map(p => ({ jianpuText: p.jianpu_text })), latest.jianpu_text, edited)
      if (active && active === store.currentBatchId) clearPreview?.()
      message.success(t('convert.history.orderUpdated'))
    } catch (e: unknown) {
      const msg = errorNotice(e)
      log.addError(notice('convert.history.sortFailed', { msg }))
      message.error(t('convert.history.sortFailed', { msg }))
      if (expandedBatchId.value === batchId) {
        await details.refreshExpandedBatch(batchId, { clear: false, showLoading: false })
      }
    } finally {
      isReordering.value = false
    }
  }

  return {
    draggedPageIndex, dragOverIndex, canReorderBatch, isReordering,
    handlePageDragStart, handlePageDragOver, handlePageDrop, handlePageDragEnd,
  }
}

function prepareOrder(
  store: ReturnType<typeof useWorkspaceStore>, details: HistoryDetails,
  batchId: number, fromIndex: number, toIndex: number,
) {
  const original = details.expandedPages.value.slice()
  const loaded = store.pages.filter(p => p.historyBatchId === batchId)
  if (loaded.length && (loaded.length !== original.length || loaded.some((p, i) => p.historyPageId !== original[i]?.id))) {
    return
  }
  const order = original.map((_, i) => i)
  order.splice(toIndex, 0, ...order.splice(fromIndex, 1))
  const currentLocal = () => store.pages.find(p => p.historyBatchId === batchId)?.batchId
  const draft = (id: string) => planPageOrder(original, store.batchJianpuTextFor(id), order, true)
  const local = currentLocal()
  const dirty = local && store.isBatchJianpuDirty(local)
  const snapshot = local && !dirty ? store.batchJianpuTextFor(local) : details.expandedBatchJianpuText.value
  const saved = planPageOrder(original, snapshot, order)
  if (!saved || (local && dirty && !draft(local))) {
    return
  }
  return { saved, currentLocal, draft }
}
