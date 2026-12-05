import { ref } from 'vue'
import { t } from '../i18n'
import { renderApi } from '../api/render'
import type {
  LiveJianpuDocumentRequest,
  LiveJianpuDocumentResponse,
} from '../models/types'
import type { ApiResult } from '../api/client'
import { createRequestEpoch } from '../utils/asyncCoordination'
import { isRenderAborted } from '../utils/renderAbort'

interface DocumentPreviewInput {
  documentId: string | null
  enabled: boolean
  request: LiveJianpuDocumentRequest
}

type DocumentRequest = (
  request: LiveJianpuDocumentRequest,
  signal: AbortSignal,
) => Promise<ApiResult<LiveJianpuDocumentResponse>>

export function useLiveJianpuDocument(
  request: DocumentRequest = renderApi.liveJianpuDocument,
) {
  const document = ref<LiveJianpuDocumentResponse | null>(null)
  const error = ref('')
  const loading = ref(false)
  const epoch = createRequestEpoch()
  let timer: ReturnType<typeof setTimeout> | null = null
  let controller: AbortController | null = null
  let documentId: string | null | undefined
  let disposed = false

  function invalidate(): void {
    epoch.invalidate()
    if (timer !== null) clearTimeout(timer)
    timer = null
    controller?.abort()
    controller = null
  }

  function clear(): void {
    document.value = null
    error.value = ''
    loading.value = false
  }

  function update(input: DocumentPreviewInput): void {
    if (disposed) return
    invalidate()
    if (input.documentId !== documentId) clear()
    documentId = input.documentId
    if (!input.enabled || !input.request.jianpu_text.trim()) {
      clear()
      return
    }
    const generation = epoch.begin()
    const snapshot = { ...input.request }
    error.value = ''
    loading.value = true
    timer = setTimeout(() => {
      timer = null
      const activeController = new AbortController()
      controller = activeController
      void run(snapshot, activeController, generation)
    }, 160)
  }

  async function run(
    snapshot: LiveJianpuDocumentRequest,
    activeController: AbortController,
    generation: number,
  ): Promise<void> {
    try {
      const result = await request(snapshot, activeController.signal)
      if (!epoch.isCurrent(generation)) return
      if (result.data) {
        document.value = result.data
        error.value = ''
      } else if (result.error && !isRenderAborted(result.error)) {
        error.value = result.error.message
      }
    } catch (cause) {
      if (epoch.isCurrent(generation) && !isRenderAborted(cause)) {
        error.value = cause instanceof Error
          ? cause.message
          : t('runtime.preview.liveFailed')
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

  return { document, error, loading, update, dispose }
}
