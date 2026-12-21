import type { HistoryBatch } from '../models/types'
import { notice, errorNotice } from '../i18n/notice'
import { useWorkspaceStore } from '../stores/workspace'
import { useLogStore } from '../stores/log'
import { sameRenderFiles, saveMeasureJournal } from '../utils/measureEdits'
import { isRenderAborted } from '../utils/renderAbort'
import { useMessage } from 'naive-ui'
import { t, present } from '../i18n'
import { ApiError } from '../api/client'
import type { ConvertAction } from './useOutputErrors'
import type { WorkspaceCommandsOptions } from './useWorkspaceCommands'

export function useWorkspaceSaving(options: WorkspaceCommandsOptions) {
  return {
    saveJianpu: useScoreSave(options),
    persistUnsavedBeforeReplace: useSaveBeforeReplace(options),
  }
}

function useSaveReceipt(journal: WorkspaceCommandsOptions['journal']) {
  const store = useWorkspaceStore()
  const log = useLogStore()
  const { measureJournal } = journal
  return function recordSave(batchId: string, saved: HistoryBatch) {
    const journal = measureJournal.value
    if (store.currentBatchId === batchId && journal && journal.text === saved.jianpu_text
      && sameRenderFiles(journal.fileIds, saved.render_page_file_ids ?? [])) {
      saveMeasureJournal(saved.id, journal, 'saved')
    }
    if (saved.manual_jianpu_id) {
      log.addLog(notice(saved.pages[0]?.musicxml_file_id
        ? 'convert.message.savedManualJianpu'
        : 'convert.message.savedManualJianpuDraft'))
    } else {
      log.addLog(notice('convert.message.savedOmr'))
    }
  }
}

function useScoreSave({
  errorLine, flushPendingEdits, canSaveCurrentPage, workspacePersistence, journal, outputErrors,
}: WorkspaceCommandsOptions) {
  const store = useWorkspaceStore()
  const message = useMessage()
  const log = useLogStore()
  const recordSave = useSaveReceipt(journal)
  const { extractErrorLine } = outputErrors

  return async function saveJianpu(): Promise<boolean> {
    if (store.isBusy) return false
    store.setBusy(true)
    errorLine.value = -1
    try {
      if (!(await flushPendingEdits('persist'))) return false
      if (!canSaveCurrentPage.value) {
        message.warning(t('convert.message.nothingToSave'))
        return false
      }
      const batchId = store.currentBatchId
      if (!batchId) throw new ApiError({ key: 'convert.message.noBatch' })
      const saved = await workspacePersistence.saveBatch(store, batchId)
      recordSave(batchId, saved)
      message.success(t('convert.message.saved'))
      return true
    } catch (e: unknown) {
      if (isRenderAborted(e)) return false
      const raw = errorNotice(e)
      errorLine.value = extractErrorLine(e)
      log.addError(notice('convert.message.saveFailed', { msg: raw }))
      message.error(present(raw))
      return false
    } finally {
      store.setBusy(false)
    }
  }
}

function useSaveBeforeReplace({ workspacePersistence, flushPendingEdits }: WorkspaceCommandsOptions) {
  const store = useWorkspaceStore()
  const log = useLogStore()
  const message = useMessage()
  // loadBatch 会整页替换当前批次。切走前先保存仍有历史目标的编辑；没有本地批次
  // 或历史目标已被删除时保留现场，等目标成功加载后再随工作区替换一起丢弃。
  async function persistUnsavedBeforeReplace(action: ConvertAction): Promise<boolean> {
    store.setBusy(true)
    try {
      if (!(await flushPendingEdits('persist'))) return false
      if (!store.hasUnsavedChanges) return true
      const result = await workspacePersistence.saveAllUnsavedBatches(store, {
        mode: 'discard',
      })
      if (result.savedBatchIds.length) {
        log.addLog(notice('convert.message.autoSaved', { action: { key: `convert.action.${action}` } }))
      }
      return true
    } catch (e: unknown) {
      if (isRenderAborted(e)) return false
      const msg = errorNotice(e)
      log.addError(notice('convert.message.autoSaveFailedLog', { action: { key: `convert.action.${action}` }, msg }))
      message.error(t('convert.message.autoSaveFailedMsg', { action: { key: `convert.action.${action}` }, msg }))
      return false
    } finally {
      store.setBusy(false)
    }
  }
  return persistUnsavedBeforeReplace
}
