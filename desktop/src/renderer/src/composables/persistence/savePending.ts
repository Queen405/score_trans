import type { WorkspacePersistenceStore, SaveAllUnsavedBatchesOptions, SaveAllUnsavedBatchesResult } from './contracts'

export class MissingHistoryBatchError extends Error {
  readonly batchId: string

  constructor(batchId: string, message: string) {
    super(message)
    this.name = 'MissingHistoryBatchError'
    this.batchId = batchId
  }
}

function pendingIds(store: WorkspacePersistenceStore, missing: Set<string>): string[] {
  const ids = store.batches.map(batch => batch.id)
    .filter(id => store.isBatchUnsaved(id) && !missing.has(id))
  const current = store.currentBatchId
  if (current && ids.includes(current)) {
    ids.splice(ids.indexOf(current), 1)
    ids.unshift(current)
  }
  return ids
}

type SaveOne = (store: WorkspacePersistenceStore, id: string) => Promise<unknown>

/** 保存期间允许后台回写。只重试仍有未确认修订的批次，达到上限则阻止关闭。 */
export async function savePending(
  store: WorkspacePersistenceStore,
  saveOne: SaveOne,
  { mode = 'strict', maxPasses = 3 }: SaveAllUnsavedBatchesOptions = {},
): Promise<SaveAllUnsavedBatchesResult> {
  const saved = new Set<string>()
  const missing = new Set<string>()
  const result = (deferredDiscard = false) => ({ savedBatchIds: [...saved], deferredDiscard })
  async function savePass(ids: string[]): Promise<void> {
    for (const id of ids) {
      try {
        await saveOne(store, id)
        saved.add(id)
      } catch (error) {
        if (mode === 'strict' || !(error instanceof MissingHistoryBatchError)) throw error
        missing.add(error.batchId)
      }
    }
  }

  for (let pass = 0; pass < maxPasses; pass++) {
    const ids = pendingIds(store, missing)
    if (!ids.length) break
    await savePass(ids)
    if (!store.hasUnsavedChanges) return result(missing.size > 0)
  }
  if (!store.hasUnsavedChanges) return result(missing.size > 0)
  if (mode === 'discard' && !pendingIds(store, missing).length) return result(true)
  throw new Error('New edits were made while saving; close was cancelled.')
}
