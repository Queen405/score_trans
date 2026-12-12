import { onUnmounted, ref, watch } from 'vue'
import { useWorkspaceStore } from '../../stores/workspace'
import { fetchImageThumbnailBlob, fetchPdfPageBlob } from '../../api/client'
import { isPreviewable } from '../../utils/recognitionResults'

interface RecognitionThumbnailsOptions {
  props: { readonly active: boolean }
}

/** 只为当前可见批次保留缩略图，离开页面后取消请求并释放地址。 */
export function useRecognitionThumbnails({ props }: RecognitionThumbnailsOptions) {
  const store = useWorkspaceStore()

  const previewUrls = ref<Record<string, string>>({})

  function prunePreviewUrls(keep: ReadonlySet<string>): void {
    for (const [fileId, url] of Object.entries(previewUrls.value)) {
      if (keep.has(fileId)) continue
      URL.revokeObjectURL(url)
      delete previewUrls.value[fileId]
    }
  }

  watch(
    () => props.active
      ? [...new Set(
        store.currentBatchPages
          .filter((page) => page.inputFileId && isPreviewable(page.inputFileName))
          .map((page) => page.inputFileId),
      )].join('|')
      : '',
    async (joinedFileIds, _previous, onCleanup) => {
      const controller = new AbortController()
      onCleanup(() => controller.abort())
      const fileIds = new Set(joinedFileIds ? joinedFileIds.split('|') : [])
      prunePreviewUrls(fileIds)
      if (!joinedFileIds) return

      const pdfIds = new Set(
        store.currentBatchPages
          .filter((page) => /\.pdf$/i.test(page.inputFileName))
          .map((page) => page.inputFileId),
      )
      for (const fileId of fileIds) {
        if (previewUrls.value[fileId]) continue
        const result = pdfIds.has(fileId)
          ? await fetchPdfPageBlob(fileId, { pageIndex: 0, targetWidth: 480, rotation: 0 }, controller.signal)
          : await fetchImageThumbnailBlob(fileId, controller.signal)
        if (controller.signal.aborted) return
        if (!result.error) previewUrls.value[fileId] = URL.createObjectURL(result.data)
      }
    },
    { immediate: true },
  )

  onUnmounted(() => prunePreviewUrls(new Set()))

  return { previewUrls }
}
