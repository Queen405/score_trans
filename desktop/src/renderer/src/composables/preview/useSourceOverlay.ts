import { computed, onUnmounted, ref, watch } from 'vue'
import { fetchFileBlob } from '../../api/client'
import { recognitionApi } from '../../api/recognition'
import type { SourceMarkerProps } from '../useSourceMarkers'
import type { Ref } from 'vue'

interface SourceOverlayOptions {
  props: SourceMarkerProps
  isImage: Ref<boolean>
}

/** 跟踪当前原图和识别任务，只保留当前叠加层的资源地址。 */
export function useSourceOverlay({ props, isImage }: SourceOverlayOptions) {
  const overlayImgUrl = ref('')
  let overlaySourceId = ''
  let overlayTaskId = ''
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

      if (overlayImgUrl.value && (!enabled || overlaySourceId !== sourceId || overlayTaskId !== taskId)) {
        URL.revokeObjectURL(overlayImgUrl.value)
        overlayImgUrl.value = ''
      }
      if (!enabled) return

      const result = taskId && eventId !== undefined
        ? await recognitionApi.overlay(taskId, eventId, controller.signal)
        : await fetchFileBlob(fileId, controller.signal)
      if (controller.signal.aborted || result.error) return
      if (overlayImgUrl.value) URL.revokeObjectURL(overlayImgUrl.value)
      overlaySourceId = sourceId
      overlayTaskId = taskId
      overlayImgUrl.value = URL.createObjectURL(result.data)
    },
    { immediate: true },
  )

  onUnmounted(() => {
    if (overlayImgUrl.value) URL.revokeObjectURL(overlayImgUrl.value)
  })

  return { overlayImgUrl, canShowOverlay }
}
