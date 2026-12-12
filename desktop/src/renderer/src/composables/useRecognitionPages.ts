import { useWorkspaceStore } from '../stores/workspace'
import type { HistoryPage, TaskStatusEvent } from '../models/types'
import type { TaskPage, TaskPageStatus } from '../models/workspace'
import { notifyHistoryPagePatched } from '../utils/historyEvents'
import { getLiveRecognitionHistoryPageId, liveRecognitionTaskPatch, updateLiveRecognitionPage } from '../utils/liveRecognitionState'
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

  function updatePageProgress(pageId: string, event: TaskStatusEvent): void {
    if (event.status === 'completed') return
    const failed = event.status === 'failed'
    const patch: Partial<TaskPage> = {
      taskId: event.task_id,
      status: failed ? 'failed' : 'processing',
      taskProgressStatus: event.status,
      progressPercent: Math.max(0, Math.min(99, Math.round(event.percent))),
      progressMessage: taskProgressText(event),
      errorMessage: failed ? taskProgressText(event) : '',
    }
    patchRecognitionPage(pageId, patch)
    updateLiveRecognitionPage(pageId, {
      taskId: event.task_id,
      status: failed ? 'failed' : 'processing',
      taskProgressStatus: event.status,
      progressPercent: patch.progressPercent ?? 0,
      progressMessage: patch.progressMessage ?? '',
      errorMessage: patch.errorMessage ?? '',
    })
    const page = store.pages.find((p) => p.id === pageId)
    const historyPageId = page?.historyPageId ?? getLiveRecognitionHistoryPageId(pageId)
    if (historyPageId) {
      notifyHistoryPagePatched({
        id: historyPageId,
        patch: {
          status: failed ? 'failed' : 'processing',
          error_message: failed ? taskProgressText(event) : '',
        },
      })
    }
  }

  function markPageProcessing(target: RecognitionTarget, messageText: string, percent: number, taskProgressStatus = "pending"): void {
    const patch: Partial<TaskPage> = {
      status: 'processing',
      taskProgressStatus,
      progressPercent: percent,
      progressMessage: messageText,
      errorMessage: '',
    }
    patchRecognitionPage(target.pageId, patch)
    updateLiveRecognitionPage(target.pageId, {
      status: 'processing',
      taskProgressStatus,
      progressPercent: percent,
      progressMessage: messageText,
      errorMessage: '',
    })
    const page = store.pages.find((p) => p.id === target.pageId)
    const historyPageId = page?.historyPageId ?? getLiveRecognitionHistoryPageId(target.pageId)
    if (historyPageId) {
      notifyHistoryPagePatched({
        id: historyPageId,
        patch: { status: 'processing', error_message: '' },
      })
    }
  }

  function syncStoreFromHistoryPage(pageId: string, page: HistoryPage): void {
    const existing = store.pages.find((entry) => entry.id === pageId)
      ?? store.pages.find((entry) => entry.historyPageId === page.id)
    const hasTextAnchorBaseline = page.text_anchor_baseline_text !== undefined
      && page.text_anchor_baseline_anchors !== undefined
    const patch = {
      historyPageId: page.id,
      taskId: page.task_id || '',
      musicxmlFileId: page.musicxml_file_id,
      jianpuText: page.jianpu_text,
      ocrText: page.ocr_text,
      svgFileId: page.svg_file_id,
      overlayFileId: page.overlay_file_id || page.overlay_svg_file_id || '',
      sourceMapFileId: page.source_map_file_id ?? '',
      textHash: page.text_hash ?? '',
      textAnchors: page.text_anchors ?? [],
      textAnchorBaselineText: hasTextAnchorBaseline
        ? page.text_anchor_baseline_text
        : page.jianpu_text,
      textAnchorBaselineAnchors: hasTextAnchorBaseline
        ? page.text_anchor_baseline_anchors
        : (page.text_anchors ?? []),
      textAttachments: page.text_attachments ?? [],
      svgFileIds: existing?.svgFileId === page.svg_file_id && existing.svgFileIds.length
        ? existing.svgFileIds : (page.svg_file_id ? [page.svg_file_id] : []),
      historyBatchId: page.batch_id ?? null,
      status: page.status as TaskPageStatus,
      progressPercent: page.status === 'processing' ? 99 : 100,
      progressMessage: page.status === 'completed'
          ? t('recognize.progress.done')
        : page.status === 'transcription_pending'
          ? t('recognize.transcription.pagePending')
          : page.status === 'processing'
            ? (page.error_message || t('recognize.progress.rerendering'))
            : page.error_message,
      errorMessage: page.error_message,
      omrFileId: page.omr_file_id ?? '',
      originalMusicxml: page.original_musicxml ?? '',
      workingMusicxml: page.working_musicxml ?? '',
      deletedSourceIds: page.deleted_source_ids ?? [],
      recognitionCandidateSelections: page.recognition_candidate_selections ?? {},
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
