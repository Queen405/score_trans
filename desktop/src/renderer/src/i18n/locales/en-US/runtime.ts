import type zhRuntime from '../zh-CN/runtime'

const runtime: typeof zhRuntime = {
  history: {
    defaultLabel: 'History',
  },
  preview: {
    liveFailed: 'Live preview failed',
  },
  render: {
    requestExpired: 'Render request expired',
  },
  api: {
    networkError: 'Network error',
    streamCancelled: 'Task progress stream cancelled',
    progressCallbackFailed: 'Task progress callback failed',
    taskMissing: 'Task not found or expired. Please recognize it again.',
    taskFailed: 'Task failed',
    queryStatusUnavailable: 'Cannot query task status',
    streamUnsupported: 'This browser does not support streaming responses',
    streamInterrupted: 'Task progress stream interrupted, falling back to polling',
  },
}

export default runtime
