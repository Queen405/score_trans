import { onScopeDispose, ref, watch } from 'vue'
import { fetchFileBlob, requireData } from '../../api/client'
import { renderApi } from '../../api/render'
import type { BatchRenderRequest } from '../../models/contracts'
import { useSettingsStore } from '../../stores/settings'
import type { JianpuLayoutConfig } from '../../utils/jianpuLayout'
import { layoutExample } from './layoutExample'
import { useSettingsText } from './useSettingsText'

async function loadPages(request: BatchRenderRequest, signal: AbortSignal): Promise<Blob[]> {
  const result = await requireData(renderApi.batchA4(request, signal))
  if (signal.aborted) return []
  return Promise.all(result.pages.map(page => requireData(fetchFileBlob(page.svg_file_id, signal))))
}

/** 拖动参数时保留上一轮完整画面。新页全部可用后一起替换，避免显示半组结果。 */
export function useLayoutPreview(props: { layout: JianpuLayoutConfig }) {
  const { draft } = useSettingsStore()
  const t = useSettingsText()
  const pages = ref<string[]>([])
  const pageIndex = ref(0)
  const loading = ref(false)
  const error = ref('')
  const revision = ref(0)
  const release = () => pages.value.forEach(url => URL.revokeObjectURL(url))

  watch([() => props.layout, () => draft.locale, () => draft.measureNumberMode, () => draft.targetKey, () => draft.polyphonyMode, revision],
    ([layout, language, measureMode, targetKey, polyphonyMode], _, onCleanup) => {
      const controller = new AbortController()
      const { signal } = controller
      loading.value = true
      error.value = ''
      const timer = setTimeout(async () => {
        try {
          const blobs = await loadPages({
            ...layout, pages: [{ jianpu_text: layoutExample(language === 'en-US') }],
            title: t('settings.view.previewTitle'), measure_number_mode: measureMode,
            target_key: targetKey, polyphony_mode: polyphonyMode,
          }, signal)
          if (signal.aborted) return
          const next = blobs.map(blob => URL.createObjectURL(blob))
          release()
          pages.value = next
          pageIndex.value = Math.min(pageIndex.value, Math.max(0, next.length - 1))
        } catch (cause) {
          if (!signal.aborted) error.value = cause instanceof Error ? cause.message : t('convert.layout.previewFailed')
        } finally {
          if (!signal.aborted) loading.value = false
        }
      }, 230)
      onCleanup(() => { clearTimeout(timer); controller.abort() })
    }, { immediate: true })

  onScopeDispose(release)
  return { pages, pageIndex, loading, error, revision }
}
