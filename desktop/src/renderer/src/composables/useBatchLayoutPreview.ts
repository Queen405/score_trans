import { ref } from 'vue'
import { t } from '../i18n'
import { renderApi } from '../api/render'
import type { ApiResult } from '../api/client'
import type { BatchRenderRequest, BatchRenderResponse } from '../models/types'
import { createRequestEpoch } from '../utils/asyncCoordination'
import { isRenderAborted } from '../utils/renderAbort'

interface BatchLayoutPreviewInput {
  sessionId: string | null
  enabled: boolean
  request: BatchRenderRequest
}

type PreviewRequest = (
  request: BatchRenderRequest,
  signal: AbortSignal,
) => Promise<ApiResult<BatchRenderResponse>>

export function useBatchLayoutPreview(
  request: PreviewRequest = renderApi.batchA4,
) {
  const response = ref<BatchRenderResponse | null>(null)
  const successfulRequest = ref<BatchRenderRequest | null>(null)
  const error = ref('')
  const loading = ref(false)
  const epoch = createRequestEpoch()
  let timer: ReturnType<typeof setTimeout> | null = null
  let controller: AbortController | null = null
  let sessionId: string | null | undefined
  let disposed = false

  function invalidate(): void {
    epoch.invalidate()
    if (timer !== null) clearTimeout(timer)
    timer = null
    controller?.abort()
    controller = null
  }

  function clear(): void {
    response.value = null
    successfulRequest.value = null
    error.value = ''
    loading.value = false
  }

  function update(input: BatchLayoutPreviewInput): void {
    if (disposed) return
    invalidate()
    if (input.sessionId !== sessionId) clear()
    sessionId = input.sessionId
    if (!input.enabled || !input.sessionId || !input.request.pages.length) {
      clear()
      return
    }

    const generation = epoch.begin()
    const snapshot = JSON.parse(JSON.stringify(input.request)) as BatchRenderRequest
    error.value = ''
    loading.value = true
    timer = setTimeout(() => {
      timer = null
      const activeController = new AbortController()
      controller = activeController
      void run(snapshot, activeController, generation)
    }, 200)
  }

  async function run(
    snapshot: BatchRenderRequest,
    activeController: AbortController,
    generation: number,
  ): Promise<void> {
    try {
      const result = await request(snapshot, activeController.signal)
      if (!epoch.isCurrent(generation)) return
      if (result.data) {
        response.value = result.data
        successfulRequest.value = snapshot
        error.value = ''
      } else if (result.error && !isRenderAborted(result.error)) {
        error.value = result.error.message
      }
    } catch (cause) {
      if (epoch.isCurrent(generation) && !isRenderAborted(cause)) {
        error.value = cause instanceof Error ? cause.message : t('convert.layout.previewFailed')
      }
    } finally {
      if (epoch.isCurrent(generation)) {
        loading.value = false
        controller = null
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
