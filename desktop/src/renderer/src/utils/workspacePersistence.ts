import type { ApiResult } from '../api/client'
import type {
  HistoryBatch,
  HistoryBatchRenderStateResponse,
  HistoryBatchRenderStateUpdateRequest,
  HistoryBatchSaveRequest,
  HistoryCreateRequest,
  RenderPageOcrText,
} from '../models/types'
import type { JianpuLayoutConfig } from './jianpuLayout'
import type { TaskPage } from '../stores/workspace'
import type { ChangeRevision, UserChangeKind } from './unsavedChangeState'
import { buildBatchPersistenceSnapshot } from './historySavePayload'
import { readMeasureJournal, sameRenderFiles, saveMeasureJournal } from './measureEdits'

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
  batchRenderPageFileIds: Record<string, string[]>
  batchRenderOutputStale: Record<string, boolean>
  batchRenderLayoutKeys: Record<string, string>
  batchLayoutOverrides: Record<string, JianpuLayoutConfig | null>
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

class MissingHistoryBatchError extends Error {
  readonly batchId: string

  constructor(batchId: string, message: string) {
    super(message)
    this.name = 'MissingHistoryBatchError'
    this.batchId = batchId
  }
}

function unwrap<T>(result: ApiResult<T>): T {
  if (result.error) throw result.error
  return result.data
}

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
function matchesRenderSnapshot(
  store: WorkspacePersistenceStore, batchId: string, captured: ChangeRevision, files: string[] | undefined,
): boolean {
  const current = store.captureBatchChangeRevision(batchId)
  return store.batchRenderPageFileIds[batchId] === files
    && (Object.keys(captured) as UserChangeKind[]).every(kind => captured[kind] === current[kind])
}

function matchesManualBatchCreate(saved: HistoryBatch, request: HistoryCreateRequest): boolean {
  const savedLayout = saved.render_layout_override
  const requestedLayout = request.render_layout_override
  const savedOcr = saved.render_page_ocr_texts ?? []
  const requestedOcr = request.render_page_ocr_texts ?? []
  return saved.jianpu_text === request.jianpu_text
    && sameRenderFiles(saved.render_page_file_ids ?? [], request.render_page_file_ids ?? [])
    && saved.render_output_stale === request.render_output_stale
    && (saved.render_layout_key ?? '') === (request.render_layout_key ?? '')
    && !!savedLayout === !!requestedLayout
    && Object.entries(requestedLayout ?? {}).every(([key, value]) =>
      savedLayout?.[key as keyof NonNullable<typeof requestedLayout>] === value,
    )
    && savedOcr.length === requestedOcr.length
    && requestedOcr.every(({ page_index, ocr_text }, index) =>
      savedOcr[index]?.page_index === page_index && savedOcr[index]?.ocr_text === ocr_text,
    )
}

/** 同一批次的保存按提交顺序执行，关闭窗口和编辑器共用队列。 */
const batchSaves = new WeakMap<WorkspacePersistenceStore, Map<string, Promise<HistoryBatch>>>()

