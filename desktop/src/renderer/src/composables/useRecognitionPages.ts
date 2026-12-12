import { useWorkspaceStore } from '../stores/workspace'
import type { HistoryPage, TaskStatusEvent } from '../models/types'
import { historyPageContent } from '../utils/historyPageState'
import type { TaskPage } from '../models/workspace'
import { notifyHistoryPagePatched } from '../utils/historyEvents'
import { type RecognitionProgress, getLiveRecognitionHistoryPageId, liveRecognitionTaskPatch, updateLiveRecognitionPage } from '../utils/liveRecognitionState'
import { t } from '../i18n'
import { type RecognitionTarget } from '../utils/recognitionResults'
/** 按本地页 ID 或仍在运行的历史页 ID 写回进度，避免将旧任务投到新选择的源页。 */
export function useRecognitionPages() {
  const store = useWorkspaceStore()

  function patchRecognitionPage(pageId: string, patch: Partial<TaskPage>): void {
    if (store.patchPageById(pageId, patch)) return
    const historyPageId = getLiveRecognitionHistoryPageId(pageId)
    if (historyPageId) {
      store.patchPageByHistoryPageId(historyPageId, patch)
    }
  }

  // 进度同时送到当前工作区和后台任务。历史列表只需要状态和失败原因。
  function publishProgress(pageId: string, patch: Omit<RecognitionProgress, 'taskId'> & { taskId?: string }): void {
    patchRecognitionPage(pageId, patch)
    updateLiveRecognitionPage(pageId, patch)
    const page = store.pages.find(p => p.id === pageId)
    const id = page?.historyPageId ?? getLiveRecognitionHistoryPageId(pageId)
    if (id) notifyHistoryPagePatched({ id, patch: { status: patch.status, error_message: patch.errorMessage } })
  }

  function updatePageProgress(pageId: string, event: TaskStatusEvent): void {
    if (event.status === 'completed') return
    const failed = event.status === 'failed'
    const text = taskProgressText(event)
    publishProgress(pageId, {
      taskId: event.task_id,
      status: failed ? 'failed' : 'processing',
      taskProgressStatus: event.status,
      progressPercent: Math.max(0, Math.min(99, Math.round(event.percent))),
      progressMessage: text,
      errorMessage: failed ? text : '',
    })
  }

  function markPageProcessing(target: RecognitionTarget, messageText: string, percent: number, taskProgressStatus = 'pending'): void {
    publishProgress(target.pageId, {
      status: 'processing',
      taskProgressStatus,
      progressPercent: percent,
      progressMessage: messageText,
      errorMessage: '',
    })
  }

  function syncStoreFromHistoryPage(pageId: string, page: HistoryPage): void {
    const existing = store.pages.find((entry) => entry.id === pageId)
      ?? store.pages.find((entry) => entry.historyPageId === page.id)
    const patch = {
      ...historyPageContent(page),
      ocrText: page.ocr_text,
      svgFileIds: existing?.svgFileId === page.svg_file_id && existing.svgFileIds.length
        ? existing.svgFileIds : (page.svg_file_id ? [page.svg_file_id] : []),
      historyBatchId: page.batch_id ?? null,
      progressPercent: page.status === 'processing' ? 99 : 100,
      progressMessage: page.status === 'completed'
          ? t('recognize.progress.done')
        : page.status === 'transcription_pending'
          ? t('recognize.transcription.pagePending')
          : page.status === 'processing'
            ? (page.error_message || t('recognize.progress.rerendering'))
            : page.error_message,
      ...liveRecognitionTaskPatch(page.id, page.status),
    }
    if (!store.patchPageById(pageId, patch)) {
      store.patchPageByHistoryPageId(page.id, patch)
    }
  }

  function taskProgressText(event: TaskStatusEvent): string {
    if (event.status === 'pending') return t('recognize.status.queued')
    if (event.status === 'failed') return event.error || event.message || t('recognize.progress.taskFailed')
    return event.message || event.stage || t('recognize.progress.processing')
  }

  return {
    patchRecognitionPage, updatePageProgress, markPageProcessing,
    syncStoreFromHistoryPage,
  }
}
