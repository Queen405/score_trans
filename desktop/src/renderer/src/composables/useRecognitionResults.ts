import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { type ReadyMusicXmlPage } from '../utils/musicXmlBatch'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import type { AiTranscribeResponse, AiTranscribedPage, HistoryBatch, HistoryPage } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { ensureRecognizedPageTempoHeader } from '../utils/jianpuPageSections'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../utils/historyEvents'
import { historyPagePatchFromPage } from '../utils/historyPageState'
import { recognitionApi } from '../api/recognition'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import { type RecognitionTarget, type PageResult, errorMessage } from '../utils/recognitionResults'
interface RecognitionResultsOptions {
  readyOmrPages: Map<string, ReadyMusicXmlPage>
  clearBatchRenderPagesForPage: (pageId: string) => Promise<void>
  patchRecognitionPage: (pageId: string, patch: Partial<TaskPage>) => void
  clearOwnedLiveRecognitionPage: (pageId: string) => void
  finalizeReadyMusicXmlBatch: (pageId: string, retry?: boolean) => Promise<void>
  syncStoreFromHistoryPage: (pageId: string, page: HistoryPage) => void
  batchPagesForPage: (pageId: string) => TaskPage[]
  syncBatchJianpuTextForPage: (pageId: string) => Promise<void>
  maybeRenderCompletedBatchForPage: (pageId: string, savedBatch?: HistoryBatch) => Promise<void>
}


