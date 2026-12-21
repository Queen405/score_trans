import { notice, errorNotice } from '../../i18n/notice'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { fetchFileBlob } from '../../api/client'
import { t } from '../../i18n'
import { useMessage } from 'naive-ui'
import type { useZoomPan } from '../useZoomPan'
import { useSettingsStore } from '../../stores/settings'
import { useLogStore } from '../../stores/log'
import type { SourceMarkerProps } from '../useSourceMarkers'

interface SourceImageOptions {
  props: SourceMarkerProps
  zp: ReturnType<typeof useZoomPan>
}

/** 加载原谱位图并管理缩放绑定，切换文件时使上一次请求失效。 */
export function useSourceImage({ props, zp }: SourceImageOptions) {
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()

  const imgW = ref(0)
  const imgH = ref(0)
  const fileUrl = ref('')
  const showOverlay = ref(settings.showRecognitionOverlay)

  const pdfFitUrl = computed(() =>
    fileUrl.value ? `${fileUrl.value}#toolbar=0&navpanes=0&scrollbar=0&view=FitH` : '',
  )
  const extension = computed(() => props.fileName.split('.').pop()?.toLowerCase() ?? '')
  const isPdf = computed(() => extension.value === 'pdf')
  const isImage = computed(() => ['png', 'jpg', 'jpeg', 'tif', 'tiff', 'webp'].includes(extension.value))

  watch(fileUrl, (url) => {
    if (!url) return
    zp.unbind()
    zp.bind()
  }, { flush: 'post' })

  watch(
    () => props.fileId,
    async (fileId, _previous, onCleanup) => {
      showOverlay.value = settings.showRecognitionOverlay
      const controller = new AbortController()
      onCleanup(() => controller.abort())

      imgW.value = 0
      imgH.value = 0
      if (fileUrl.value) {
        URL.revokeObjectURL(fileUrl.value)
        fileUrl.value = ''
      }
      if (!fileId) return

      const result = await fetchFileBlob(fileId, controller.signal)
      if (controller.signal.aborted) return
      if (result.error) {
        // 切换页面/组件卸载触发的 abort 不算错误
        if (result.error.code === 'aborted') return
        const msg = errorNotice(result.error)
        log.addError(notice('components.originalPreview.sourceLoadFailedLog', { name: props.fileName, msg }))
        message.error(t('components.originalPreview.sourceLoadFailed', { msg }))
        return
      }
      fileUrl.value = URL.createObjectURL(result.data)
    },
    { immediate: true },
  )

  onMounted(() => {
    zp.bind()
  })
  onUnmounted(() => {
    zp.unbind()
    if (fileUrl.value) URL.revokeObjectURL(fileUrl.value)
  })

  return { imgW, imgH, fileUrl, showOverlay, pdfFitUrl, isPdf, isImage }
}
