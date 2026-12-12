import type { LocalizedMessage } from '../i18n/notice'
import type { TaskPageInput, TaskPageStatus } from '../stores/workspace'

interface LiveRecognitionState {
  historyPageId: number
  taskId: string
  status: TaskPageStatus
  taskProgressStatus?: string
  progressPercent: number
  progressMessage: LocalizedMessage | null
  errorMessage: LocalizedMessage[]
}

const pageToHistory = new Map<string, number>()
const statesByHistory = new Map<number, LiveRecognitionState>()
const submittingHistoryPages = new Set<number>()

export function isLiveRecognitionSubmitting(historyPageId: number): boolean {
  return submittingHistoryPages.has(historyPageId)
}

export async function trackLiveRecognitionSubmission<T>(
  historyPageId: number | null,
  submit: () => Promise<T>,
): Promise<T> {
  if (!historyPageId) return submit()
  submittingHistoryPages.add(historyPageId)
  try {
    return await submit()
  } finally {
    submittingHistoryPages.delete(historyPageId)
  }
}

export function registerLiveRecognitionPage(pageId: string, historyPageId: number | null): void {
  if (!historyPageId) return
  pageToHistory.set(pageId, historyPageId)
  if (!statesByHistory.has(historyPageId)) {
    statesByHistory.set(historyPageId, {
      historyPageId,
      taskId: '',
      status: 'processing',
      progressPercent: 0,
      progressMessage: null,
      errorMessage: [],
    })
  }
}

export function getLiveRecognitionHistoryPageId(pageId: string): number | null {
  return pageToHistory.get(pageId) ?? null
}

export function updateLiveRecognitionPage(
  pageId: string,
  patch: Partial<Omit<LiveRecognitionState, 'historyPageId'>>,
): void {
  const historyPageId = pageToHistory.get(pageId)
  if (!historyPageId) return
  const current = statesByHistory.get(historyPageId) ?? {
    historyPageId,
    taskId: '',
    status: 'processing' as TaskPageStatus,
    progressPercent: 0,
    progressMessage: null,
    errorMessage: [],
  }
  statesByHistory.set(historyPageId, { ...current, ...patch })
}

export function clearLiveRecognitionPage(pageId: string): void {
  const historyPageId = pageToHistory.get(pageId)
  pageToHistory.delete(pageId)
  if (historyPageId) {
    statesByHistory.delete(historyPageId)
  }
}

export function liveRecognitionTaskPatch(
  historyPageId: number,
  historyStatus: string,
): Partial<Pick<TaskPageInput, 'taskId' | 'status' | 'taskProgressStatus' | 'progressPercent' | 'progressMessage' | 'errorMessage'>> {
  if (historyStatus !== 'processing' && historyStatus !== 'pending') return {}
  const state = statesByHistory.get(historyPageId)
  if (!state) return {}
  const patch: Partial<Pick<TaskPageInput, 'taskId' | 'status' | 'taskProgressStatus' | 'progressPercent' | 'progressMessage' | 'errorMessage'>> = {
    status: state.status,
    progressPercent: state.progressPercent,
    progressMessage: state.progressMessage,
    errorMessage: state.errorMessage,
  }
  if (state.taskProgressStatus !== undefined) patch.taskProgressStatus = state.taskProgressStatus
  if (state.taskId) patch.taskId = state.taskId
  return patch
}
