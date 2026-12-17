import { notice, errorNotice } from '../i18n/notice'
import { useLogStore } from '../stores/log'
import { type ReadyMusicXmlPage } from '../utils/musicXmlBatch'
import { saveRecognitionPage } from './recognition/pageWrites'
import { requireData } from '../api/client'
import type { TaskPage } from '../models/workspace'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../utils/historyEvents'
import { historyPagePatchFromPage } from '../utils/historyPageState'
import { useMessage } from 'naive-ui'
import { present } from '../i18n'
import { type RecognitionTarget } from '../utils/recognitionResults'
interface RecognitionResultsOptions {
  readyOmrPages: Map<string, ReadyMusicXmlPage>
  clearBatchRenderPagesForPage: (pageId: string) => Promise<void>
  patchRecognitionPage: (pageId: string, patch: Partial<TaskPage>) => void
  clearOwnedLiveRecognitionPage: (pageId: string) => void
  finalizeReadyMusicXmlBatch: (pageId: string, retry?: boolean) => Promise<void>
}

/** 将本地识别失败写回原历史页，等待整批可用后再通知排版。 */
export function useRecognitionResults({
  readyOmrPages, clearBatchRenderPagesForPage, patchRecognitionPage,
  clearOwnedLiveRecognitionPage, finalizeReadyMusicXmlBatch,
}: RecognitionResultsOptions) {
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

  return { failTarget }
}
