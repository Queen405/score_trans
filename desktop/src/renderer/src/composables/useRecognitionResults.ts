import { notice, errorNotice, distinctMessages, type LocalizedMessage } from '../i18n/notice'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { type ReadyMusicXmlPage } from '../utils/musicXmlBatch'
import { historyApi } from '../api/history'
import { saveRecognitionPage } from './recognition/pageWrites'
import { requireData, ApiError } from '../api/client'
import type { AiTranscribeResponse, AiTranscribedPage, HistoryBatch, HistoryPage } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { ensureRecognizedPageTempoHeader } from '../utils/jianpuPageSections'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../utils/historyEvents'
import { historyPagePatchFromPage } from '../utils/historyPageState'
import { recognitionApi } from '../api/recognition'
import { useMessage } from 'naive-ui'
import { t, present } from '../i18n'
import { type RecognitionTarget } from '../utils/recognitionResults'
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
    const msg = errorNotice(error)
    readyOmrPages.delete(target.pageId)
    if (historyPageId !== null) {
      try {
        const updated = await requireData(saveRecognitionPage(historyPageId, {
          task_id: '', status: 'failed', error_message: [msg],
        }))
        notifyHistoryPagePatched(historyPagePatchFromPage(updated))
        notifyHistoryUpdated()
      } catch (error: unknown) {
        log.addLog(notice('recognize.log.saveHistoryResultFailed', { detail: errorNotice(error) }), 'warn')
      }
    }
    await clearBatchRenderPagesForPage(target.pageId)
    patchRecognitionPage(target.pageId, {
      taskId: '', status: 'failed', progressPercent: 100,
      progressMessage: msg, errorMessage: [msg],
    })
    clearOwnedLiveRecognitionPage(target.pageId)
    void finalizeReadyMusicXmlBatch(target.pageId)
    const item = notice(prefix, { name: target.inputFileName, reason: msg })
    log.addError(item)
    message.error(present(item))
  }

  /** AI 只产生正文。重识别必须清空旧的乐谱引用，新建时额外写入源文件信息。 */
  async function persistAiPage(
    target: RecognitionTarget,
    historyPageId: number | null,
    text: string,
    warnings: LocalizedMessage[],
  ): Promise<HistoryPage | null> {
    const content = {
      task_id: '',
      musicxml_file_id: '',
      jianpu_text: text,
      ocr_text: '',
      svg_file_id: '',
      overlay_svg_file_id: '',
      overlay_file_id: '',
      source_map_file_id: '',
      text_hash: '',
      text_anchors: [],
      text_anchor_baseline_text: text,
      text_anchor_baseline_anchors: [],
      status: 'completed',
      error_message: warnings,
      omr_file_id: '',
      original_musicxml: '',
      working_musicxml: '',
      deleted_source_ids: [],
    }
    try {
      let page: HistoryPage | undefined
      if (historyPageId) {
        // 更新时保留用户的文字附件，清空上一轮识别候选。
        page = await requireData(saveRecognitionPage(historyPageId, {
          ...content, recognition_candidate_selections: {},
        }))
      } else {
        const created = await requireData(historyApi.create({
          pages: [{
            ...content, input_file_name: target.inputFileName, input_file_id: target.inputFileId,
            text_attachments: [],
          }],
        }))
        page = created.pages[0]
        if (page?.id) {
          store.patchPageById(target.pageId, {
            historyPageId: page.id,
            historyBatchId: created.id,
            ...(created.display_name ? { batchLabel: created.display_name } : {}),
          })
        }
      }
      if (page) {
        syncStoreFromHistoryPage(target.pageId, page)
        notifyHistoryPagePatched(historyPagePatchFromPage(page))
      }
      if (!historyPageId) notifyHistoryUpdated()
      return page ?? null
    } catch (error: unknown) {
      log.addLog(notice('recognize.log.saveHistoryResultFailed', { detail: errorNotice(error) }), 'warn')
      return null
    }
  }

  async function applyAiResult(
    target: RecognitionTarget,
    response: AiTranscribeResponse,
    historyPageId: number | null,
  ): Promise<void> {
    if (!response.pages.length) throw new ApiError({ key: 'recognize.error.aiNoPage' })
    const warnings = collectAiWarnings(response.pages, response.warnings)
    const taskId = store.pages.find(page => page.id === target.pageId)?.taskId
    const batchPageIndex = batchPagesForPage(target.pageId)
      .findIndex((page) => page.id === target.pageId)
    const mergedJianpuText = ensureRecognizedPageTempoHeader(
      response.merged_jianpu_text,
      batchPageIndex,
    )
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
      svgFileId: '',
      svgFileIds: [],
      taskId: '',
      status: 'completed',
      progressPercent: 100,
      progressMessage: { key: 'recognize.progress.aiDone' },
      errorMessage: warnings,
    })
    if (taskId) await recognitionApi.phase(taskId, 'saving')
    const savedPage = await persistAiPage(target, historyPageId, mergedJianpuText, warnings)
    await syncBatchJianpuTextForPage(target.pageId)
    if (taskId && !savedPage) await recognitionApi.phase(taskId, 'failed')
    if (savedPage) notifyHistoryUpdated()
    void finalizeReadyMusicXmlBatch(target.pageId)
    void maybeRenderCompletedBatchForPage(target.pageId)
    clearOwnedLiveRecognitionPage(target.pageId)
    log.addLog(notice('recognize.log.aiDone', { name: target.inputFileName }))
    if (warnings.length) {
      message.warning(warnings.slice(0, 3).map(present).join('; '))
    } else {
      message.success(t('recognize.message.aiDone', { name: target.inputFileName }))
    }
  }

  function collectAiWarnings(pages: AiTranscribedPage[], responseWarnings: LocalizedMessage[] | undefined): LocalizedMessage[] {
    return distinctMessages([
      ...(responseWarnings ?? []),
      ...pages.flatMap((page) => [...(page.validation_errors ?? []), ...(page.warnings ?? [])]),
    ])
  }

  return { failTarget, applyAiResult }
}
