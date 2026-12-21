import { useWorkspaceStore } from '../stores/workspace'
import { useMessage } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { t } from '../i18n'
import { replaceJianpuSectionBody } from '../utils/jianpuPageSections'
import type { WorkspaceCommandsOptions } from './useWorkspaceCommands'

export interface RecognitionDiffState {
  original: string
  proposed: string
  pageCount: number
}

function useMergeText(jianpuText: WorkspaceCommandsOptions['jianpuText']) {
  const store = useWorkspaceStore()
  const recognition = ref<RecognitionDiffState | null>(null)
  const recognitionAcceptedText = ref<string | null>(null)
  const recognitionProposedText = ref<string | null>(null)

  function clear() {
    recognition.value = null
    recognitionAcceptedText.value = null
    recognitionProposedText.value = null
  }

  function buildPendingRecognitionDiff(): RecognitionDiffState | null {
    const pendingIds = new Set(store.currentBatchJianpuPendingPageIds)
    if (!pendingIds.size) return null
    const baseline = recognitionAcceptedText.value ?? jianpuText.value
    let merged = recognitionProposedText.value ?? baseline
    if (recognitionProposedText.value === null) {
      store.currentBatchPages.forEach((page, pageIndex) => {
        if (pendingIds.has(page.id)) merged = replaceJianpuSectionBody(merged, pageIndex, page.jianpuText, page)
      })
      recognitionProposedText.value = merged
    }
    return { original: baseline, proposed: merged, pageCount: pendingIds.size }
  }

  watch(
    [() => store.currentBatchJianpuPendingPageIds.join(','), jianpuText],
    ([pendingKey], [previousKey]) => {
      if (pendingKey !== previousKey || !pendingKey) clear()
      recognition.value = buildPendingRecognitionDiff()
    },
    { immediate: true },
  )

  return { recognition, recognitionAcceptedText, recognitionProposedText, clear, buildPendingRecognitionDiff }
}

export function useRecognitionMerge({ jianpuText, publication }: WorkspaceCommandsOptions) {
  const store = useWorkspaceStore()
  const message = useMessage()
  const { setFinalSvgFileIds, layoutEditorOpen } = publication
  const blocked = computed(() => store.isBusy || layoutEditorOpen.value)
  const { recognition, recognitionAcceptedText, recognitionProposedText, clear, buildPendingRecognitionDiff } = useMergeText(jianpuText)

  function apply(text: string, proposed: string): void {
    const pendingIds = store.currentBatchJianpuPendingPageIds
    if (!pendingIds.length) return
    recognitionAcceptedText.value = text
    recognitionProposedText.value = proposed
    store.setBatchJianpuText(text, true)
    const next = buildPendingRecognitionDiff()
    // Rejecting a block leaves the editor text unchanged, so its watcher may not run.
    recognition.value = next
    if (!next || next.original === next.proposed) {
      store.clearBatchJianpuPendingPages()
      store.setBatchRenderPageFileIds([])
      setFinalSvgFileIds([])
      clear()
      message.success(t('convert.editor.merged', { count: pendingIds.length }))
    }
  }

  function reject(): void {
    const batchId = store.currentBatchId
    const count = store.currentBatchJianpuPendingPageIds.length
    if (!batchId || !count || blocked.value) return
    // Reuse the batch save cycle so the current score is kept and the pending IDs
    // are cleared in history when the user saves the decision.
    store.setBatchJianpuText(store.currentBatchJianpuText, true, batchId)
    store.clearBatchJianpuPendingPages(batchId)
    clear()
    message.success(t('convert.editor.recognitionRejected', { count }))
  }

  return { recognition, blocked, apply, reject }
}
