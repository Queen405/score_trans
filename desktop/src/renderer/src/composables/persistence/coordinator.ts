import type { HistoryBatch } from '../../models/types'
import { applySavedBatch } from './applyBatch'
import { captureBatch, type CapturedBatch } from './batchSnapshot'
import { persistRenderState } from './renderState'
import { MissingHistoryBatchError, savePending } from './savePending'
import type {
  BatchSaveOverrides, RenderStateSnapshot, SaveAllUnsavedBatchesOptions,
  WorkspacePersistenceClient, WorkspacePersistenceStore,
} from './contracts'

async function sendBatch(
  client: WorkspacePersistenceClient, store: WorkspacePersistenceStore, batch: CapturedBatch,
): Promise<HistoryBatch> {
  const { snapshot, batchId } = batch
  const result = snapshot.kind === 'create'
    ? await client.create(snapshot.request)
    : await client.saveBatch(snapshot.historyBatchId, snapshot.request)
  if (result.error) {
    if (snapshot.kind === 'update' && result.error.status === 404) {
      store.markBatchUnpersistable(batchId)
      throw new MissingHistoryBatchError(batchId, result.error.message)
    }
    throw result.error
  }
  return result.data
}

/** 同一批次的保存按提交顺序执行，关闭窗口和编辑器共用队列。 */
const batchSaves = new WeakMap<WorkspacePersistenceStore, Map<string, Promise<HistoryBatch>>>()

function enqueue(store: WorkspacePersistenceStore, batchId: string, persist: () => Promise<HistoryBatch>) {
  let pending = batchSaves.get(store)
  if (!pending) {
    pending = new Map()
    batchSaves.set(store, pending)
  }
  const previous = pending.get(batchId)
  const save = (previous ? previous.then(persist, persist) : persist()).finally(() => {
    if (pending.get(batchId) === save) pending.delete(batchId)
  })
  pending.set(batchId, save)
  return save
}

export function createWorkspacePersistence(
  client: WorkspacePersistenceClient,
  notifyHistoryUpdated: () => void = () => {},
) {
  function saveBatch(
    store: WorkspacePersistenceStore, batchId: string,
    source: 'save' | 'reset' = 'save', overrides: BatchSaveOverrides = {},
  ): Promise<HistoryBatch> {
    // 排队期间前一个保存可能刚拿到历史 ID，必须在真正执行时捕获快照。
    async function persist(retry = false): Promise<HistoryBatch> {
      const batch = captureBatch(store, batchId, source, overrides)
      // 首次回执冲突只允许转入更新。若未能绑定同一批次，继续创建会造成重复记录。
      if (retry && batch.snapshot.kind !== 'update') throw new Error('Batch pages have inconsistent history identity')
      const saved = await sendBatch(client, store, batch)
      const outcome = applySavedBatch(store, batch, saved)
      notifyHistoryUpdated()
      return outcome === 'retry' ? persist(true) : saved
    }
    return enqueue(store, batchId, () => persist())
  }

  async function saveRenderState(store: WorkspacePersistenceStore, batchId: string, state: RenderStateSnapshot) {
    const saved = await persistRenderState(client, store, batchId, state)
    if (saved) notifyHistoryUpdated()
    return saved
  }

  return {
    saveBatch, saveRenderState,
    saveAllUnsavedBatches: (store: WorkspacePersistenceStore, options?: SaveAllUnsavedBatchesOptions) =>
      savePending(store, saveBatch, options),
  }
}

export type WorkspacePersistence = ReturnType<typeof createWorkspacePersistence>
