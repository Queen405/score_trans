import { notice, errorNotice } from '../i18n/notice'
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

    // 先按原页序补齐空段落，移动时把源页 ID 和编辑过的正文视为一对。
    const original = expandedPages.value
    const restoredText = restoreJianpuPageText(expandedBatchJianpuText.value, original.map(page => ({
      inputFileName: page.input_file_name,
      jianpuText: page.jianpu_text,
    })))
    const sections = parseJianpuPageSections(restoredText)

    if (sections.length !== original.length) {
      message.error(t('convert.history.orderMismatch'))
      return
    }

    const rows = original.map((page, i) => ({ id: page.id, section: sections[i]! }))
    const [moved] = rows.splice(fromIndex, 1)
    rows.splice(toIndex, 0, moved)
    const newBatchText = serializeJianpuPageSections(
      rows.map(({ section }, pageIndex) => ({ ...section, pageIndex })),
    )
    const orderedPageIds = rows.map(row => row.id)
    const pageUpdates = rows.map(row => ({ jianpuText: row.section.body }))

    isReordering.value = true
    try {
      const result = await requireData(historyApi.reorderPages(batchId, {
        jianpu_text: newBatchText,
        pages: rows.map(({ id, section }) => ({ page_id: id, jianpu_text: section.body })),
      }))

      details.acceptReorder(result, newBatchText)
      store.reorderBatchPages(batchId, orderedPageIds, pageUpdates, newBatchText)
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
