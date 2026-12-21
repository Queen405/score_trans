import { notice, errorNotice } from '../i18n/notice'
import { ref, onUnmounted } from 'vue'
import type { HistoryBatch, HistoryPage } from '../models/types'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import { createRequestEpoch } from '../utils/asyncCoordination'
import { t } from '../i18n'
import { useMessage } from 'naive-ui'
import type { HistoryPagePatchDetail } from '../utils/historyEvents'
import type { useHistoryList } from './useHistoryList'

/** 展开、刷新与局部补丁共享请求序号。旧请求不得覆盖后来选中的批次。 */
export function useHistoryDetails(list: ReturnType<typeof useHistoryList>) {
  const { histBatches } = list
  const store = useWorkspaceStore()
  const message = useMessage()
  const log = useLogStore()
  const expandedBatchId = ref<number | null>(null)
  const expandedPages = ref<HistoryPage[]>([])
  const expandedBatchJianpuText = ref('')
  const loadingBatchId = ref<number | null>(null)
  const historyDetailEpoch = createRequestEpoch()
  let expandedBatchDetail: HistoryBatch | null = null
  let historyDetailVersion = 0

  function clearDetails() {
    expandedBatchId.value = null
    expandedBatchDetail = null
    expandedPages.value = []
    expandedBatchJianpuText.value = ''
    loadingBatchId.value = null
    historyDetailEpoch.invalidate()
  }
  onUnmounted(clearDetails)

  function invalidateDetails() {
    expandedBatchDetail = null
    historyDetailVersion++
  }

  function acceptReorder(batch: HistoryBatch, text: string) {
    if (expandedBatchId.value !== batch.id) return
    historyDetailEpoch.invalidate()
    loadingBatchId.value = null
    expandedBatchDetail = batch
    expandedPages.value = batch.pages
    expandedBatchJianpuText.value = batch.jianpu_text ?? text
    syncExpandedBatchSummary()
  }

  function renameBatchSummary(id: number, display_name: string | null) {
    histBatches.value = histBatches.value.map(batch => batch.id === id ? { ...batch, display_name } : batch)
    if (expandedBatchDetail?.id === id) expandedBatchDetail = { ...expandedBatchDetail, display_name }
    if (list.historyListPending.value) void list.loadHistory(false, { refreshExpanded: false })
  }

  async function changeExpandedBatch(batchId: number) {
    if (expandedBatchId.value === batchId) return clearDetails()
    expandedBatchDetail = null
    expandedBatchId.value = batchId
    await refreshExpandedBatch(batchId, { clear: true, showLoading: true })
  }

  function refreshSummary(refreshExpanded: boolean) {
    syncExpandedBatchSummary()
    const openId = expandedBatchId.value
    if (openId !== null && refreshExpanded) {
      void refreshExpandedBatch(openId, { clear: false, showLoading: false })
    }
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
        log.addError(notice('convert.history.detailLoadFailed', { msg: errorNotice(e) }))
        expandedPages.value = []
      }
    } finally {
      if (historyDetailEpoch.isCurrent(requestToken) && loadingBatchId.value === batchId) {
        loadingBatchId.value = null
      }
    }
  }
  async function fetchStableHistoryBatch(batchId: number): Promise<HistoryBatch | null> {
    if (expandedBatchDetail?.id === batchId) return expandedBatchDetail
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

  function batchStatus(statuses: string[]): string {
    if (statuses.some((status) => status === 'failed')) return 'failed'
    if (statuses.some((status) => status === 'processing' || status === 'pending')) return 'processing'
    if (statuses.some((status) => status === 'waiting' || status === 'transcription_pending')) return 'waiting'
    return 'completed'
  }

  return {
    expandedBatchId, expandedPages, expandedBatchJianpuText, loadingBatchId,
    clearDetails, invalidateDetails, changeExpandedBatch, refreshSummary, refreshExpandedBatch,
    acceptReorder, renameBatchSummary, fetchStableHistoryBatch, handleHistoryPagePatched,
  }
}

export type HistoryDetails = ReturnType<typeof useHistoryDetails>