/** 将 AI 文本或识别失败写回原历史页，等待整批可用后再通知排版。 */
export function useRecognitionResults({
  readyOmrPages, clearBatchRenderPagesForPage, patchRecognitionPage,
  clearOwnedLiveRecognitionPage, finalizeReadyMusicXmlBatch, syncStoreFromHistoryPage,
  batchPagesForPage, syncBatchJianpuTextForPage, maybeRenderCompletedBatchForPage,
}: RecognitionResultsOptions) {
  const store = useWorkspaceStore()
  const log = useLogStore()
  const message = useMessage()

  async function failTarget(
    target: RecognitionTarget,
    historyPageId: number | null,
    error: unknown,
    prefix: string,
  ): Promise<void> {
    let msg = errorMessage(error)
    if (msg === 'Failed to fetch') {
      msg = t('recognize.error.backendDown')
    }
    readyOmrPages.delete(target.pageId)
    if (historyPageId !== null) {
      try {
        const updated = await requireData(historyApi.updatePage(historyPageId, {
          task_id: '', status: 'failed', error_message: msg,
        }))
        notifyHistoryPagePatched(historyPagePatchFromPage(updated))
        notifyHistoryUpdated()
      } catch (error: unknown) {
        log.addLog(t('recognize.log.saveHistoryResultFailed', { detail: errorMessage(error) }), 'warn')
      }
    }
    await clearBatchRenderPagesForPage(target.pageId)
    patchRecognitionPage(target.pageId, {
      taskId: '', status: 'failed', progressPercent: 100,
      progressMessage: msg, errorMessage: msg,
    })
    clearOwnedLiveRecognitionPage(target.pageId)
    void finalizeReadyMusicXmlBatch(target.pageId)
    log.addError(`${prefix}：${target.inputFileName}：${msg}`)
    message.error(`${target.inputFileName}：${msg}`)
  }

  async function persistPageResult(
    target: RecognitionTarget,
    result: PageResult,
    historyPageId: number | null,
  ): Promise<HistoryPage | null> {
    try {
      if (historyPageId) {
        const updated = await requireData(historyApi.updatePage(historyPageId, {
          task_id: '',
          musicxml_file_id: result.musicxml_file_id,
          jianpu_text: result.jianpu_text,
          ocr_text: result.ocr_text,
          svg_file_id: result.svg_file_id,
          overlay_svg_file_id: result.overlay_svg_file_id,
          overlay_file_id: result.overlay_file_id ?? '',
          source_map_file_id: result.source_map_file_id ?? '',
          text_hash: result.text_hash ?? '',
          text_anchors: result.text_anchors ?? [],
          text_anchor_baseline_text: result.text_anchor_baseline_text,
          text_anchor_baseline_anchors: result.text_anchor_baseline_anchors,
          text_attachments: result.text_attachments,
          status: result.status,
          error_message: result.error_message,
          omr_file_id: result.omr_file_id ?? '',
          original_musicxml: result.musicxml_text ?? '',
          working_musicxml: result.musicxml_text ?? '',
          deleted_source_ids: [],
          recognition_candidate_selections: {},
        }))
        syncStoreFromHistoryPage(target.pageId, updated)
        notifyHistoryPagePatched(historyPagePatchFromPage(updated))
        return updated
      } else {
        const created = await requireData(historyApi.create({
          pages: [{
            input_file_name: result.input_file_name,
            input_file_id: result.input_file_id,
            task_id: '',
            musicxml_file_id: result.musicxml_file_id,
            jianpu_text: result.jianpu_text,
            ocr_text: result.ocr_text,
            svg_file_id: result.svg_file_id,
            overlay_svg_file_id: result.overlay_svg_file_id,
            overlay_file_id: result.overlay_file_id ?? '',
            source_map_file_id: result.source_map_file_id ?? '',
            text_hash: result.text_hash ?? '',
            text_anchors: result.text_anchors ?? [],
            text_anchor_baseline_text: result.text_anchor_baseline_text,
            text_anchor_baseline_anchors: result.text_anchor_baseline_anchors,
            text_attachments: result.text_attachments ?? [],
            status: result.status,
            error_message: result.error_message,
            omr_file_id: result.omr_file_id ?? '',
            original_musicxml: result.musicxml_text ?? '',
            working_musicxml: result.musicxml_text ?? '',
            deleted_source_ids: [],
          }],
        }))
        const pageId = created.pages[0]?.id
        if (pageId) {
          store.patchPageById(target.pageId, {
            historyPageId: pageId,
            historyBatchId: created.id,
            ...(created.display_name ? { batchLabel: created.display_name } : {}),
          })
        }
        const createdPage = created.pages[0]
        if (createdPage) {
          syncStoreFromHistoryPage(target.pageId, createdPage)
          notifyHistoryPagePatched(historyPagePatchFromPage(createdPage))
        }
        notifyHistoryUpdated()
        return createdPage ?? null
      }
    } catch (error: unknown) {
      log.addLog(t('recognize.log.saveHistoryResultFailed', { detail: errorMessage(error) }), 'warn')
      return null
    }
  }

  async function applyAiResult(
    target: RecognitionTarget,
    response: AiTranscribeResponse,
    historyPageId: number | null,
    warnings: string[],
  ): Promise<void> {
      const taskId = store.pages.find(page => page.id === target.pageId)?.taskId
      const batchPageIndex = batchPagesForPage(target.pageId)
        .findIndex((page) => page.id === target.pageId)
      const mergedJianpuText = ensureRecognizedPageTempoHeader(
        response.merged_jianpu_text,
        batchPageIndex,
      )
      const svgFileId = ''
      const svgFileIds: string[] = []
      patchRecognitionPage(target.pageId, {
        inputFileName: target.inputFileName,
        inputFileId: target.inputFileId,
        originalFileName: target.inputFileName,
        originalFileId: target.inputFileId,
        musicxmlFileId: '',
        musicxmlText: '',
        jianpuText: mergedJianpuText,
        textAnchors: [],
        textAnchorBaselineText: mergedJianpuText,
        textAnchorBaselineAnchors: [],
        ocrText: '',
        jianpuDirty: false,
        svgFileId,
        svgFileIds,
        taskId: '',
        status: 'completed',
        progressPercent: 100,
        progressMessage: t('recognize.progress.aiDone'),
        errorMessage: warnings.join('; '),
      })
      const pageResult: PageResult = {
        input_file_name: target.inputFileName,
        input_file_id: target.inputFileId,
        musicxml_file_id: '',
        jianpu_text: mergedJianpuText,
        ocr_text: '',
        svg_file_id: svgFileId,
        overlay_svg_file_id: '',
        text_anchors: [],
        text_anchor_baseline_text: mergedJianpuText,
        text_anchor_baseline_anchors: [],
        status: 'completed',
        error_message: warnings.join('; '),
      }
      if (taskId) await recognitionApi.phase(taskId, 'saving')
      const savedPage = await persistPageResult(target, pageResult, historyPageId)
      await syncBatchJianpuTextForPage(target.pageId)
      if (taskId && !savedPage) await recognitionApi.phase(taskId, 'failed')
      if (savedPage) notifyHistoryUpdated()
      void finalizeReadyMusicXmlBatch(target.pageId)
      void maybeRenderCompletedBatchForPage(target.pageId)
      clearOwnedLiveRecognitionPage(target.pageId)
      if (warnings.length) {
        log.addLog(t('recognize.log.aiDone', { name: target.inputFileName }))
        message.warning(warnings.slice(0, 3).join('; '))
      } else {
        log.addLog(t('recognize.log.aiDone', { name: target.inputFileName }))
        message.success(t('recognize.message.aiDone', { name: target.inputFileName }))
      }
    }

  function collectAiWarnings(pages: AiTranscribedPage[], responseWarnings: string[] | undefined): string[] {
    return [
      ...(responseWarnings ?? []),
      ...pages.flatMap((page) => [...(page.validation_errors ?? []), ...(page.warnings ?? [])]),
    ]
  }

  return { failTarget, applyAiResult, collectAiWarnings }
}
