<template>
  <div
    class="page-navigator"
    :title="description"
  >
    <button
      type="button"
      :disabled="index === 0"
      :aria-label="t('convert.layout.previousPage')"
      :title="t('convert.layout.previousPage')"
      @click="jump(pages[index - 1])"
    >
      <n-icon
        :component="ChevronBackOutline"
        :size="15"
      />
    </button>
    <PageNumberInput
      ref="field"
      prefix="P"
      shortcuts="Control+G Meta+G"
      :page="pages[index].pageNumber"
      :label="t('components.jianpuEditor.sourcePage')"
      :invalid="!target"
      :description="description"
      @preview="draft = $event"
      @confirm="jump(target)"
      @step="jump(pages[index + $event])"
    />
    <span class="page-total">/ {{ pages.length }}</span>
    <button
      type="button"
      :disabled="index === pages.length - 1"
      :aria-label="t('convert.layout.nextPage')"
      :title="t('convert.layout.nextPage')"
      @click="jump(pages[index + 1])"
    >
      <n-icon
        :component="ChevronForwardOutline"
        :size="15"
      />
    </button>
    <span
      class="measure-range"
      :class="{ invalid: !target }"
      :aria-label="range.label"
      role="status"
    >
      <span class="full">{{ range.label }}</span>
      <span class="compact">{{ range.short }}</span>
    </span>
  </div>
</template>

<script setup lang="ts">
import { ChevronBackOutline, ChevronForwardOutline } from '@vicons/ionicons5'
import { NIcon } from 'naive-ui'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { t } from '../i18n'
import PageNumberInput from './PageNumberInput.vue'
import type { JianpuPageSummary } from '../utils/jianpuMeasureIndex'

const props = defineProps<{ pages: JianpuPageSummary[]; index: number }>()
const emit = defineEmits<{ jump: [markerLineIndex: number] }>()
const field = ref<InstanceType<typeof PageNumberInput>>()
const draft = ref<number | null>(null)

// 直接输入按 P 标记查找。前后翻页沿用源码顺序，允许页码不连续。
const target = computed(() => {
  if (draft.value === null) return props.pages[props.index]
  return props.pages.find(page => page.pageNumber === draft.value)
})
const range = computed(() => {
  if (!target.value) return { label: t('components.pageNumber.invalidPage'), short: '!' }
  const { firstMeasureNumber: first, lastMeasureNumber: last } = target.value
  if (last === null) return { label: '—', short: '—' }
  if (first === last) {
    return { label: t('components.jianpuEditor.singleMeasure', { n: first }), short: String(first) }
  }
  const short = `${first}–${last}`
  return { label: t('components.jianpuEditor.measureRange', { range: short }), short }
})
const description = computed(() => {
  const page = target.value
  if (!page) return range.value.label
  const label = `P${page.pageNumber} / ${props.pages.length}`
  return [label, range.value.label, page.inputFileName].filter(Boolean).join(' · ')
})

function jump(page?: JianpuPageSummary): void {
  if (page) emit('jump', page.markerLineIndex)
}

function onShortcut(event: KeyboardEvent): void {
  if (event.defaultPrevented || event.isComposing || event.altKey || event.shiftKey) return
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'g') return
  if (document.querySelector('[aria-modal="true"]')) return
  if (field.value?.focus()) event.preventDefault()
}

onMounted(() => window.addEventListener('keydown', onShortcut))
onUnmounted(() => window.removeEventListener('keydown', onShortcut))
</script>

<style scoped src="../styles/EditorPageNavigator.css"></style>