export function createWorkspacePersistence(
  client: WorkspacePersistenceClient,
  notifyHistoryUpdated: () => void = () => {},
) {
  function saveBatch(
    store: WorkspacePersistenceStore,
    batchId: string,
    source: 'save' | 'reset' = 'save',
    overrides: BatchSaveOverrides = {},
  ): Promise<HistoryBatch> {
    let pending = batchSaves.get(store)
    if (!pending) {
      pending = new Map()
      batchSaves.set(store, pending)
    }
    const previous = pending.get(batchId)
    const persist = () => persistBatch(store, batchId, source, overrides)
    const save = (previous ? previous.then(persist, persist) : persist()).finally(() => {
      if (pending.get(batchId) === save) pending.delete(batchId)
    })
    pending.set(batchId, save)
    return save
  }

  async function persistBatch(
    store: WorkspacePersistenceStore,
    batchId: string,
    source: 'save' | 'reset' = 'save',
    overrides: BatchSaveOverrides = {},
  ): Promise<HistoryBatch> {
    const localPages = store.pages.filter((page) => page.batchId === batchId)
    const pages = overrides.pages ?? localPages
    const manualJianpu = pages[0]?.manualJianpu === true
    const captured = store.captureBatchChangeRevision(batchId)
    const previousRenderFiles = store.batchRenderPageFileIds[batchId]
    const snapshot = buildBatchPersistenceSnapshot({
      pages,
      jianpuText: overrides.jianpuText ?? store.batchJianpuTextFor(batchId),
      renderPageFileIds: overrides.renderPageFileIds ?? store.batchRenderPageFileIds[batchId] ?? [],
      renderPageOcrTexts: overrides.renderPageOcrTexts ?? store.batchRenderPageOcrTextsFor(batchId),
      renderOutputStale: overrides.renderOutputStale ?? store.batchRenderOutputStale[batchId] ?? true,
      renderLayoutKey: overrides.renderLayoutKey ?? store.batchRenderLayoutKeys[batchId] ?? '',
      renderLayoutOverride: overrides.renderLayoutOverride !== undefined
        ? overrides.renderLayoutOverride
        : store.batchLayoutOverrides[batchId] ?? null,
      source,
      pendingPageIds: store.batchJianpuPendingPageIdsFor
        ? new Set(store.batchJianpuPendingPageIdsFor(batchId)) : undefined,
    })
    const pendingJournal = snapshot.kind === 'update'
      ? readMeasureJournal(snapshot.historyBatchId, snapshot.request.render_page_file_ids ?? [], snapshot.request.jianpu_text ?? '')
      : null
    let saved: HistoryBatch
    if (snapshot.kind === 'update') {
      const result = await client.saveBatch(snapshot.historyBatchId, snapshot.request)
      if (result.error?.status === 404) {
        store.markBatchUnpersistable(batchId)
        throw new MissingHistoryBatchError(batchId, result.error.message)
      }
      saved = unwrap(result)
    } else {
      saved = unwrap(await client.create(snapshot.request))
    }

    // 后台识别可能与保存并发。按源页身份比对，避免把已删除的批次重新写回。
    const active = store.pages.filter((page) => page.batchId === batchId)
    const current = store.captureBatchChangeRevision(batchId)
    const samePages = active.length === localPages.length && active.every((page, i) =>
      page.id === localPages[i]?.id && page.historyPageId === localPages[i]?.historyPageId)
    const canApplyRender = samePages && matchesRenderSnapshot(
      store, batchId, captured, previousRenderFiles,
    )
    if (canApplyRender && saved.render_output_stale && pendingJournal && pendingJournal.text === saved.jianpu_text
      && sameRenderFiles(pendingJournal.fileIds, saved.render_page_file_ids ?? [])) {
      saveMeasureJournal(saved.id, pendingJournal, 'saved')
    } else if (canApplyRender && !saved.render_output_stale) {
      saveMeasureJournal(saved.id, null, 'saved')
    }

    for (let index = 0; index < localPages.length; index += 1) {
      const localPage = localPages[index]
      const savedPage = snapshot.kind === 'update'
        ? saved.pages.find((page) => page.id === localPage?.historyPageId)
        : saved.pages[index]
      if (!localPage || !savedPage) continue
      // 首次保存必须绑定持久化 ID。等待期间改过的正文、锚点和派生文件继续沿用本地版本。
      if (!samePages || captured.jianpu !== current.jianpu || captured.attachments !== current.attachments
        || active[index]?.jianpuText !== localPage.jianpuText
        || active[index]?.musicxmlFileId !== localPage.musicxmlFileId) {
        if (snapshot.kind === 'create') {
          store.patchPageById(localPage.id, { historyBatchId: saved.id, historyPageId: savedPage.id })
        }
        continue
      }
      const hasTextAnchorBaseline = savedPage.text_anchor_baseline_text !== undefined
        && savedPage.text_anchor_baseline_anchors !== undefined
      const batchLabel = snapshot.kind === 'create'
        ? saved.display_name ?? (manualJianpu ? savedPage.input_file_name : null)
        : null
      store.patchPageById(localPage.id, {
        historyPageId: savedPage.id,
        historyBatchId: saved.id,
        ...(batchLabel ? { batchLabel } : {}),
        jianpuText: savedPage.jianpu_text,
        ...(manualJianpu ? {
          inputFileName: savedPage.input_file_name,
          musicxmlFileId: savedPage.musicxml_file_id,
          originalMusicxml: savedPage.original_musicxml ?? '',
          workingMusicxml: savedPage.working_musicxml ?? '',
        } : {}),
        textAnchorBaselineText: hasTextAnchorBaseline
          ? savedPage.text_anchor_baseline_text
          : localPage.textAnchorBaselineText || savedPage.jianpu_text,
        textAnchorBaselineAnchors: hasTextAnchorBaseline
          ? savedPage.text_anchor_baseline_anchors
          : localPage.textAnchorBaselineAnchors,
      })
    }
    if (!samePages) {
      notifyHistoryUpdated()
      return saved
    }
    if (manualJianpu && snapshot.kind === 'create'
      && !matchesManualBatchCreate(saved, snapshot.request)) {
      // A first response may have been lost before the draft acquired history IDs.
      notifyHistoryUpdated()
      return persistBatch(store, batchId, source, overrides)
    }
    if (canApplyRender) {
      store.setBatchRenderPageFileIds(
        saved.render_page_file_ids ?? [],
        batchId,
        saved.render_layout_key ?? '',
      )
      store.setBatchRenderPageOcrTexts(
        saved.render_page_ocr_texts ?? [],
        saved.render_output_stale ?? true,
        batchId,
      )
      store.setBatchLayoutOverride(
        (saved.render_layout_override ?? null) as JianpuLayoutConfig | null,
        batchId,
        false,
      )
    }
    store.acknowledgeBatchChanges(captured, undefined, batchId)
    notifyHistoryUpdated()
    return saved
  }

  // 保存期间落地的异步写入（自动转调、后台任务回调）会把批次重新标脏。
  // captureBatchChangeRevision / acknowledgeBatchChanges 的 max 协议能检测到这一点，
  // 但检测信号应当接到一次重试上，而不是接到硬失败上 —— 单趟保存后直接抛错会让
  // 任何落在 await 窗口里的写入都取消关闭。有界重试让常见情况自动收敛。
  async function saveAllUnsavedBatches(
    store: WorkspacePersistenceStore,
    options: SaveAllUnsavedBatchesOptions = {},
  ): Promise<SaveAllUnsavedBatchesResult> {
    const mode = options.mode ?? 'strict'
    const maxPasses = options.maxPasses ?? 3
    const savedBatchIds = new Set<string>()
    const missingBatchIds = new Set<string>()
    let deferredDiscard = false

    const result = (): SaveAllUnsavedBatchesResult => ({
      savedBatchIds: [...savedBatchIds],
      deferredDiscard,
    })
    const retryableBatchIds = (): string[] => store.batches
      .map((batch) => batch.id)
      .filter((batchId) => (
        store.isBatchUnsaved(batchId) && !missingBatchIds.has(batchId)
      ))

    for (let pass = 0; pass < maxPasses; pass += 1) {
      const ids = retryableBatchIds()
      if (store.currentBatchId && ids.includes(store.currentBatchId)) {
        ids.splice(ids.indexOf(store.currentBatchId), 1)
        ids.unshift(store.currentBatchId)
      }
      // 仍然 dirty 但没有可保存的批次：无 batchId 的草稿状态，持久化层无从下手。
      // 严格模式继续报告错误；历史替换模式则保留现场，等待 loadBatch 成功后整体丢弃。
      if (!ids.length) {
        if (!store.hasUnsavedChanges) return result()
        if (mode === 'discard') {
          deferredDiscard = true
          return result()
        }
        break
      }
      for (const batchId of ids) {
        try {
          await saveBatch(store, batchId)
          savedBatchIds.add(batchId)
        } catch (error: unknown) {
          if (mode === 'discard' && error instanceof MissingHistoryBatchError) {
            missingBatchIds.add(error.batchId)
            deferredDiscard = true
            continue
          }
          throw error
        }
      }
      if (!store.hasUnsavedChanges) return result()
      if (mode === 'discard' && !retryableBatchIds().length) {
        deferredDiscard = true
        return result()
      }
    }
    if (!store.hasUnsavedChanges) return result()
    throw new Error('New edits were made while saving; close was cancelled')
  }

  async function saveRenderState(
    store: WorkspacePersistenceStore,
    batchId: string,
    state: RenderStateSnapshot,
  ): Promise<HistoryBatchRenderStateResponse | null> {
    const pages = store.pages.filter((page) => page.batchId === batchId)
    const historyBatchId = historyBatchIdForPages(pages)
    if (!historyBatchId) return null
    const captured = store.captureBatchChangeRevision(batchId)
    const previousRenderFiles = store.batchRenderPageFileIds[batchId]
    const saved = unwrap(await client.updateRenderState(historyBatchId, {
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
    }))
    if (matchesRenderSnapshot(store, batchId, captured, previousRenderFiles)) {
      store.setBatchRenderPageFileIds(
        saved.render_page_file_ids ?? [],
        batchId,
        saved.render_layout_key ?? '',
      )
      store.setBatchRenderPageOcrTexts(
        saved.render_page_ocr_texts ?? [],
        saved.render_output_stale ?? true,
        batchId,
      )
      store.setBatchLayoutOverride(
        (saved.render_layout_override ?? null) as JianpuLayoutConfig | null,
        batchId,
        false,
      )
    }
    store.acknowledgeBatchChanges(captured, ['ocr', 'layout'], batchId)
    notifyHistoryUpdated()
    return saved
  }

  return { saveBatch, saveAllUnsavedBatches, saveRenderState }
}
