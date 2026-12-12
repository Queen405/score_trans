<template>
  <section
    class="sv-sheet-scroll"
    :aria-label="t('settings.view.previewTitle')"
    :aria-busy="loading"
  >
    <div
      v-if="error"
      class="sv-render-error"
      role="alert"
    >
      {{ error }}
      <button
        type="button"
        class="sv-action"
        @click="revision++"
      >
        {{ t('settings.view.reload') }}
      </button>
    </div>
    <div
      v-if="loading && !pages.length"
      class="sv-loading"
    >
      <NSpin size="small" />
      {{ t('settings.view.rendering') }}
    </div>
    <button
      v-for="(url, index) in pages"
      :key="index"
      type="button"
      class="sv-paper"
      :aria-label="t('settings.view.zoom') + ' ' + (index + 1)"
      :title="t('settings.view.zoom')"
      @click="zoom(index)"
    >
      <img
        :src="url"
        :alt="t('settings.view.previewTitle')"
      >
      <span
        class="sv-paper-margins"
        :style="{ inset: margins }"
      />
    </button>
    <dialog
      ref="reader"
      class="sv-zoom"
      :aria-label="t('settings.view.zoom')"
      @click.self="reader?.close()"
    >
      <button
        type="button"
        class="sv-icon-button"
        :aria-label="t('common.action.close')"
        @click="reader?.close()"
      >
        <NIcon :component="CloseOutline" />
      </button>
      <img
        v-if="pages[pageIndex]"
        :src="pages[pageIndex]"
        :alt="t('settings.view.previewTitle')"
      >
    </dialog>
  </section>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { NIcon, NSpin } from 'naive-ui'
import { CloseOutline } from '@vicons/ionicons5'
import { fetchFileBlob, requireData } from '../../api/client'
import { renderApi } from '../../api/render'
import { useSettingsStore } from '../../stores/settings'
import type { JianpuLayoutConfig } from '../../utils/jianpuLayout'
import { layoutExample } from './layoutExample'
import { useSettingsText } from './useSettingsText'

const props = defineProps<{ layout: JianpuLayoutConfig }>()
const { draft } = useSettingsStore()
const t = useSettingsText()
const pages = ref<string[]>([])
const loading = ref(false)
const error = ref('')
const revision = ref(0)
const pageIndex = ref(0)
const reader = ref<InstanceType<typeof window.HTMLDialogElement>>()
const margins = computed(() => {
  const layout = props.layout
  return [
    layout.jianpu_margin_top_mm / 297, layout.jianpu_margin_right_mm / 210,
    layout.jianpu_margin_bottom_mm / 297, layout.jianpu_margin_left_mm / 210,
  ].map(value => value * 100 + '%').join(' ')
})

function zoom(index: number) {
  pageIndex.value = index
  reader.value?.showModal()
}

function release() {
  pages.value.forEach(url => URL.revokeObjectURL(url))
}

// Keep the last complete frame while dragging. The example never uses workspace pages.
watch([() => props.layout, () => draft.locale, () => draft.measureNumberMode, revision],
  ([layout, language, measureMode], _, onCleanup) => {
    const controller = new AbortController()
    const { signal } = controller
    loading.value = true
    error.value = ''
    const timer = setTimeout(async () => {
      try {
        const result = await requireData(renderApi.batchA4({
          ...layout,
          pages: [{ jianpu_text: layoutExample(language === 'en-US') }],
          title: t('settings.view.previewTitle'),
          measure_number_mode: measureMode,
        }, signal))
        if (signal.aborted) return
        const blobs = await Promise.all(result.pages.map(async page =>
          requireData(fetchFileBlob(page.svg_file_id, signal))))
        if (signal.aborted) return
        release()
        pages.value = blobs.map(blob => URL.createObjectURL(blob))
        pageIndex.value = Math.min(pageIndex.value, Math.max(0, pages.value.length - 1))
      } catch (cause) {
        if (!signal.aborted) error.value = cause instanceof Error ? cause.message : t('convert.layout.previewFailed')
      } finally {
        if (!signal.aborted) loading.value = false
      }
    }, 230)
    onCleanup(() => {
      clearTimeout(timer)
      controller.abort()
    })
  }, { immediate: true })

onUnmounted(release)
</script>

<style scoped>
.sv-sheet-scroll { flex: 1; overflow: auto; min-height: 0; padding: 21px; }
.sv-loading, .sv-render-error { display: flex; align-items: center; gap: 10px; font-size: 13px; padding: 12px 0; }
.sv-render-error { color: var(--danger); flex-wrap: wrap; }
.sv-paper {
  display: block;
  width: 100%;
  position: relative;
  border: 1px solid var(--sv-edge);
  box-shadow: 0 1px 4px #05101b0d;
  background: white;
  cursor: zoom-in;
}
.sv-paper + .sv-paper { margin-top: 18px; }
.sv-paper img, .sv-zoom img { width: 100%; display: block; }
.sv-paper-margins { position: absolute; border: 1px dashed #88b0d980; pointer-events: none; }
.sv-zoom {
  width: min(900px, 92vw);
  max-height: 91vh;
  margin: auto;
  padding: 0;
  overflow: auto;
  background: white;
  border: 1px solid var(--sv-edge);
  border-radius: 5px;
}
.sv-zoom::backdrop { background: #161f2b66; }
.sv-zoom .sv-icon-button { position: sticky; top: 6px; float: right; margin: 6px 6px -34px 0; background: var(--bg-base); }
</style>
