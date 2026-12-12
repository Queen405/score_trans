import { computed, onUnmounted, ref, watch } from 'vue'
import { fetchPdfPageBlob } from '../../api/client'
import type { useZoomPan } from '../useZoomPan'
import { pdfPreviewTargetWidth } from '../../utils/pdfPreview'
import type { SourceMarkerProps } from '../useSourceMarkers'
import type { Ref } from 'vue'

interface PdfPreviewOptions {
  props: SourceMarkerProps
  imgW: Ref<number>
  zp: ReturnType<typeof useZoomPan>
}

/** 按原文档、页码、旋转角和像素宽度缓存 PDF 位图，换源时统一释放。 */
export function usePdfPreview({ props, imgW, zp }: PdfPreviewOptions) {
  const pdfPreviewUrl = ref('')
  const hasPdfSource = computed(() => (
    !!props.sourceDocumentFileId
    && (props.sourcePageIndex ?? -1) >= 0
    && /\.pdf$/i.test(props.sourceDocumentName ?? '')
  ))

  interface PdfPreviewCacheEntry {
    url: string
    pixels: number
  }

  const PDF_PREVIEW_DEBOUNCE_MS = 180
  const PDF_PREVIEW_CACHE_MAX_PIXELS = 32_000_000
  const pdfPreviewCache = new Map<string, PdfPreviewCacheEntry>()
  let pdfPreviewTimer: number | undefined
  let pdfPreviewController: AbortController | null = null
  let pdfPreviewRequestSeq = 0

  function clearPdfPreviewCache(): void {
    pdfPreviewRequestSeq += 1
    if (pdfPreviewTimer !== undefined) window.clearTimeout(pdfPreviewTimer)
    pdfPreviewTimer = undefined
    pdfPreviewController?.abort()
    pdfPreviewController = null
    for (const entry of pdfPreviewCache.values()) URL.revokeObjectURL(entry.url)
    pdfPreviewCache.clear()
    pdfPreviewUrl.value = ''
  }

  function trimPdfPreviewCache(): void {
    let pixels = [...pdfPreviewCache.values()].reduce((sum, entry) => sum + entry.pixels, 0)
    for (const [key, entry] of pdfPreviewCache) {
      if (pixels <= PDF_PREVIEW_CACHE_MAX_PIXELS || pdfPreviewCache.size <= 1) break
      if (entry.url === pdfPreviewUrl.value) continue
      pdfPreviewCache.delete(key)
      URL.revokeObjectURL(entry.url)
      pixels -= entry.pixels
    }
  }

  async function loadPdfPreview(targetWidth: number): Promise<void> {
    const sourceId = props.sourceDocumentFileId
    const pageIndex = props.sourcePageIndex ?? -1
    const rotation = props.sourceRotation ?? 0
    if (!sourceId || pageIndex < 0) return
    const seq = ++pdfPreviewRequestSeq
    pdfPreviewController?.abort()
    const key = `${sourceId}:${pageIndex}:${rotation}:${targetWidth}`
    const cached = pdfPreviewCache.get(key)
    if (cached) {
      pdfPreviewCache.delete(key)
      pdfPreviewCache.set(key, cached)
      pdfPreviewUrl.value = cached.url
      return
    }

    const controller = new AbortController()
    pdfPreviewController = controller
    const result = await fetchPdfPageBlob(sourceId, {
      pageIndex,
      targetWidth,
      rotation,
    }, controller.signal)
    if (seq !== pdfPreviewRequestSeq || result.error) return
    const url = URL.createObjectURL(result.data)
    pdfPreviewCache.set(key, { url, pixels: targetWidth * targetWidth * 2 })
    pdfPreviewUrl.value = url
    trimPdfPreviewCache()
  }

  function schedulePdfPreview(): void {
    if (!hasPdfSource.value || imgW.value <= 0 || zp.scale.value <= 0) return
    if (pdfPreviewTimer !== undefined) window.clearTimeout(pdfPreviewTimer)
    const targetWidth = pdfPreviewTargetWidth(
      imgW.value,
      zp.scale.value,
      window.devicePixelRatio || 1,
    )
    pdfPreviewTimer = window.setTimeout(() => {
      pdfPreviewTimer = undefined
      void loadPdfPreview(targetWidth)
    }, PDF_PREVIEW_DEBOUNCE_MS)
  }

  watch(
    () => [
      props.fileId,
      props.sourceDocumentFileId ?? '',
      props.sourceDocumentName ?? '',
      props.sourcePageIndex ?? -1,
      props.sourceRotation ?? 0,
    ] as const,
    clearPdfPreviewCache,
  )

  watch(
    () => [
      hasPdfSource.value,
      props.sourceDocumentFileId ?? '',
      props.sourcePageIndex ?? -1,
      props.sourceRotation ?? 0,
      imgW.value,
      zp.scale.value,
    ] as const,
    schedulePdfPreview,
    { flush: 'post' },
  )

  onUnmounted(clearPdfPreviewCache)

  return { pdfPreviewUrl, hasPdfSource }
}
