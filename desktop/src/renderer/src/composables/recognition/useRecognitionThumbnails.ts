import { onUnmounted, ref, watch } from 'vue'
import { useWorkspaceStore } from '../../stores/workspace'
import { fetchImageThumbnailBlob, fetchPdfPageBlob } from '../../api/client'
import { isPreviewable } from '../../utils/recognitionResults'

/** 只让可见卡片和前后一行持有位图，隐藏列表时释放所有预览。 */
function useVisibleCards(props: { readonly active: boolean }) {
  const store = useWorkspaceStore()
  const uploadsList = ref<HTMLElement>()
  const visible = ref(new Set<string>())
  watch(
    [uploadsList, () => props.active, () => store.recognitionPages.map(page => page.id).join('|')],
    ([root, active], _, onCleanup) => {
      if (!root || !active) {
        visible.value.clear()
        return
      }
      let disposed = false
      const observer = new IntersectionObserver(entries => {
        if (disposed) return
        for (const entry of entries) {
          const id = entry.target.getAttribute('data-page-id')
          if (!id) continue
          if (entry.isIntersecting) visible.value.add(id)
          else visible.value.delete(id)
        }
      }, { root, rootMargin: '180px 0px' })
      const cards = root.querySelectorAll<HTMLElement>('[data-page-id]')
      const ids = new Set(Array.from(cards, card => card.dataset.pageId))
      for (const id of visible.value) if (!ids.has(id)) visible.value.delete(id)
      cards.forEach(card => observer.observe(card))
      onCleanup(() => {
        disposed = true
        observer.disconnect()
      })
    },
    { flush: 'post' },
  )
  return { uploadsList, visible }
}

export function useRecognitionThumbnails(props: { readonly active: boolean }) {
  const store = useWorkspaceStore()
  const { uploadsList, visible } = useVisibleCards(props)

  const previewUrls = ref<Record<string, string>>({})

  watch(
    () => props.active
      ? [...new Set(
        store.recognitionPages
          .filter((page) => visible.value.has(page.id) && page.inputFileId && isPreviewable(page.inputFileName))
          .map((page) => page.inputFileId),
      )].join('|')
      : '',
    async (joinedFileIds, _previous, onCleanup) => {
      const controller = new AbortController()
      onCleanup(() => controller.abort())
      const fileIds = new Set(joinedFileIds ? joinedFileIds.split('|') : [])
      prunePreviewUrls(previewUrls.value, fileIds)
      if (!joinedFileIds) return

      const pdfIds = new Set(store.recognitionPages.filter(page => /\.pdf$/i.test(page.inputFileName))
        .map(page => page.inputFileId))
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

  onUnmounted(() => prunePreviewUrls(previewUrls.value, new Set()))

  return { uploadsList, previewUrls }
}

function prunePreviewUrls(urls: Record<string, string>, keep: ReadonlySet<string>): void {
  for (const [fileId, url] of Object.entries(urls)) {
    if (keep.has(fileId)) continue
    URL.revokeObjectURL(url)
    delete urls[fileId]
  }
}
