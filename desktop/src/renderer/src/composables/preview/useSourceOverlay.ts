import { computed, onUnmounted, ref, watch } from 'vue'
import { fetchFileBlob } from '../../api/client'
import { recognitionApi } from '../../api/recognition'
import type { SourceMarkerProps } from '../useSourceMarkers'
import type { Ref } from 'vue'

interface SourceOverlayOptions {
  props: SourceMarkerProps
  isImage: Ref<boolean>
}

function useOverlayResource() {
  const overlayImgUrl = ref('')
  const overlayBlob = ref<Blob>()
  function clear() {
    if (overlayImgUrl.value) URL.revokeObjectURL(overlayImgUrl.value)
    overlayImgUrl.value = ''
    overlayBlob.value = undefined
  }
  onUnmounted(clear)
  return { overlayImgUrl, overlayBlob, clear }
}

/** 跟踪当前原图和识别任务，只保留当前叠加层的资源地址。 */
export function useSourceOverlay({ props, isImage }: SourceOverlayOptions) {
  const { overlayImgUrl, overlayBlob, clear } = useOverlayResource()
  let loadedKey = ''
  const hasOverlay = computed(() => !!(props.overlayFileId || props.liveOverlay))
  const canShowOverlay = computed(() => hasOverlay.value && isImage.value)

  watch(
    [
      () => props.overlayFileId ?? '',
      () => props.liveOverlay?.taskId ?? '',
      () => props.liveOverlay?.eventId,
      canShowOverlay,
      () => props.fileId,
    ] as const,
    async ([fileId, taskId, eventId, enabled, sourceId], _previous, onCleanup) => {
      const controller = new AbortController()
      onCleanup(() => controller.abort())

      // 同一实时任务的连续帧可沿用上一帧，静态叠加图更换时立即失效。
      const key = JSON.stringify([sourceId, taskId, fileId])
      if (!enabled || loadedKey !== key) clear()
      if (!enabled) return

      const result = taskId && eventId !== undefined
        ? await recognitionApi.overlay(taskId, eventId, controller.signal)
        : await fetchFileBlob(fileId, controller.signal)
      if (controller.signal.aborted || result.error) return
      if (overlayImgUrl.value) URL.revokeObjectURL(overlayImgUrl.value)
      loadedKey = key
      overlayBlob.value = result.data
      overlayImgUrl.value = URL.createObjectURL(result.data)
    },
    { immediate: true },
  )

  return { overlayImgUrl, overlayBlob, canShowOverlay }
}
