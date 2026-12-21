import { ref } from 'vue'
import { t } from '../i18n'
import { renderApi } from '../api/render'
import type { ApiResult } from '../api/client'
import type { BatchRenderRequest, BatchRenderResponse } from '../models/types'
import { createRequestEpoch } from '../utils/asyncCoordination'
import { isRenderAborted } from '../utils/renderAbort'

export interface BatchLayoutPreviewInput {
  sessionId: string | null
  enabled: boolean
  request: BatchRenderRequest
}

type PreviewRequest = (
  request: BatchRenderRequest,
  signal: AbortSignal,
) => Promise<ApiResult<BatchRenderResponse>>

interface PendingPreview {
  request: BatchRenderRequest
  sessionId: string
}

export function useBatchLayoutPreview(
  request: PreviewRequest = renderApi.batchA4,
) {
  const response = ref<BatchRenderResponse | null>(null)
  const successfulRequest = ref<BatchRenderRequest | null>(null)
  const error = ref('')
  const loading = ref(false)
  const epoch = createRequestEpoch()
  let pending: PendingPreview | null = null
  let activeController: AbortController | null = null
  let sessionId: string | null | undefined
  let disposed = false

  function invalidate(): void {
    epoch.invalidate()
    pending = null
    activeController?.abort()
    activeController = null
    loading.value = false
  }

  function clear(): void {
    response.value = null
    successfulRequest.value = null
    error.value = ''
    loading.value = false
  }

  function update(input: BatchLayoutPreviewInput): void {
    if (disposed) return
    if (input.sessionId !== sessionId) {
      invalidate()
      clear()
    }
    sessionId = input.sessionId
    if (!input.enabled || !input.sessionId || !input.request.pages.length) {
      invalidate()
      clear()
      return
    }

    pending = {
      sessionId: input.sessionId,
      request: JSON.parse(JSON.stringify(input.request)) as BatchRenderRequest,
    }
    error.value = ''
    loading.value = true
    if (!activeController) void runNext()
  }

  async function runNext(): Promise<void> {
    if (disposed || activeController) return
    const next = pending
    pending = null
    if (!next || next.sessionId !== sessionId) {
      loading.value = false
      return
    }

    const controller = new AbortController()
    activeController = controller
    const generation = epoch.begin()
    try {
      const result = await request(next.request, controller.signal)
      if (!epoch.isCurrent(generation)) return
      if (result.data) {
        // Completed frames are shown even while a newer drag frame is pending.
        // The matching successfulRequest still prevents applying an obsolete draft.
        response.value = result.data
        successfulRequest.value = next.request
        error.value = ''
      } else if (result.error && !isRenderAborted(result.error) && !pending) {
        error.value = result.error.message
      }
    } catch (cause) {
      if (epoch.isCurrent(generation) && !isRenderAborted(cause) && !pending) {
        error.value = cause instanceof Error ? cause.message : t('convert.layout.previewFailed')
      }
    } finally {
      if (activeController === controller) activeController = null
      if (pending && !disposed) {
        void runNext()
      } else if (epoch.isCurrent(generation)) {
        loading.value = false
      }
    }
  }

  function dispose(): void {
    disposed = true
    invalidate()
    clear()
  }

  return {
    response,
    successfulRequest,
    error,
    loading,
    update,
    invalidate,
    clear,
    dispose,
  }
}
