import { useWorkspaceBatches } from './workspaceBatches'
import { createRevisionState } from '../utils/unsavedChangeState'
import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { t } from '../i18n'
import type {
  RenderPageOcrText,
} from '../models/types'
import {
  restoreJianpuPageText,
} from '../utils/jianpuPageSections'
import { getLiveRecognitionHistoryPageId } from '../utils/liveRecognitionState'
import {
  cloneJianpuLayoutConfig,
  type JianpuLayoutConfig,
} from '../utils/jianpuLayout'

import type { TaskPage, TaskPageInput } from '../models/workspace'
import { createPage, restorePage } from './workspacePages'

export const useWorkspaceStore = defineStore('workspace', () => {
  // ── State ──
  const isBusy = ref(false)
  const pages = ref<TaskPage[]>([])
  const currentPageIndex = ref(-1)
  const currentBatchId = ref<string | null>(null)
  const backgroundTaskCount = ref(0)
  // 尚未绑定源页的手写草稿也参与关闭确认，选择源页后由该页持有正文。
  const draft = ref({ jianpuText: '', jianpuDirty: false })
  const currentPage = computed(() => pages.value[currentPageIndex.value] ?? null)
  // 当前页只作投影。编辑、后台回执与历史恢复都写入 pages 中的同一个源页。
  const inputFileName = computed(() => currentPage.value?.inputFileName ?? '')
  const inputFileId = computed(() => currentPage.value?.inputFileId ?? '')
  const originalFileName = computed(() => currentPage.value?.originalFileName ?? '')
  const originalFileId = computed(() => currentPage.value?.originalFileId ?? '')
  const musicxmlFileId = computed(() => currentPage.value?.musicxmlFileId ?? '')
  const musicxmlText = computed(() => currentPage.value?.musicxmlText ?? '')
  const jianpuText = computed(() => currentPage.value?.jianpuText ?? draft.value.jianpuText)
  const ocrText = computed(() => currentPage.value?.ocrText ?? '')
  const jianpuDirty = computed(() => currentPage.value?.jianpuDirty ?? draft.value.jianpuDirty)
  const svgFileId = computed(() => currentPage.value?.svgFileId ?? '')
  const svgFileIds = computed(() => {
    const page = currentPage.value
    if (page?.svgFileIds.length) return page.svgFileIds
    return page?.svgFileId ? [page.svgFileId] : []
  })
  const overlayFileId = computed(() => currentPage.value?.overlayFileId ?? '')
  const sourceMapFileId = computed(() => currentPage.value?.sourceMapFileId ?? '')
  const textAnchors = computed(() => currentPage.value?.textAnchors ?? [])
  const textHash = computed(() => currentPage.value?.textHash ?? '')
  const omrFileId = computed(() => currentPage.value?.omrFileId ?? '')
  const originalMusicxml = computed(() => currentPage.value?.originalMusicxml ?? '')
  const workingMusicxml = computed(() => currentPage.value?.workingMusicxml ?? '')
  const historyPageId = computed(() => currentPage.value?.historyPageId ?? null)

  const batch = useWorkspaceBatches(pages, currentBatchId, jianpuText, jianpuDirty, patchCurrentPage)
  const { batchFor, clearBatchState, removeBatchPageState } = batch
  const {
    batchStates, setBatchRenderPageFileIds, setBatchRenderPageOcrTexts, setBatchJianpuText,
    isBatchUnsaved, batchJianpuPendingPageIdsFor, markBatchJianpuPagePending,
  } = batch.publicState

  // ── Batch computeds ──
  const batches = computed(() => {
    const map = new Map<string, { id: string; label: string; sealed: boolean; pages: TaskPage[] }>()
    for (const page of pages.value) {
      if (!page.batchId) continue
      let batch = map.get(page.batchId)
      if (!batch) {
        batch = { id: page.batchId, label: page.batchLabel, sealed: page.batchSealed, pages: [] }
        map.set(page.batchId, batch)
      }
      batch.pages.push(page)
    }
    return [...map.values()]
  })

  const currentBatchPages = computed(() =>
    currentBatchId.value
      ? pages.value.filter((p) => p.batchId === currentBatchId.value)
      : pages.value,
  )

  const currentBatchLabel = computed(() => {
    if (!currentBatchId.value) {
      return inputFileName.value || originalFileName.value || 'score'
    }
    const batch = batches.value.find((b) => b.id === currentBatchId.value)
    return batch?.label || inputFileName.value || originalFileName.value || 'score'
  })

  function toGlobalIndex(batchLocalIndex: number): number {
    const batchPages = currentBatchPages.value
    if (batchLocalIndex < 0 || batchLocalIndex >= batchPages.length) return -1
    return pages.value.indexOf(batchPages[batchLocalIndex])
  }

  function patchCurrentPage(patch: Partial<TaskPage>): void {
    const idx = currentPageIndex.value
    if (idx < 0 || idx >= pages.value.length) {
      if (patch.jianpuText !== undefined) draft.value.jianpuText = patch.jianpuText
      if (patch.jianpuDirty !== undefined) draft.value.jianpuDirty = patch.jianpuDirty
      return
    }
    pages.value[idx] = { ...pages.value[idx], ...patch }
  }

  function patchPageById(pageId: string, patch: Partial<TaskPage>): boolean {
    const idx = pages.value.findIndex((page) => page.id === pageId)
    if (idx < 0) return false
    pages.value[idx] = { ...pages.value[idx], ...patch }
    return true
  }

  function patchPageByHistoryPageId(historyId: number | null, patch: Partial<TaskPage>): boolean {
    if (!historyId) return false
    const idx = pages.value.findIndex((page) => page.historyPageId === historyId)
    if (idx < 0) return false
    pages.value[idx] = { ...pages.value[idx], ...patch }
    return true
  }

  function addInputPage(
    name: string,
    fileId: string,
    source: Partial<Pick<TaskPage, 'sourceDocumentFileId' | 'sourceDocumentName' | 'sourcePageIndex' | 'sourceRotation'>> = {},
  ): number {
    // Find current draft batch (unsealed) or create a new batch ID
    let bid = currentBatchId.value
    const currentBatch = bid ? batches.value.find((b) => b.id === bid) : undefined
    if (!bid || !currentBatch || currentBatch.sealed) {
      const random = Math.random().toString(36).slice(2, 8)
      bid = `batch-${Date.now().toString(36)}-${random}`
      currentBatchId.value = bid
    }
    const page = createPage({
      batchId: bid,
      batchLabel: name,
      batchSealed: false,
      inputFileName: name,
      historyPageId: null,
      inputFileId: fileId,
      sourceDocumentFileId: source.sourceDocumentFileId ?? '',
      sourceDocumentName: source.sourceDocumentName ?? '',
      sourcePageIndex: source.sourcePageIndex ?? -1,
      sourceRotation: source.sourceRotation ?? 0,
      status: 'pending',
    })
    // Update batch label if this is the first page in the batch
    const existingBatchPages = pages.value.filter((p) => p.batchId === bid)
    if (existingBatchPages.length > 0) {
      page.batchLabel = existingBatchPages[0]!.batchLabel
    }
    draft.value = { jianpuText: '', jianpuDirty: false }
    pages.value.push(page)
    currentPageIndex.value = pages.value.length - 1
    return currentPageIndex.value
  }

  function startManualJianpu(text: string, label: string): void {
    const batchId = crypto.randomUUID()
    draft.value = { jianpuText: '', jianpuDirty: false }
    pages.value.push(createPage({
      batchId,
      batchLabel: label,
      batchSealed: true,
      manualJianpu: true,
      inputFileName: label,
      jianpuText: text,
      status: 'completed',
    }))
    currentPageIndex.value = pages.value.length - 1
    currentBatchId.value = batchId
    setBatchJianpuText(text, !!text.trim(), batchId)
  }

  function selectPage(index: number): void {
    if (index < 0 || index >= pages.value.length) return
    currentPageIndex.value = index
  }

  function selectPageById(pageId: string): number {
    const idx = pages.value.findIndex((page) => page.id === pageId)
    if (idx < 0) return -1
    selectPage(idx)
    return idx
  }

  function nextPage(): void {
    const localIdx = currentBatchPages.value.indexOf(pages.value[currentPageIndex.value])
    if (localIdx >= 0 && localIdx < currentBatchPages.value.length - 1) {
      selectPage(toGlobalIndex(localIdx + 1))
    }
  }

  function prevPage(): void {
    const localIdx = currentBatchPages.value.indexOf(pages.value[currentPageIndex.value])
    if (localIdx > 0) {
      selectPage(toGlobalIndex(localIdx - 1))
    }
  }

  // ── Computed ──
  const hasMusicxml = computed(() => !!musicxmlFileId.value)
  const hasInput = computed(() => !!inputFileId.value)
  const hasOriginal = computed(() => !!originalFileId.value)
  const pageCount = computed(() => currentBatchPages.value.length)
  const canPrevPage = computed(() => {
    const localIdx = currentBatchPages.value.indexOf(pages.value[currentPageIndex.value])
    return localIdx > 0
  })
  const canNextPage = computed(() => {
    const localIdx = currentBatchPages.value.indexOf(pages.value[currentPageIndex.value])
    return localIdx >= 0 && localIdx < currentBatchPages.value.length - 1
  })
  const activePageTaskCount = computed(() => currentBatchPages.value.filter((page) => page.status === 'processing').length)
  function setMusicxml(fileId: string, text: string) {
    patchCurrentPage({ musicxmlFileId: fileId, musicxmlText: text })
  }

  function setOcrText(text: string, dirty = false) {
    patchCurrentPage({ ocrText: text, jianpuDirty: dirty ? true : jianpuDirty.value })
  }

  function discardBatch(batchId: string): void {
    const selectedPageId = pages.value[currentPageIndex.value]?.id
    clearBatchState(batchId)
    pages.value = pages.value.filter((page) => page.batchId !== batchId)
    if (currentBatchId.value === batchId) {
      currentBatchId.value = null
      currentPageIndex.value = -1
    } else {
      currentPageIndex.value = pages.value.findIndex((page) => page.id === selectedPageId)
    }
  }

  function discardCurrentBatch(): void {
    if (currentBatchId.value) discardBatch(currentBatchId.value)
  }

  function releaseInactiveBatches(batchIds: readonly string[]): void {
    for (const batchId of batchIds) {
      if (currentBatchId.value === batchId || isBatchUnsaved(batchId)) continue
      if (pages.value.some((page) => page.batchId === batchId && getLiveRecognitionHistoryPageId(page.id) !== null)) continue
      discardBatch(batchId)
    }
  }

  function removePage(index: number): void {
    if (index < 0 || index >= pages.value.length) return
    const removedPage = pages.value[index]!
    const batchLocalIndex = pages.value
      .filter((page) => page.batchId === removedPage.batchId)
      .indexOf(removedPage)
    pages.value.splice(index, 1)
    if (removedPage.batchId) {
      const batchHasPages = pages.value.some((page) => page.batchId === removedPage.batchId)
      removeBatchPageState(
        removedPage.batchId,
        batchLocalIndex,
        removedPage.id,
        batchHasPages,
      )
      if (!batchHasPages && currentBatchId.value === removedPage.batchId) {
        currentBatchId.value = pages.value[0]?.batchId ?? null
      }
    }
    if (pages.value.length === 0) {
      currentPageIndex.value = -1
      currentBatchId.value = null
    } else if (currentPageIndex.value > index) {
      currentPageIndex.value -= 1
    } else if (currentPageIndex.value >= pages.value.length) {
      currentPageIndex.value = pages.value.length - 1
    }
  }

  function replacePage(index: number, replacementPages: TaskPageInput[], selectOffset = 0): void {
    if (index < 0 || index >= pages.value.length) return
    const sourcePage = pages.value[index]!
    const nextPages = replacementPages.map((p) => restorePage(p, {
      batchId: p.batchId || sourcePage.batchId,
      batchLabel: p.batchLabel || sourcePage.batchLabel,
      batchSealed: p.batchSealed ?? sourcePage.batchSealed,
    }))
    pages.value.splice(index, 1, ...nextPages)
    if (!pages.value.length) {
      currentPageIndex.value = -1
      return
    }
    currentPageIndex.value = Math.max(0, Math.min(index + selectOffset, pages.value.length - 1))
  }

  function replacePageById(pageId: string, replacementPages: TaskPageInput[], selectOffset = 0): boolean {
    const index = pages.value.findIndex((page) => page.id === pageId)
    if (index < 0) return false
    replacePage(index, replacementPages, selectOffset)
    return true
  }

  function setBusy(value: boolean) {
    isBusy.value = value
  }

  function beginBackgroundTask(): void {
    backgroundTaskCount.value += 1
  }

  function endBackgroundTask(): void {
    backgroundTaskCount.value = Math.max(0, backgroundTaskCount.value - 1)
  }

  function selectBatch(batchId: string): void {
    currentBatchId.value = batchId
    const firstPageIdx = pages.value.findIndex((p) => p.batchId === batchId)
    if (firstPageIdx >= 0) {
      currentPageIndex.value = firstPageIdx
    }
  }

  function sealCurrentBatch(): void {
    if (!currentBatchId.value) return
    for (let i = 0; i < pages.value.length; i++) {
      if (pages.value[i].batchId === currentBatchId.value) {
        pages.value[i] = { ...pages.value[i], batchSealed: true }
      }
    }
  }

  function reset() {
    isBusy.value = false
    draft.value = { jianpuText: '', jianpuDirty: false }
    pages.value = []
    currentPageIndex.value = -1
    currentBatchId.value = null
    backgroundTaskCount.value = 0
    batchStates.value = {}
  }

  function reorderBatchPages(
    historyBatchId: number,
    orderedHistoryPageIds: number[],
    pageUpdates: { jianpuText: string }[],
    batchJianpuText: string,
  ): void {
    const batchPage = pages.value.find((p) => p.historyBatchId === historyBatchId)
    if (!batchPage) return
    const localBatchId = batchPage.batchId

    const pageMap = new Map<number, TaskPage>()
    const pending = batchJianpuPendingPageIdsFor(localBatchId)
    for (const page of pages.value) {
      if (page.historyBatchId === historyBatchId && page.historyPageId) {
        pageMap.set(page.historyPageId, page)
      }
    }

    const reordered: TaskPage[] = []
    for (let i = 0; i < orderedHistoryPageIds.length; i++) {
      const histId = orderedHistoryPageIds[i]!
      const page = pageMap.get(histId)
      if (!page) continue
      const update = pageUpdates[i]
      reordered.push({
        ...page,
        jianpuText: pending.includes(page.id) ? page.jianpuText : update?.jianpuText ?? page.jianpuText,
      })
    }

    const currentPageId = pages.value[currentPageIndex.value]?.id
    const firstBatchIndex = pages.value.findIndex(
      (p) => p.historyBatchId === historyBatchId,
    )
    const otherPages = pages.value.filter((p) => p.historyBatchId !== historyBatchId)
    pages.value = [
      ...otherPages.slice(0, Math.max(0, firstBatchIndex)),
      ...reordered,
      ...otherPages.slice(Math.max(0, firstBatchIndex)),
    ]

    setBatchJianpuText(batchJianpuText, false, localBatchId)
    for (const id of pending) markBatchJianpuPagePending(id, localBatchId)
    setBatchRenderPageFileIds([], localBatchId)
    setBatchRenderPageOcrTexts([], false, localBatchId)

    if (currentPageId) {
      const newIdx = pages.value.findIndex((p) => p.id === currentPageId)
      currentPageIndex.value = newIdx >= 0 ? newIdx : currentPageIndex.value
    }
  }

  function loadBatch(
    batchPages: TaskPageInput[],
    selectIndex: number,
    renderPageFileIds: string[] = [],
    batchJianpuText = '',
    renderPageOcrTexts: RenderPageOcrText[] = [],
    renderOutputStale = false,
    renderLayoutKey = '',
    renderLayoutOverride: JianpuLayoutConfig | null = null,
    pendingHistoryPageIds: readonly number[] = [],
    options: { retainPreviousBatches?: boolean } = {},
  ) {
    const liveBatchIds = new Set(pages.value
      .filter((page) => page.batchId && getLiveRecognitionHistoryPageId(page.id) !== null)
      .map((page) => page.batchId))
    const historyBatchId = batchPages[0]?.historyBatchId
    const existingBatch = historyBatchId == null ? undefined : pages.value.find((page) =>
      page.historyBatchId === historyBatchId && (
        liveBatchIds.has(page.batchId) || (page.batchId === currentBatchId.value
          && (page.status === 'processing' || page.status === 'pending'))
      ),
    )
    const existingPageIds = new Map(pages.value
      .filter((page) => page.batchId === existingBatch?.batchId)
      .map((page) => [page.historyPageId, page.id]))
    const bid = existingBatch?.batchId
      ?? `batch-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
    const revision = batchStates.value[bid]?.revisions
    const firstLabel = batchPages[0]?.inputFileName ?? t('runtime.history.defaultLabel')
    const retainedBatchIds = options.retainPreviousBatches
      ? [...new Set(pages.value.map((page) => page.batchId))]
          .filter((id) => id && id !== bid && !liveBatchIds.has(id))
      : []
    for (const id of retainedBatchIds) liveBatchIds.add(id)
    // Keep the pages and state used by tasks still saving another batch.
    liveBatchIds.delete(bid)
    const backgroundPages = pages.value.filter((page) => liveBatchIds.has(page.batchId))
    for (const key of Object.keys(batchStates.value)) {
      if (!liveBatchIds.has(key)) clearBatchState(key)
    }
    const restoredPages = batchPages.map((p) => restorePage(p, {
      ...(p.historyPageId != null && existingPageIds.has(p.historyPageId)
        ? { id: existingPageIds.get(p.historyPageId) }
        : {}),
      batchId: bid,
      batchLabel: p.batchLabel ?? firstLabel,
      batchSealed: true,
    }))
    draft.value = { jianpuText: '', jianpuDirty: false }
    pages.value = [...restoredPages, ...backgroundPages]
    currentBatchId.value = bid
    batchFor(bid).layoutOverride = renderLayoutOverride ? cloneJianpuLayoutConfig(renderLayoutOverride) : null
    if (renderPageFileIds.length) {
      batchFor(bid).renderFileIds = [...renderPageFileIds]
      batchFor(bid).layoutKey = renderLayoutKey
    }
    setBatchRenderPageOcrTexts(renderPageOcrTexts, renderOutputStale, bid)
    const pending = new Set(pendingHistoryPageIds)
    batchFor(bid).text = pending.size || restoredPages[0]?.manualJianpu
        || restoredPages.some((page) => page.status === 'transcription_pending')
        ? batchJianpuText
        : restoreJianpuPageText(batchJianpuText, batchPages)
    batchFor(bid).textDirty = false
    batchFor(bid).pendingPageIds = restoredPages.filter((page) => page.historyPageId !== null && pending.has(page.historyPageId))
        .map((page) => page.id)
    batchFor(bid).revisions = revision ?? createRevisionState()
    const idx = restoredPages.length ? Math.max(0, Math.min(selectIndex, restoredPages.length - 1)) : -1
    currentPageIndex.value = idx
    return retainedBatchIds
  }

  return {
    ...batch.publicState,
    draft,
    inputFileName,
    historyPageId,
    inputFileId,
    originalFileName,
    originalFileId,
    musicxmlFileId,
    musicxmlText,
    jianpuText,
    ocrText,
    jianpuDirty,
    svgFileId,
    svgFileIds,
    overlayFileId,
    sourceMapFileId,
    textAnchors,
    textHash,
    omrFileId,
    originalMusicxml,
    workingMusicxml,
    isBusy,
    pages,
    currentPageIndex,
    currentBatchId,
    batches,
    currentBatchPages,
    currentBatchLabel,
    backgroundTaskCount,
    hasMusicxml,
    hasInput,
    hasOriginal,
    pageCount,
    currentPage,
    canPrevPage,
    canNextPage,
    activePageTaskCount,
    addInputPage,
    startManualJianpu,
    discardCurrentBatch,
    releaseInactiveBatches,
    selectPage,
    selectPageById,
    nextPage,
    prevPage,
    patchPageById,
    patchPageByHistoryPageId,
    setMusicxml,
    setOcrText,
    removePage,
    replacePage,
    replacePageById,
    setBusy,
    beginBackgroundTask,
    endBackgroundTask,
    selectBatch,
    sealCurrentBatch,
    reset,
    reorderBatchPages,
    loadBatch,
  }
})
