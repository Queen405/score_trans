import type { HistoryBatch, HistoryBatchRenderStateResponse } from '../../models/types'
import type { ChangeRevision, UserChangeKind } from '../../utils/unsavedChangeState'
import type { JianpuLayoutConfig } from '../../utils/jianpuLayout'
import type { TaskPage } from '../../models/workspace'
import type { RenderStateSnapshot, WorkspacePersistenceClient, WorkspacePersistenceStore } from './contracts'

function historyBatchIdForPages(pages: TaskPage[]): number | null {
  const ids = new Set(
    pages
      .map((page) => page.historyBatchId)
      .filter((id): id is number => id !== null),
  )
  return ids.size === 1 && pages.every((page) => page.historyBatchId !== null)
    ? [...ids][0]!
    : null
}

/** 修订号保护正文和 OCR，文件引用还可检测无文本变化的重渲染。 */
export function matchesRenderSnapshot(
  store: WorkspacePersistenceStore, batchId: string, captured: ChangeRevision, files: string[] | undefined,
): boolean {
  const current = store.captureBatchChangeRevision(batchId)
  return store.batchStates[batchId]?.renderFileIds === files
    && (Object.keys(captured) as UserChangeKind[]).every(kind => captured[kind] === current[kind])
}

export function applyRenderState(
  store: WorkspacePersistenceStore,
  batchId: string,
  saved: HistoryBatch | HistoryBatchRenderStateResponse,
): void {
  store.setBatchRenderPageFileIds(saved.render_page_file_ids ?? [], batchId, saved.render_layout_key ?? '')
  store.setBatchRenderPageOcrTexts(saved.render_page_ocr_texts ?? [], saved.render_output_stale ?? true, batchId)
  store.setBatchLayoutOverride((saved.render_layout_override ?? null) as JianpuLayoutConfig | null, batchId, false)
}

export async function persistRenderState(
  client: WorkspacePersistenceClient,
  store: WorkspacePersistenceStore,
  batchId: string,
  state: RenderStateSnapshot,
): Promise<HistoryBatchRenderStateResponse | null> {
  const pages = store.pages.filter((page) => page.batchId === batchId)
  const historyBatchId = historyBatchIdForPages(pages)
  if (!historyBatchId) return null
  const captured = store.captureBatchChangeRevision(batchId)
  const previousRenderFiles = store.batchStates[batchId]?.renderFileIds
  const result = await client.updateRenderState(historyBatchId, {
    ...(state.expectedRenderStateRevision
      ? { expected_render_state_revision: state.expectedRenderStateRevision }
      : {}),
    render_page_file_ids: state.renderPageFileIds,
    render_page_ocr_texts: state.renderPageOcrTexts,
    render_output_stale: state.renderOutputStale,
    render_layout_key: state.renderPageFileIds.length ? state.renderLayoutKey : '',
    render_layout_override: state.renderLayoutOverride
      ? { ...state.renderLayoutOverride }
      : null,
  })
  if (result.error) throw result.error
  if (matchesRenderSnapshot(store, batchId, captured, previousRenderFiles)) {
    applyRenderState(store, batchId, result.data)
  }
  store.acknowledgeBatchChanges(captured, ['ocr', 'layout'], batchId)
  return result.data
}
