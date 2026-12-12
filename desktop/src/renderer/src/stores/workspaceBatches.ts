import { computed, ref, type Ref } from 'vue'
import type { TaskPage, WorkspaceBatch } from '../models/workspace'
import type { RenderPageOcrText } from '../models/types'
import { cloneJianpuLayoutConfig, type JianpuLayoutConfig } from '../utils/jianpuLayout'
import { removeJianpuPageSection } from '../utils/jianpuPageSections'
import {
  acknowledgeRevision,
  captureEditedRevision,
  createRevisionState,
  hasUnsavedChangeKind,
  hasUnsavedChanges as revisionHasUnsavedChanges,
  markEdited,
  type BatchRevisionState,
  type ChangeRevision,
  type UserChangeKind,
} from '../utils/unsavedChangeState'

/**
 * 批次持有正文、渲染产物和各类编辑的修订号。读操作不隐式创建批次，
 * 切页和恢复由工作区统一协调，保存回执只能确认已经提交的修订。
 */
export function useWorkspaceBatches(
  pages: Ref<TaskPage[]>, currentBatchId: Ref<string | null>,
  jianpuText: Readonly<Ref<string>>, jianpuDirty: Readonly<Ref<boolean>>,
  patchCurrentPage: (patch: Partial<TaskPage>) => void,
) {
  const batchStates = ref<Record<string, WorkspaceBatch>>({})
  /** 只有写入时才分配批次状态，释放时一次删除全部关联内容。 */
  function batchFor(id: string): WorkspaceBatch {
    if (!batchStates.value[id]) batchStates.value[id] = {}
    return batchStates.value[id]!
  }


  const currentBatchRenderPageFileIds = computed(() => {
    const batchId = currentBatchId.value
    if (!batchId) return []
    return batchStates.value[batchId]?.renderFileIds ?? []
  })
  const currentBatchJianpuText = computed(() => {
    const batchId = currentBatchId.value
    if (!batchId) return jianpuText.value
    return batchStates.value[batchId]?.text ?? ''
  })
  const currentBatchJianpuDirty = computed(() => {
    const batchId = currentBatchId.value
    if (!batchId) return jianpuDirty.value
    return batchStates.value[batchId]?.textDirty ?? false
  })
  const currentBatchJianpuPendingPageIds = computed(() => {
    const batchId = currentBatchId.value
    if (!batchId) return []
    return batchStates.value[batchId]?.pendingPageIds ?? []
  })
  const currentBatchRenderOutputStale = computed(() => {
    const batchId = currentBatchId.value
    if (!batchId) return false
    return isBatchRenderPageOcrDirty(batchId)
  })
  const currentBatchRenderLayoutKey = computed(() => {
    const batchId = currentBatchId.value
    return batchId ? (batchStates.value[batchId]?.layoutKey ?? '') : ''
  })
  const currentBatchLayoutOverride = computed(() => {
    const batchId = currentBatchId.value
    return batchId ? (batchStates.value[batchId]?.layoutOverride ?? null) : null
  })
  const currentBatchRenderPageOcrDirty = currentBatchRenderOutputStale
  const currentBatchHasUnsavedChanges = computed(() => {
    const batchId = currentBatchId.value
    return batchId ? isBatchUnsaved(batchId) : jianpuDirty.value
  })
  const currentBatchOcrUserEdited = computed(() => {
    const batchId = currentBatchId.value
    return batchId ? isBatchChangeKindUnsaved(batchId, 'ocr') : false
  })
  const currentBatchAttachmentUserEdited = computed(() => {
    const batchId = currentBatchId.value
    return batchId ? isBatchChangeKindUnsaved(batchId, 'attachments') : false
  })
  const hasUnsavedChanges = computed(() => {
    if (!currentBatchId.value && jianpuDirty.value) return true
    // 只统计仍存在于 pages 的 batchId：已被 loadBatch/replacePage 整页替换掉的
    // 旧 batchId 是孤儿脏条目，无法保存也不应阻断关闭。
    const live = new Set(
      pages.value.map((p) => p.batchId).filter((id): id is string => Boolean(id)),
    )
    return Object.entries(batchStates.value).some(
      ([id, batch]) => live.has(id) && !!batch.revisions && revisionHasUnsavedChanges(batch.revisions),
    )
  })
  const hasPersistableUnsavedChanges = computed(() => {
    const live = new Set(
      pages.value.map((p) => p.batchId).filter((id): id is string => Boolean(id)),
    )
    return Object.entries(batchStates.value).some(
      ([id, batch]) => (
        live.has(id)
        && !batch.unpersistable
        && !!batch.revisions && revisionHasUnsavedChanges(batch.revisions)
      ),
    )
  })


  function setJianpu(text: string, dirty = false) {
    patchCurrentPage({ jianpuText: text, jianpuDirty: dirty })
  }


  function markJianpuClean() {
    patchCurrentPage({ jianpuDirty: false })
  }

  function setBatchRenderPageFileIds(
    fileIds: string[],
    batchId = currentBatchId.value,
    layoutKey?: string,
  ): void {
    if (!batchId) return
    batchFor(batchId).renderFileIds = [...fileIds]
    if (!fileIds.length) {
      batchFor(batchId).renderStale = true
      delete batchFor(batchId).layoutKey
    } else if (layoutKey !== undefined) {
      batchFor(batchId).layoutKey = layoutKey
    }
  }

  function reindexBatchPageMap<T>(
    entries: Record<number, T>,
    removedPageIndex: number,
  ): Record<number, T> {
    const next: Record<number, T> = {}
    for (const [key, value] of Object.entries(entries)) {
      const pageIndex = Number(key)
      if (!Number.isInteger(pageIndex) || pageIndex < 0 || pageIndex === removedPageIndex) continue
      next[pageIndex > removedPageIndex ? pageIndex - 1 : pageIndex] = value
    }
    return next
  }

  function clearBatchState(batchId: string): void {
    delete batchStates.value[batchId]
  }


  function removeBatchPageState(
    batchId: string,
    removedPageIndex: number,
    removedPageId: string,
    batchHasPages: boolean,
  ): void {
    if (!batchHasPages) {
      clearBatchState(batchId)
      return
    }

    const batchText = batchStates.value[batchId]?.text ?? ''
    if (batchText) {
      setBatchJianpuText(
        removeJianpuPageSection(batchText, removedPageIndex),
        true,
        batchId,
      )
    }
    const renderPageIds = batchStates.value[batchId]?.renderFileIds
    if (renderPageIds) {
      batchFor(batchId).renderFileIds = renderPageIds.filter((_, index) => index !== removedPageIndex)
    }
    batchFor(batchId).ocrTexts = reindexBatchPageMap(
        batchStates.value[batchId]?.ocrTexts ?? {},
        removedPageIndex,
      )
    batchFor(batchId).ocrDirty = reindexBatchPageMap(
        batchStates.value[batchId]?.ocrDirty ?? {},
        removedPageIndex,
      )
    batchFor(batchId).pendingPageIds = (batchStates.value[batchId]?.pendingPageIds ?? [])
        .filter((pageId) => pageId !== removedPageId)
  }

  function setBatchRenderPageOcrText(
    pageIndex: number,
    text: string,
    dirty = true,
    batchId = currentBatchId.value,
  ): void {
    if (!batchId || pageIndex < 0) return
    batchFor(batchId).ocrTexts = {
        ...(batchStates.value[batchId]?.ocrTexts ?? {}),
        [pageIndex]: text,
      }
    batchFor(batchId).ocrDirty = {
        ...(batchStates.value[batchId]?.ocrDirty ?? {}),
        [pageIndex]: dirty,
      }
    if (dirty) {
      markBatchUserEdited('ocr', batchId)
      batchFor(batchId).renderStale = true
    }
  }

  function setBatchRenderPageOcrTexts(
    items: RenderPageOcrText[],
    stale = false,
    batchId = currentBatchId.value,
  ): void {
    if (!batchId) return
    const textMap: Record<number, string> = {}
    const dirtyMap: Record<number, boolean> = {}
    for (const item of items) {
      if (item.page_index < 0) continue
      textMap[item.page_index] = item.ocr_text
      dirtyMap[item.page_index] = stale
    }
    batchFor(batchId).ocrTexts = textMap
    batchFor(batchId).ocrDirty = dirtyMap
    batchFor(batchId).renderStale = stale
  }

  function batchRenderPageOcrTextFor(batchId: string, pageIndex: number): string {
    return batchStates.value[batchId]?.ocrTexts?.[pageIndex] ?? ''
  }

  function currentBatchRenderPageOcrText(pageIndex: number): string {
    const batchId = currentBatchId.value
    if (!batchId) return ''
    return batchRenderPageOcrTextFor(batchId, pageIndex)
  }

  function batchRenderPageOcrTextsFor(batchId: string): RenderPageOcrText[] {
    const entries = batchStates.value[batchId]?.ocrTexts ?? {}
    return Object.entries(entries)
      .map(([pageIndex, text]) => ({
        page_index: Number(pageIndex),
        ocr_text: text,
      }))
      .filter((item) => Number.isFinite(item.page_index) && item.page_index >= 0)
      .sort((a, b) => a.page_index - b.page_index)
  }

  function currentBatchRenderPageOcrTextEntries(): RenderPageOcrText[] {
    const batchId = currentBatchId.value
    if (!batchId) return []
    return batchRenderPageOcrTextsFor(batchId)
  }

  function isBatchRenderPageOcrDirty(batchId: string): boolean {
    return batchStates.value[batchId]?.renderStale === true
      || Object.values(batchStates.value[batchId]?.ocrDirty ?? {}).some(Boolean)
  }

  function setBatchRenderOutputStale(stale: boolean, batchId = currentBatchId.value): void {
    if (!batchId) return
    batchFor(batchId).renderStale = stale
  }

  function markBatchRenderPageOcrClean(batchId = currentBatchId.value): void {
    if (!batchId) return
    const entries = batchStates.value[batchId]?.ocrTexts ?? {}
    const cleanMap = Object.fromEntries(
      Object.keys(entries).map((pageIndex) => [pageIndex, false]),
    ) as Record<number, boolean>
    batchFor(batchId).ocrDirty = cleanMap
    batchFor(batchId).renderStale = false
  }

  function setBatchJianpuText(
    text: string,
    dirty = true,
    batchId = currentBatchId.value,
  ): void {
    if (!batchId) {
      setJianpu(text, dirty)
      return
    }
    batchFor(batchId).text = text
    batchFor(batchId).textDirty = dirty
    if (dirty) markBatchUserEdited('jianpu', batchId)
    if (!dirty) {
      batchFor(batchId).pendingPageIds = []
    }
  }

  function markBatchJianpuClean(batchId = currentBatchId.value): void {
    if (!batchId) {
      markJianpuClean()
      return
    }
    batchFor(batchId).textDirty = false
    acknowledgeBatchChanges(captureBatchChangeRevision(batchId), ['jianpu'], batchId)
  }

  function batchRevisionStateFor(batchId: string): BatchRevisionState {
    return batchStates.value[batchId]?.revisions ?? createRevisionState()
  }

  function markBatchUserEdited(
    kind: UserChangeKind,
    batchId = currentBatchId.value,
  ): void {
    if (!batchId) {
      if (kind === 'jianpu') patchCurrentPage({ jianpuDirty: true })
      return
    }
    batchFor(batchId).revisions = markEdited(batchRevisionStateFor(batchId), kind)
  }

  function markBatchAttachmentUserEdited(batchId = currentBatchId.value): void {
    markBatchUserEdited('attachments', batchId)
  }

  function batchLayoutOverrideFor(batchId: string): JianpuLayoutConfig | null {
    return batchStates.value[batchId]?.layoutOverride ?? null
  }

  function setBatchLayoutOverride(
    layout: JianpuLayoutConfig | null,
    batchId = currentBatchId.value,
    userEdited = true,
  ): void {
    if (!batchId) return
    batchFor(batchId).layoutOverride = layout ? cloneJianpuLayoutConfig(layout) : null
    if (userEdited) markBatchUserEdited('layout', batchId)
  }

  function markBatchUnpersistable(batchId = currentBatchId.value): void {
    if (!batchId) return
    batchFor(batchId).unpersistable = true
  }

  function markHistoryBatchDeleted(historyBatchId: number): void {
    const localBatchIds = new Set(
      pages.value
        .filter((page) => page.historyBatchId === historyBatchId)
        .map((page) => page.batchId)
        .filter((batchId): batchId is string => Boolean(batchId)),
    )
    for (const batchId of localBatchIds) markBatchUnpersistable(batchId)
  }

  function markAllHistoryBatchesDeleted(): void {
    const localBatchIds = new Set(
      pages.value
        .filter((page) => page.historyBatchId !== null)
        .map((page) => page.batchId)
        .filter((batchId): batchId is string => Boolean(batchId)),
    )
    for (const batchId of localBatchIds) markBatchUnpersistable(batchId)
  }

  function captureBatchChangeRevision(
    batchId = currentBatchId.value,
  ): ChangeRevision {
    return captureEditedRevision(
      batchId ? batchRevisionStateFor(batchId) : createRevisionState(),
    )
  }

  /** 保存期间产生的新编辑不属于本次确认范围。 */
  function acknowledgeBatchChanges(
    captured: ChangeRevision,
    kinds?: readonly UserChangeKind[],
    batchId = currentBatchId.value,
  ): void {
    if (!batchId) {
      if (!kinds || kinds.includes('jianpu')) markJianpuClean()
      return
    }
    const next = acknowledgeRevision(batchRevisionStateFor(batchId), captured, kinds)
    batchFor(batchId).revisions = next
    if (!hasUnsavedChangeKind(next, 'jianpu')) {
      batchFor(batchId).textDirty = false
      pages.value = pages.value.map((page) =>
        page.batchId === batchId ? { ...page, jianpuDirty: false } : page,
      )
    }
  }

  function isBatchUnsaved(batchId: string): boolean {
    return revisionHasUnsavedChanges(batchRevisionStateFor(batchId))
  }

  function isBatchChangeKindUnsaved(
    batchId: string,
    kind: UserChangeKind,
  ): boolean {
    return hasUnsavedChangeKind(batchRevisionStateFor(batchId), kind)
  }

  function batchJianpuTextFor(batchId: string): string {
    return batchStates.value[batchId]?.text ?? ''
  }

  function isBatchJianpuDirty(batchId: string): boolean {
    return batchStates.value[batchId]?.textDirty ?? false
  }

  function batchJianpuPendingPageIdsFor(batchId: string): string[] {
    return batchStates.value[batchId]?.pendingPageIds ?? []
  }

  function markBatchJianpuPagePending(pageId: string, batchId = currentBatchId.value): void {
    if (!batchId || !pageId) return
    const pending = batchStates.value[batchId]?.pendingPageIds ?? []
    if (pending.includes(pageId)) return
    batchFor(batchId).pendingPageIds = [...pending, pageId]
  }

  function clearBatchJianpuPendingPages(batchId = currentBatchId.value): void {
    if (!batchId) return
    batchFor(batchId).pendingPageIds = []
  }

  return {
    batchFor, clearBatchState, removeBatchPageState,
    publicState: {
      batchStates,
      currentBatchRenderPageFileIds,
      currentBatchRenderOutputStale,
      currentBatchRenderLayoutKey,
      currentBatchLayoutOverride,
      currentBatchRenderPageOcrDirty,
      currentBatchHasUnsavedChanges,
      currentBatchOcrUserEdited,
      currentBatchAttachmentUserEdited,
      hasUnsavedChanges,
      hasPersistableUnsavedChanges,
      currentBatchJianpuText,
      currentBatchJianpuDirty,
      currentBatchJianpuPendingPageIds,
      setBatchRenderPageFileIds,
      setBatchRenderPageOcrText,
      setBatchRenderPageOcrTexts,
      currentBatchRenderPageOcrText,
      batchRenderPageOcrTextsFor,
      currentBatchRenderPageOcrTextEntries,
      isBatchRenderPageOcrDirty,
      markBatchRenderPageOcrClean,
      setBatchRenderOutputStale,
      setBatchJianpuText,
      markBatchJianpuClean,
      markBatchAttachmentUserEdited,
      batchLayoutOverrideFor,
      setBatchLayoutOverride,
      markBatchUnpersistable,
      markHistoryBatchDeleted,
      markAllHistoryBatchesDeleted,
      captureBatchChangeRevision,
      acknowledgeBatchChanges,
      isBatchUnsaved,
      isBatchChangeKindUnsaved,
      batchJianpuTextFor,
      isBatchJianpuDirty,
      batchJianpuPendingPageIdsFor,
      markBatchJianpuPagePending,
      clearBatchJianpuPendingPages,
    },
  }
}
