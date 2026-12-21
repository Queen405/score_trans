import { requireData } from '../../api/client'
import { historyApi } from '../../api/history'
import { recognitionApi } from '../../api/recognition'
import type { HistoryBatch } from '../../models/types'
import type { TaskPage } from '../../models/workspace'
import { notice } from '../../i18n/notice'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../../utils/historyEvents'
import { historyPagePatchFromPage } from '../../utils/historyPageState'
import { buildBatchPersistenceSnapshot } from '../../utils/historySavePayload'
import { previewWarning } from '../../utils/recognitionResults'
import { musicXmlBatchExpectation } from '../../utils/musicXmlBatch'
import type { TranscriptionContext } from './transcriptionContext'
import type { Transcription, convertTranscription } from './prepareTranscription'

type Conversion = NonNullable<Awaited<ReturnType<typeof convertTranscription>>>

function sameSource(current?: TaskPage, previous?: TaskPage): boolean {
  return !!current && !!previous
    && current.taskId === previous.taskId && current.sourceRotation === previous.sourceRotation
    && current.workingMusicxml === previous.workingMusicxml && current.musicxmlFileId === previous.musicxmlFileId
    && current.inputFileId === previous.inputFileId
}

function applyPages(
  ctx: TranscriptionContext, run: Transcription, change: Conversion, saved: HistoryBatch, draftChanged: boolean,
): void {
  const { store, log, readyOmrPages, clearOwnedLiveRecognitionPage } = ctx
  const { pages, ready } = run
  const { nextPages, convertedById, pending } = change
  for (const page of nextPages) {
    if (!convertedById.has(page.id)) continue
    const current = store.pages.find((entry) => entry.id === page.id)
    const previous = pages.find((entry) => entry.id === page.id)
    if (!sameSource(current, previous)) continue
    store.patchPageById(page.id, page)
    readyOmrPages.delete(page.id)
    clearOwnedLiveRecognitionPage(page.id)
    if (draftChanged) pending.add(page.id)
    const savedPage = saved.pages.find((entry) => entry.id === page.historyPageId)
    if (savedPage) notifyHistoryPagePatched(historyPagePatchFromPage(savedPage))
    for (const warning of page.errorMessage) log.addLog(warning, 'warn')
    if (ready.has(page.id)) log.addLog(notice('recognize.log.recognizeDone', { name: page.inputFileName }))
  }
}

function applySaved(ctx: TranscriptionContext, run: Transcription, change: Conversion, saved: HistoryBatch): void {
  const { store, maybeRenderCompletedBatchForPage, isClosed } = ctx
  const { batchId, pageId, isCurrent } = run
  const { nextText, pending, keepDraft } = change
  const draftChanged = !isCurrent()
  if (isClosed()) return
  applyPages(ctx, run, change, saved, draftChanged)
  if (!keepDraft && !draftChanged) {
    const reviewPages = store.autoReviewEnabled && ctx.settings.aiReviewEnabled
      ? [...run.ready.keys()].filter(id => change.convertedById.has(id) && !pending.has(id))
      : undefined
    store.setBatchJianpuText(nextText, false, batchId, reviewPages)
  }
  for (const id of pending) store.markBatchJianpuPagePending(id, batchId)
  store.setBatchRenderPageFileIds([], batchId)
  notifyHistoryUpdated()
  // 一批只提示一次。失败的预览不再用相同参数自动重试，用户仍可主动渲染。
  for (const { result } of run.ready.values()) {
    const warning = previewWarning(result.warnings)
    if (!warning) continue
    ctx.warnPreview(warning)
    if (!store.batchLayoutOverrideFor(batchId)) return
    break
  }
  void maybeRenderCompletedBatchForPage(pageId, saved)
}

export async function commitTranscription(ctx: TranscriptionContext, run: Transcription, change: Conversion): Promise<boolean> {
  const { batchId, historyBatchId, isCurrent } = run
  const { store, recognitionControl } = ctx
  const { nextPages, nextText, pending, inputs, options, taskIds, persisted } = change
  const snapshot = buildBatchPersistenceSnapshot({
    pages: nextPages,
    jianpuText: nextText,
    renderPageFileIds: [],
    renderPageOcrTexts: store.batchRenderPageOcrTextsFor(batchId),
    renderOutputStale: true,
    renderLayoutKey: '',
    renderLayoutOverride: store.batchLayoutOverrideFor(batchId),
    source: 'auto',
    pendingPageIds: pending,
    notationOptions: new Map(inputs.filter((page) => page.kind === 'musicxml')
      .map((page) => [page.page_id, page.options ?? options])),
  })
  if (snapshot.kind !== 'update') return true
  for (const id of taskIds) await recognitionControl(() => recognitionApi.phase(id, 'saving'))
  if (!isCurrent()) return false
  const saved = await requireData(historyApi.saveBatch(historyBatchId, {
    ...snapshot.request,
    expected: musicXmlBatchExpectation(persisted),
  }))
  applySaved(ctx, run, change, saved)
  return true
}
