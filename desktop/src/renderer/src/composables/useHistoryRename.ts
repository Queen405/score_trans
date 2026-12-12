import { ref, nextTick, type Ref } from 'vue'
import type { HistoryDetails } from './useHistoryDetails'
import { useWorkspaceStore } from '../stores/workspace'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import { t } from '../i18n'
import { useMessage } from 'naive-ui'

/** 输入框、保存标志和焦点归单次重命名所有。落库后通过详情控制器同步显示名称。 */
export function useHistoryRename(details: HistoryDetails, isReordering: Readonly<Ref<boolean>>) {
  const store = useWorkspaceStore()
  const message = useMessage()
  const historyRenameTarget = ref<{ kind: 'batch' | 'page'; id: number; initialName: string } | null>(null)
  const historyRenameText = ref('')
  const historyRenameSaving = ref(false)
  const historyRenameInput = ref<HTMLInputElement | null>(null)
  function isHistoryRenaming(kind: 'batch' | 'page', id: number): boolean {
    const target = historyRenameTarget.value
    return target?.kind === kind && target.id === id
  }

  function setHistoryRenameInput(element: unknown): void {
    historyRenameInput.value = element instanceof HTMLInputElement ? element : null
  }

  async function beginRename(kind: 'batch' | 'page', id: number, name: string): Promise<void> {
    if (isHistoryRenaming(kind, id) || historyRenameSaving.value || (kind === 'page' && isReordering.value)) return
    historyRenameText.value = name
    historyRenameTarget.value = { kind, id, initialName: name }
    await nextTick()
    if (!isHistoryRenaming(kind, id)) return
    historyRenameInput.value?.focus()
    historyRenameInput.value?.select()
  }

  function handleHistoryRenameKey(event: KeyboardEvent): void {
    if (event.isComposing) return
    if (event.key === 'Enter') {
      event.preventDefault()
      void saveHistoryRename()
    } else if (event.key === 'Escape') {
      event.preventDefault()
      if (!historyRenameSaving.value) historyRenameTarget.value = null
    }
  }

  async function saveHistoryRename(): Promise<void> {
    const target = historyRenameTarget.value
    if (!target || historyRenameSaving.value) return
    const name = historyRenameText.value.trim()
    if (name === target.initialName.trim()) {
      historyRenameTarget.value = null
      return
    }
    historyRenameSaving.value = true
    try {
      const rename = target.kind === 'batch' ? historyApi.renameBatch : historyApi.renamePage
      const { display_name } = await requireData(rename(target.id, { display_name: name || null }))
      if (target.kind === 'batch') {
        if (display_name) {
          for (const page of store.pages) {
            if (page.historyBatchId === target.id) store.patchPageById(page.id, { batchLabel: display_name })
          }
        }
        details.renameBatchSummary(target.id, display_name ?? null)
      } else {
        details.handleHistoryPagePatched({ id: target.id, patch: { display_name } })
      }
      historyRenameTarget.value = null
    } catch (error: unknown) {
      const detail = error instanceof Error ? error.message : String(error)
      message.error(t('convert.history.renameFailed', { msg: detail }))
    } finally {
      historyRenameSaving.value = false
    }
  }

  return {
    historyRenameText, historyRenameSaving, isHistoryRenaming,
    setHistoryRenameInput, beginRename, handleHistoryRenameKey, saveHistoryRename,
  }
}
