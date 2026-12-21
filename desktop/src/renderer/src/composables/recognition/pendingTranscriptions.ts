import { historyApi } from '../../api/history'
import { requireData } from '../../api/client'
import { distinctMessages, type LocalizedMessage } from '../../i18n/notice'
import type { HistoryBatch, HistoryBatchSaveRequest, HistoryPage } from '../../models/types'
import type { TaskPage } from '../../models/workspace'
import { musicXmlBatchExpectation, type ReadyMusicXmlPage } from '../../utils/musicXmlBatch'
import { historyBatchIdForPages, returnedPipelineOcrText, sourceOverlayId } from '../../utils/recognitionResults'
import { splitJianpuAndOcr } from '../../utils/ocrText'
import { notifyHistoryPagePatched, notifyHistoryUpdated } from '../../utils/historyEvents'
import { historyPagePatchFromPage } from '../../utils/historyPageState'
import type { TranscriptionContext } from './transcriptionContext'

type Entry = { page: TaskPage; ready: ReadyMusicXmlPage }
type Versions = Map<number, string | null | undefined>
type SavedPage = HistoryBatchSaveRequest['pages'][number]

function unchanged(page: HistoryPage, entry: Entry, versions: Versions): boolean {
  return page.task_id === entry.ready.taskId && page.input_file_id === entry.page.inputFileId
    && page.source_rotation === entry.page.sourceRotation
    && versions.get(page.id) === page.working_musicxml_sha256
    && (!entry.page.workingMusicxml || entry.page.workingMusicxml === page.working_musicxml)
}

function storedPage(page: HistoryPage) {
  return {
    ...page,
    page_id: page.id,
    text_attachments: page.text_attachments ?? [],
    overlay_file_id: sourceOverlayId(page),
    source_map_file_id: page.source_map_file_id ?? '',
    text_hash: page.text_hash ?? '',
    text_anchors: page.text_anchors ?? [],
    omr_file_id: page.omr_file_id ?? '',
    deleted_source_ids: page.deleted_source_ids ?? [],
  }
}

function forRetry(page: HistoryPage, entry: Entry, detail: LocalizedMessage): SavedPage {
  const stored = storedPage(page)
  const result = entry.ready.result
  const split = splitJianpuAndOcr(result.jianpu_text)
  const xml = result.musicxml_text ?? ''
  const anchors = result.text_anchors ?? []
  return {
    ...stored,
    task_id: '',
    status: 'transcription_pending',
    error_message: distinctMessages([detail, ...(result.warnings ?? [])]),
    musicxml_file_id: result.musicxml_file_id,
    notation_options: result.notation_options,
    original_musicxml: xml,
    working_musicxml: xml,
    jianpu_text: split.jianpuText,
    text_hash: result.text_hash ?? '',
    text_anchors: anchors,
    text_anchor_baseline_text: split.jianpuText,
    text_anchor_baseline_anchors: anchors,
    text_attachments: result.text_attachments ?? [],
    ocr_text: returnedPipelineOcrText(result) || split.ocrText,
    svg_file_id: result.svg_file_id,
    overlay_file_id: sourceOverlayId(result),
    source_map_file_id: result.source_map_file_id ?? '',
    omr_file_id: result.omr_file_id ?? '',
    deleted_source_ids: [],
    recognition_candidate_selections: {},
  }
}

function acceptSaved(ctx: TranscriptionContext, batchId: string, saved: HistoryBatch,
  accepted: Set<number>, readyById: Map<number, Entry>): void {
  const { store, readyOmrPages, clearOwnedLiveRecognitionPage, syncStoreFromHistoryPage } = ctx
  for (const page of saved.pages) {
    if (!accepted.has(page.id)) continue
    const { page: original, ready } = readyById.get(page.id)!
    const local = store.pages.find((candidate) => candidate.id === original.id)
    if (local?.taskId === ready.taskId && local.sourceRotation === original.sourceRotation
        && local.workingMusicxml === original.workingMusicxml) {
      syncStoreFromHistoryPage(original.id, page)
      if (readyOmrPages.get(original.id) === ready) readyOmrPages.delete(original.id)
      clearOwnedLiveRecognitionPage(original.id)
    }
    notifyHistoryPagePatched(historyPagePatchFromPage(page))
  }
  store.setBatchRenderPageFileIds([], batchId)
  notifyHistoryUpdated()
}

export async function saveUntranscribedPages(
  ctx: TranscriptionContext, pageId: string, batchId: string, detail: LocalizedMessage,
): Promise<number> {
  const { batchPagesForPage, readyOmrPages, isClosed } = ctx
  const candidates = batchPagesForPage(pageId)
  const historyBatchId = historyBatchIdForPages(candidates)
  if (candidates[0]?.batchId !== batchId || historyBatchId === null) return 0
  const readyById = new Map(candidates.flatMap((page) => {
    const ready = readyOmrPages.get(page.id)
    return page.historyPageId !== null && ready && ready.taskId === page.taskId
      ? [[page.historyPageId, { page: { ...page }, ready }] as const] : []
  }))
  if (!readyById.size || isClosed()) return 0
  return savePending(ctx, batchId, historyBatchId, readyById, detail)
}

async function savePending(ctx: TranscriptionContext, batchId: string, historyBatchId: number,
  readyById: Map<number, Entry>, detail: LocalizedMessage): Promise<number> {
  let originalVersions: Versions | undefined
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const persisted = await requireData(historyApi.get(historyBatchId))
    if (ctx.isClosed()) return 0
    const versions = (originalVersions ??= new Map(
      persisted.pages.map((page) => [page.id, page.working_musicxml_sha256]),
    ))
    const accepted = new Set<number>()
    const pages: HistoryBatchSaveRequest['pages'] = persisted.pages.map((page) => {
      const entry = readyById.get(page.id)
      if (!entry || !unchanged(page, entry, versions)) return storedPage(page)
      accepted.add(page.id)
      return forRetry(page, entry, detail)
    })
    if (!accepted.size) return 0
    const response = await historyApi.saveBatch(historyBatchId, {
      source: 'auto',
      expected: musicXmlBatchExpectation(persisted),
      jianpu_text: persisted.jianpu_text ?? '',
      pages,
      render_page_file_ids: [],
      render_page_ocr_texts: persisted.render_page_ocr_texts ?? [],
      render_output_stale: true,
      render_layout_key: '',
      render_layout_override: persisted.render_layout_override,
    })
    if (response.error?.code === 'history_write_conflict' && attempt === 0) continue
    if (response.error) throw response.error
    const saved = response.data
    if (ctx.isClosed()) return accepted.size
    acceptSaved(ctx, batchId, saved, accepted, readyById)
    return accepted.size
  }
  return 0
}
