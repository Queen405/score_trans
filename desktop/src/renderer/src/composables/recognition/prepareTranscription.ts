import type { TaskPage } from '../../models/workspace'
import type { HistoryBatch, MusicXmlBatchConvertResponse } from '../../models/types'
import { ApiError, requireData } from '../../api/client'
import { historyApi } from '../../api/history'
import { convertApi } from '../../api/convert'
import { recognitionApi } from '../../api/recognition'
import { type ReadyMusicXmlPage, planMusicXmlBatch, readyMusicXmlBatch, sameMusicXmlBatchSources } from '../../utils/musicXmlBatch'
import { historyBatchIdForPages } from '../../utils/recognitionResults'
import { composeJianpuPageText, restoreJianpuPageText } from '../../utils/jianpuPageSections'
import { transcribePage } from './transcriptionPage'
import type { TranscriptionContext } from './transcriptionContext'

function readyPages(ctx: TranscriptionContext, pages: TaskPage[], retry: boolean) {
  const { readyOmrPages } = ctx
  const hasRetryPages = pages.some((page) => page.status === 'transcription_pending')
  const canRetry = retry && hasRetryPages && pages.every((page) => page.status !== 'processing' && page.status !== 'pending')
  const ready = readyMusicXmlBatch(pages, readyOmrPages) ?? (canRetry ? new Map<string, ReadyMusicXmlPage>() : null)
  return { ready, hasRetryPages }
}

/** 每次重试重新捕获页身份、正文和修订号，旧任务不能覆盖后续编辑。 */
export function captureTranscription(ctx: TranscriptionContext, pageId: string, batchId: string, retry: boolean) {
  const { store, isClosed, batchPagesForPage } = ctx
  const pages = batchPagesForPage(pageId).map(page => ({ ...page }))
  const { ready, hasRetryPages } = readyPages(ctx, pages, retry)
  if (!ready || isClosed()) return null
  const historyBatchId = historyBatchIdForPages(pages)
  if (historyBatchId === null || pages[0]?.batchId !== batchId) return null
  const batchText = store.batchJianpuTextFor(batchId)
  const revision = JSON.stringify(store.captureBatchChangeRevision(batchId))
  const isCurrent = () => !isClosed()
    && store.batchJianpuTextFor(batchId) === batchText
    && JSON.stringify(store.captureBatchChangeRevision(batchId)) === revision
    && sameMusicXmlBatchSources(pages, batchPagesForPage(pageId))
  return { pageId, batchId, historyBatchId, pages, ready, hasRetryPages, batchText, isCurrent }
}

export type Transcription = NonNullable<ReturnType<typeof captureTranscription>>

function checkSources(persisted: HistoryBatch, pages: TaskPage[]): void {
  if (persisted.pages.length !== pages.length || persisted.pages.some(
    (page, index) => page.id !== pages[index]?.historyPageId || page.task_id !== pages[index]?.taskId,
  )) {
    throw new ApiError({ key: 'recognize.error.batchChanged' })
  }
  const sourceChanged = persisted.pages.some((savedPage, index) => {
    const local = pages[index]!
    return local.musicxmlFileId !== (savedPage.musicxml_file_id ?? '')
      || (!!local.workingMusicxml && local.workingMusicxml !== savedPage.working_musicxml)
  })
  if (sourceChanged) {
    throw new ApiError({ key: 'recognize.error.batchChanged' }, 'validation', undefined, 'history_write_conflict')
  }
}

function savedBatchText(batch: HistoryBatch, pages: TaskPage[], retry: boolean): string {
  const text = batch.jianpu_text ?? ''
  return retry || batch.pending_jianpu_page_ids?.length ? text : restoreJianpuPageText(text, pages)
}

