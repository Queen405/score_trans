import type { HistoryBatch, HistoryCreateRequest } from '../../models/types'
import { buildBatchPersistenceSnapshot } from '../../utils/historySavePayload'
import { readMeasureJournal, sameRenderFiles } from '../../utils/measureEdits'
import type { BatchSaveOverrides, WorkspacePersistenceStore } from './contracts'

function sameLayout(saved: HistoryBatch, request: HistoryCreateRequest): boolean {
  const current = saved.render_layout_override
  const expected = request.render_layout_override
  if (!current || !expected) return !current && !expected
  return Object.entries(expected).every(([key, value]) => current[key as keyof typeof current] === value)
}

function sameOcr(saved: HistoryBatch, request: HistoryCreateRequest): boolean {
  const current = saved.render_page_ocr_texts ?? []
  const expected = request.render_page_ocr_texts ?? []
  return current.length === expected.length && expected.every(({ page_index, ocr_text }, i) =>
    current[i]?.page_index === page_index && current[i]?.ocr_text === ocr_text,
  )
}

export function matchesManualBatchCreate(saved: HistoryBatch, request: HistoryCreateRequest): boolean {
  return saved.jianpu_text === request.jianpu_text
    && sameRenderFiles(saved.render_page_file_ids ?? [], request.render_page_file_ids ?? [])
    && saved.render_output_stale === request.render_output_stale
    && (saved.render_layout_key ?? '') === (request.render_layout_key ?? '')
    && sameLayout(saved, request)
    && sameOcr(saved, request)
}

function renderOptions(store: WorkspacePersistenceStore, batchId: string, overrides: BatchSaveOverrides) {
  const batch = store.batchStates[batchId]
  return {
    renderPageFileIds: overrides.renderPageFileIds ?? batch?.renderFileIds ?? [],
    renderPageOcrTexts: overrides.renderPageOcrTexts ?? store.batchRenderPageOcrTextsFor(batchId),
    renderOutputStale: overrides.renderOutputStale ?? batch?.renderStale ?? true,
    renderLayoutKey: overrides.renderLayoutKey ?? batch?.layoutKey ?? '',
    renderLayoutOverride: overrides.renderLayoutOverride === undefined ? batch?.layoutOverride ?? null : overrides.renderLayoutOverride,
  }
}

export function captureBatch(
  store: WorkspacePersistenceStore, batchId: string, source: 'save' | 'reset', overrides: BatchSaveOverrides,
) {
  // 仅保留本次提交时的字段，后续原地编辑不能同步改写用于比较的快照。
  const localPages = store.pages.filter(page => page.batchId === batchId).map(page => ({ ...page }))
  const pages = overrides.pages ?? localPages
  const captured = store.captureBatchChangeRevision(batchId)
  const previousRenderFiles = store.batchStates[batchId]?.renderFileIds
  const pending = store.batchJianpuPendingPageIdsFor?.(batchId)
  const snapshot = buildBatchPersistenceSnapshot({
    pages, source,
    jianpuText: overrides.jianpuText ?? store.batchJianpuTextFor(batchId),
    ...renderOptions(store, batchId, overrides),
    pendingPageIds: pending ? new Set(pending) : undefined,
  })
  const pendingJournal = snapshot.kind === 'update'
    ? readMeasureJournal(snapshot.historyBatchId, snapshot.request.render_page_file_ids ?? [], snapshot.request.jianpu_text ?? '')
    : null
  return { batchId, localPages, captured, previousRenderFiles, snapshot, pendingJournal, manual: pages[0]?.manualJianpu === true }
}

export type CapturedBatch = ReturnType<typeof captureBatch>
