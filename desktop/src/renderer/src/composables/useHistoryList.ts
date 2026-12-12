import { ref } from 'vue'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import { useLogStore } from '../stores/log'
import type { HistoryBatchListItem } from '../models/types'
import { t } from '../i18n'

/** 列表先到即可显示。总数和下一页只更新发起请求时的列表，删除全部时同时撤销在途响应。 */
export function useHistoryList(afterLoad: (refreshExpanded: boolean) => void) {
  const log = useLogStore()
  const histBatches = ref<HistoryBatchListItem[]>([])
  const HISTORY_PAGE_SIZE = 20
  const histLoading = ref(false)
  const historyTotal = ref<number | null>(null)
  const historyHasMore = ref(false)
  const historyListPending = ref(false)
  const historyLoadingMore = ref(false)
  let historyListRequestSeq = 0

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
      afterLoad(refreshExpanded)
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

  function clearHistoryList(): void {
    historyListRequestSeq++
    histLoading.value = false
    historyListPending.value = false
    historyLoadingMore.value = false
    historyHasMore.value = false
    historyTotal.value = 0
    histBatches.value = []
  }

  return {
    histBatches, histLoading, historyTotal, historyHasMore, historyListPending, historyLoadingMore,
    loadHistory, onHistoryScroll, loadMoreHistory, clearHistoryList,
  }
}
