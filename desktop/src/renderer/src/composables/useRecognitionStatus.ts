import { computed } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { recognitionEventActive, useRecognitionStore } from '../stores/recognition'
import { t, present } from '../i18n'
import { usePublicationState } from './usePublicationState'

interface RecognitionStatusOptions {
  publication: ReturnType<typeof usePublicationState>
}

/** 识别进度可以来自同批其他页，叠加图只能来自当前页当前任务。 */
export function useRecognitionStatus({ publication }: RecognitionStatusOptions) {
  const store = useWorkspaceStore()
  const { currentHistoryBatchId } = publication

  const recognitionTimeline = useRecognitionStore()
  const recognitionStageText = computed(() => {
    const batchId = currentHistoryBatchId()
    if (batchId === null) return ''

    const currentPageId = store.currentPage?.historyPageId
    const currentEvent = currentPageId ? recognitionTimeline.latestByPage.get(currentPageId) : undefined
    const event = currentEvent?.batch_id === batchId && recognitionEventActive(currentEvent)
      ? currentEvent
      : [...recognitionTimeline.latestByPage.values()].find(
        (entry) => entry.batch_id === batchId && recognitionEventActive(entry),
      )
    if (!event) return ''

    return store.pageCount > 1
      ? t('recognize.timeline.currentPageStage', { page: event.page_number, stage: event.message })
      : present(event.message)
  })
  const recognizingCurrentPage = computed(() => store.currentPage?.status === 'processing')
  const currentLiveOverlay = computed(() => {
    const page = store.currentPage
    if (!page?.historyPageId || !recognizingCurrentPage.value || !page.taskId) return undefined
    const event = recognitionTimeline.latestByPage.get(page.historyPageId)
    if (!event || event.task_id !== page.taskId || !recognitionEventActive(event)) return undefined
    const eventId = recognitionTimeline.previews.get(page.taskId)
    return eventId === undefined ? undefined : { taskId: page.taskId, eventId }
  })

  return { recognitionStageText, recognizingCurrentPage, currentLiveOverlay }
}
