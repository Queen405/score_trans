export type TaskEventDisposition = 'progress' | 'completed' | 'failed'

export function taskEventDisposition(status: string): TaskEventDisposition {
  if (status === 'completed') return 'completed'
  if (status === 'failed') return 'failed'
  return 'progress'
}

export function dispatchTaskProgress<T extends { status: string }>(
  event: T,
  onProgress?: (event: T) => void,
): TaskEventDisposition {
  const disposition = taskEventDisposition(event.status)
  if (disposition !== 'progress') return disposition
  onProgress?.(event)
  return disposition
}

interface VersionedTaskEvent {
  status: string
  updated_at: number
}

/** 轮询和重连可能带回旧状态。终态只接收一次，普通进度只接受更新的版本。 */
export function advancesTask(previous: VersionedTaskEvent | undefined, next: VersionedTaskEvent): boolean {
  if (!previous) return true
  if (taskEventDisposition(previous.status) !== 'progress') return false
  return taskEventDisposition(next.status) !== 'progress' || next.updated_at > previous.updated_at
}
