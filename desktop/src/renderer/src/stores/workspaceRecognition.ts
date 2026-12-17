import { computed, ref, watch, type Ref } from 'vue'
import type { TaskPage } from '../models/workspace'

export function useWorkspaceRecognition(
  currentBatchId: Readonly<Ref<string | null>>,
  currentBatchPages: Readonly<Ref<TaskPage[]>>,
  currentPage: Readonly<Ref<TaskPage | null>>,
) {
  const autoReviewEnabled = ref(false)
  // 只过滤识别区。编辑、识别回执和保存始终使用完整批次。
  const hiddenRecognitionIds = ref(new Set<string>())
  const recognitionPages = computed(() =>
    currentBatchPages.value.filter(page => !hiddenRecognitionIds.value.has(page.id)),
  )
  const recognitionPage = computed(() =>
    recognitionPages.value.find(page => page.id === currentPage.value?.id)
      ?? recognitionPages.value[0] ?? null,
  )

  function hideRecognitionPage(pageId: string): boolean {
    const page = recognitionPages.value.find(entry => entry.id === pageId)
    if (!page || page.status === 'processing') return false
    hiddenRecognitionIds.value.add(pageId)
    return true
  }

  function showAllRecognitionPages(): void {
    hiddenRecognitionIds.value.clear()
  }

  watch(currentBatchId, showAllRecognitionPages, { flush: 'sync' })

  return { autoReviewEnabled, recognitionPages, recognitionPage, hideRecognitionPage, showAllRecognitionPages }
}
