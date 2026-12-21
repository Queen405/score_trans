import type { TaskPage } from '../models/workspace'

export type RecognitionProgress = Pick<TaskPage,
  'taskId' | 'status' | 'taskProgressStatus' | 'progressPercent' | 'progressMessage' | 'errorMessage'
>

function emptyProgress(): RecognitionProgress {
  return { taskId: '', status: 'processing', progressPercent: 0, progressMessage: null, errorMessage: [] }
}

const pageToHistory = new Map<string, number>()
const statesByHistory = new Map<number, RecognitionProgress>()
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
    statesByHistory.set(historyPageId, emptyProgress())
  }
}

export function getLiveRecognitionHistoryPageId(pageId: string): number | null {
  return pageToHistory.get(pageId) ?? null
}

export function updateLiveRecognitionPage(
  pageId: string,
  patch: Partial<RecognitionProgress>,
): void {
  const historyPageId = pageToHistory.get(pageId)
  if (!historyPageId) return
  const current = statesByHistory.get(historyPageId) ?? emptyProgress()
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
): Partial<RecognitionProgress> {
  if (historyStatus !== 'processing' && historyStatus !== 'pending') return {}
  const state = statesByHistory.get(historyPageId)
  if (!state) return {}
  const patch: Partial<RecognitionProgress> = {
    status: state.status,
    progressPercent: state.progressPercent,
    progressMessage: state.progressMessage,
    errorMessage: state.errorMessage,
  }
  if (state.taskProgressStatus !== undefined) patch.taskProgressStatus = state.taskProgressStatus
  if (state.taskId) patch.taskId = state.taskId
  return patch
}