function prepare(ctx: TranscriptionContext, run: Transcription, persisted: HistoryBatch) {
  const { store } = ctx
  const { batchId, pages, hasRetryPages, batchText, ready } = run
  checkSources(persisted, pages)
  const keepDraft = store.isBatchJianpuDirty(batchId)
  const savedText = savedBatchText(persisted, pages, hasRetryPages)
  if (!keepDraft && savedText !== batchText) throw new ApiError({ key: 'recognize.error.batchChanged' })
  const hydrated = pages.map((page, index) => ({
    ...page,
    originalMusicxml: persisted.pages[index]?.original_musicxml ?? page.originalMusicxml,
    workingMusicxml: persisted.pages[index]?.working_musicxml ?? '',
  }))
  const savedOptions = new Map(hydrated.map((page, index) => [page.id, persisted.pages[index]?.notation_options]))
  const pending = new Set(store.batchJianpuPendingPageIdsFor(batchId))
  const savedPending = new Set(persisted.pending_jianpu_page_ids ?? [])
  for (const page of hydrated) {
    if (page.historyPageId !== null && savedPending.has(page.historyPageId)) pending.add(page.id)
  }
  const { inputs, activeBodies, retainedIds } = planMusicXmlBatch(hydrated, batchText, ready, savedOptions, pending)
  return { persisted, keepDraft, hydrated, inputs, activeBodies, retainedIds, pending }
}

type Plan = ReturnType<typeof prepare>

function stageRecognizedBody(plan: Plan, page: TaskPage, index: number): void {
  const { activeBodies, hydrated, keepDraft, pending, retainedIds } = plan
  const current = activeBodies[index]!.trim()
  // Only fresh OMR results and transcription retries replace a source page.
  // Other completed pages can be reconverted just to align parts across pages.
  const changed = hydrated[index]!.status !== 'completed' && current && current !== page.jianpuText.trim()
  if (keepDraft || retainedIds.has(page.id) || changed) {
    pending.add(page.id)
    page.svgFileId = ''
    page.svgFileIds = []
    return
  }
  activeBodies[index] = page.jianpuText
}

async function applyConversion(run: Transcription, plan: Plan, converted: MusicXmlBatchConvertResponse) {
  const { inputs, hydrated, keepDraft, activeBodies, retainedIds, persisted } = plan
  const firstScoreIndex = inputs.findIndex(page => page.kind !== 'gap')
  const convertedById = new Map(converted.pages.map((page) => [page.page_id, page]))
  if (convertedById.size !== inputs.filter((page) => page.kind === 'musicxml').length
      || inputs.some((page) => page.kind === 'musicxml' && !convertedById.has(page.page_id))) {
    throw new ApiError({ key: 'recognize.error.omrFormat' })
  }
  const nextPages = await Promise.all(hydrated.map((page, index) => {
    const doc = convertedById.get(page.id)
    if (!doc) return page
    return transcribePage(page, doc, run.ready.get(page.id)?.result,
      index === firstScoreIndex, keepDraft || retainedIds.has(page.id))
  }))
  for (const [index, page] of nextPages.entries()) {
    if (!convertedById.has(page.id)) continue
    stageRecognizedBody(plan, page, index)
  }
  const nextText = keepDraft ? persisted.jianpu_text ?? '' : composeJianpuPageText(
    nextPages.map((page, index) => ({ ...page, jianpuText: activeBodies[index] })),
  )
  return { nextPages, nextText, convertedById }
}

export async function convertTranscription(ctx: TranscriptionContext, run: Transcription) {
  const { ready, historyBatchId, isCurrent } = run
  const { settings, recognitionControl } = ctx
  const persisted = await requireData(historyApi.get(historyBatchId))
  if (!isCurrent()) return null
  const plan = prepare(ctx, run, persisted)
  const { inputs } = plan
  const taskIds = [...ready.values()].map(page => page.taskId)
  for (const id of taskIds) await recognitionControl(() => recognitionApi.phase(id, 'transcribing'))
  const options = ready.values().next().value?.result.notation_options ?? {
    target_key: settings.targetKey,
    accidental_mode: settings.accidentalMode,
    polyphony_mode: settings.polyphonyMode,
  }
  const converted = await requireData(convertApi.musicxmlBatchToJianpu({
    ...options,
    pages: inputs,
  }))
  if (!isCurrent()) return null
  const changes = await applyConversion(run, plan, converted)
  if (!isCurrent()) return null
  return { ...changes, inputs, options, taskIds, persisted, pending: plan.pending, keepDraft: plan.keepDraft }
}
