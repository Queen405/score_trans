import { useReviewJobs } from '../stores/reviewJobs'
import { clearPendingReviews } from '../utils/pendingReview'
import { notice, errorNotice } from '../i18n/notice'
import { useWorkspaceStore } from '../stores/workspace'
import { useRecognitionStore } from '../stores/recognition'
import { useLogStore } from '../stores/log'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import { t, present } from '../i18n'
import { useMessage } from 'naive-ui'
import type { useHistoryList } from './useHistoryList'
import type { HistoryDetails } from './useHistoryDetails'

function removeSuggestions(message: ReturnType<typeof useMessage>, id?: number) {
  try {
    clearPendingReviews(id)
  } catch {
    message.warning(t('convert.review.storage'))
  }
}

/** 只有服务端确认删除，才同时更新历史列表、任务跟踪和未保存工作区的写入资格。 */
export function useHistoryDeletion(list: ReturnType<typeof useHistoryList>, details: HistoryDetails) {
  const store = useWorkspaceStore()
  const message = useMessage()
  const log = useLogStore()
  const reviews = useReviewJobs()
  const recognitionTimeline = useRecognitionStore()
  const { histBatches, historyTotal, loadHistory, clearHistoryList } = list
  async function handleDeleteAll(): Promise<void> {
    await requireData(historyApi.deleteAll())
    reviews.forget()
    removeSuggestions(message)
    store.markAllHistoryBatchesDeleted()
    recognitionTimeline.forgetBatch()
    clearHistoryList()
    details.clearDetails()
    message.success(t('convert.history.cleared'))
  }

  async function handleDeleteBatch(batchId: number): Promise<void> {
    try {
      await requireData(historyApi.deleteOne(batchId))
      reviews.forget(batchId)
      removeSuggestions(message, batchId)
      store.markHistoryBatchDeleted(batchId)
      recognitionTimeline.forgetBatch(batchId)
      histBatches.value = histBatches.value.filter((batch) => batch.id !== batchId)
      if (historyTotal.value !== null) historyTotal.value = Math.max(0, historyTotal.value - 1)
      if (details.expandedBatchId.value === batchId) details.clearDetails()
      void loadHistory(false)
      message.success(t('convert.history.deleted'))
    } catch (e: unknown) {
      const msg = errorNotice(e)
      log.addError(notice('convert.history.deleteFailed', { msg }))
      message.error(present(msg))
    }
  }

  return { handleDeleteAll, handleDeleteBatch }
}
