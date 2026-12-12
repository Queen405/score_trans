import { ref, computed } from 'vue'
import type { HistoryDetails } from './useHistoryDetails'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import { parseJianpuPageSections, restoreJianpuPageText, serializeJianpuPageSections } from '../utils/jianpuPageSections'
import { t } from '../i18n'
import { useMessage } from 'naive-ui'

/** 拖动只属于开始时的批次。保存结果可以更新原批次，但不能替换用户后来展开的详情。 */
export function useHistoryReorder(details: HistoryDetails, cancelHistoryNameClick: () => void) {
  const { expandedBatchId, expandedPages, loadingBatchId, expandedBatchJianpuText } = details
  const store = useWorkspaceStore()
  const message = useMessage()
  const log = useLogStore()
  const draggedPageIndex = ref<number | null>(null)
  const dragOverIndex = ref<number | null>(null)
  const isReordering = ref(false)
  const canReorderBatch = computed(() => {
    if (expandedPages.value.length < 2) return false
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

      details.acceptReorder(result, newBatchText)
      store.reorderBatchPages(batchId, orderedPageIds, pageUpdates, newBatchText)
      message.success(t('convert.history.orderUpdated'))
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : String(e)
      log.addError(t('convert.history.sortFailed', { msg }))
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
