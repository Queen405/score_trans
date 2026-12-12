import type { ApiResult } from '../../api/client'
import type {
  HistoryBatch,
  HistoryBatchRenderStateResponse,
  HistoryBatchRenderStateUpdateRequest,
  HistoryBatchSaveRequest,
  HistoryCreateRequest,
  RenderPageOcrText,
} from '../../models/types'
import type { JianpuLayoutConfig } from '../../utils/jianpuLayout'
import type { TaskPage, WorkspaceBatch } from '../../models/workspace'
import type { ChangeRevision, UserChangeKind } from '../../utils/unsavedChangeState'

export interface WorkspacePersistenceClient {
  saveBatch(id: number, request: HistoryBatchSaveRequest): Promise<ApiResult<HistoryBatch>>
  create(request: HistoryCreateRequest): Promise<ApiResult<HistoryBatch>>
  updateRenderState(
    id: number,
    request: HistoryBatchRenderStateUpdateRequest,
  ): Promise<ApiResult<HistoryBatchRenderStateResponse>>
}

export interface WorkspacePersistenceStore {
  pages: TaskPage[]
  currentBatchId: string | null
  hasUnsavedChanges: boolean
  batches: Array<{ id: string; pages: TaskPage[] }>
  batchStates: Record<string, WorkspaceBatch>
  batchJianpuTextFor(batchId: string): string
  batchJianpuPendingPageIdsFor?(batchId: string): string[]
  batchRenderPageOcrTextsFor(batchId: string): RenderPageOcrText[]
  captureBatchChangeRevision(batchId: string): ChangeRevision
  acknowledgeBatchChanges(
    captured: ChangeRevision,
    kinds: readonly UserChangeKind[] | undefined,
    batchId: string,
  ): void
  isBatchUnsaved(batchId: string): boolean
  patchPageById(pageId: string, patch: Partial<TaskPage>): boolean
  setBatchRenderPageFileIds(
    fileIds: string[],
    batchId: string,
    layoutKey?: string,
  ): void
  setBatchRenderPageOcrTexts(
    items: RenderPageOcrText[],
    stale: boolean,
    batchId: string,
  ): void
  setBatchLayoutOverride(
    layout: JianpuLayoutConfig | null,
    batchId: string,
    userEdited?: boolean,
  ): void
  markBatchUnpersistable(batchId: string): void
}

export interface RenderStateSnapshot {
  expectedRenderStateRevision?: string
  renderPageFileIds: string[]
  renderPageOcrTexts: RenderPageOcrText[]
  renderOutputStale: boolean
  renderLayoutKey: string
  renderLayoutOverride: JianpuLayoutConfig | null
}

export interface BatchSaveOverrides {
  pages?: TaskPage[]
  jianpuText?: string
  renderPageFileIds?: string[]
  renderPageOcrTexts?: RenderPageOcrText[]
  renderOutputStale?: boolean
  renderLayoutKey?: string
  renderLayoutOverride?: JianpuLayoutConfig | null
}

export interface SaveAllUnsavedBatchesOptions {
  mode?: 'strict' | 'discard'
  maxPasses?: number
}

export interface SaveAllUnsavedBatchesResult {
  savedBatchIds: string[]
  deferredDiscard: boolean
}
