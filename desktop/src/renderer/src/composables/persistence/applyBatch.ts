import type { HistoryBatch, HistoryPage } from '../../models/types'
import type { TaskPage } from '../../models/workspace'
import { sameRenderFiles, saveMeasureJournal } from '../../utils/measureEdits'
import { matchesManualBatchCreate, type CapturedBatch } from './batchSnapshot'
import type { WorkspacePersistenceStore } from './contracts'
import { applyRenderState, matchesRenderSnapshot } from './renderState'

function confirmJournal(saved: HistoryBatch, { pendingJournal }: CapturedBatch): void {
  if (!saved.render_output_stale) {
    saveMeasureJournal(saved.id, null, 'saved')
  } else if (pendingJournal && pendingJournal.text === saved.jianpu_text
    && sameRenderFiles(pendingJournal.fileIds, saved.render_page_file_ids ?? [])) {
    saveMeasureJournal(saved.id, pendingJournal, 'saved')
  }
}

function manualFiles(page: HistoryPage): Partial<TaskPage> {
  return {
    inputFileName: page.input_file_name,
    musicxmlFileId: page.musicxml_file_id,
    originalMusicxml: page.original_musicxml ?? '',
    workingMusicxml: page.working_musicxml ?? '',
  }
}

function pagePatch(
  saved: HistoryBatch, page: HistoryPage, local: TaskPage, { snapshot, manual }: CapturedBatch,
): Partial<TaskPage> {
  const hasBaseline = page.text_anchor_baseline_text !== undefined
    && page.text_anchor_baseline_anchors !== undefined
  const label = snapshot.kind === 'create'
    ? saved.display_name ?? (manual ? page.input_file_name : null) : null
  return {
    ...(label ? { batchLabel: label } : {}),
    jianpuText: page.jianpu_text,
    ...(manual ? manualFiles(page) : {}),
    textAnchorBaselineText: hasBaseline ? page.text_anchor_baseline_text
      : local.textAnchorBaselineText || page.jianpu_text,
    textAnchorBaselineAnchors: hasBaseline ? page.text_anchor_baseline_anchors : local.textAnchorBaselineAnchors,
  }
}

function bindPages(
  store: WorkspacePersistenceStore, batch: CapturedBatch, saved: HistoryBatch,
  active: TaskPage[], acceptContent: boolean,
): void {
  const creating = batch.snapshot.kind === 'create'
  const byId = new Map(saved.pages.map(page => [page.id, page]))
  batch.localPages.forEach((page, i) => {
    const response = creating ? saved.pages[i] : page.historyPageId === null ? undefined : byId.get(page.historyPageId)
    if (!response) return
    const identity = { historyPageId: response.id, historyBatchId: saved.id }
    // 新建时即使用户继续编辑，也要绑定历史 ID，避免下次保存另建一份。
    if (!acceptContent || active[i]?.jianpuText !== page.jianpuText
      || active[i]?.musicxmlFileId !== page.musicxmlFileId) {
      if (creating) store.patchPageById(page.id, identity)
      return
    }
    store.patchPageById(page.id, { ...identity, ...pagePatch(saved, response, page, batch) })
  })
}

function sameSourcePages(localPages: TaskPage[], active: TaskPage[]): boolean {
  return active.length === localPages.length && active.every((page, i) =>
    page.id === localPages[i]?.id && page.historyPageId === localPages[i]?.historyPageId)
}

export function applySavedBatch(
  store: WorkspacePersistenceStore, batch: CapturedBatch, saved: HistoryBatch,
): 'done' | 'retry' {
  const { batchId, snapshot, captured, localPages, previousRenderFiles } = batch
  const active = store.pages.filter(page => page.batchId === batchId)
  const current = store.captureBatchChangeRevision(batchId)
  const samePages = sameSourcePages(localPages, active)
  const canApplyRender = samePages && matchesRenderSnapshot(store, batchId, captured, previousRenderFiles)
  if (canApplyRender) confirmJournal(saved, batch)
  bindPages(store, batch, saved, active,
    samePages && captured.jianpu === current.jianpu && captured.attachments === current.attachments)
  if (!samePages) return 'done'
  // 首次回执丢失时，先绑定服务端已有的 ID，再按当前内容更新一次。
  if (batch.manual && snapshot.kind === 'create' && !matchesManualBatchCreate(saved, snapshot.request)) {
    return 'retry'
  }
  if (canApplyRender) applyRenderState(store, batchId, saved)
  store.acknowledgeBatchChanges(captured, undefined, batchId)
  return 'done'
}
