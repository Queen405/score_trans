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
    <label
      class="page-field"
      :class="{ invalid: !target }"
      :title="fieldHint"
    >
      <span aria-hidden="true">P</span>
      <input
        ref="field"
        type="text"
        inputmode="numeric"
        pattern="[0-9]*"
        autocomplete="off"
        spellcheck="false"
        :value="draft ?? pages[index].pageNumber"
        :aria-label="t('components.jianpuEditor.sourcePage')"
        aria-keyshortcuts="Control+G Meta+G"
        :aria-invalid="!target"
        @input="onInput"
        @compositionend="onInput"
        @focus="field?.select()"
        @keydown="onFieldKey"
        @blur="draft = null"
      >
    </label>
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
import type { JianpuPageSummary } from '../utils/jianpuMeasureIndex'

const props = defineProps<{ pages: JianpuPageSummary[]; index: number }>()
const emit = defineEmits<{ jump: [markerLineIndex: number] }>()
const field = ref<HTMLInputElement>()
const draft = ref<string | null>(null)

// 直接输入按 P 标记查找。前后翻页沿用源码顺序，允许页码不连续。
const target = computed(() => {
  if (draft.value === null) return props.pages[props.index]
  if (!/^\d+$/.test(draft.value)) return undefined
  const number = Number(draft.value)
  return props.pages.find(page => page.pageNumber === number)
})
const range = computed(() => {
  if (!target.value) return { label: t('components.jianpuEditor.invalidPage'), short: '!' }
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
const fieldHint = computed(() => [t('components.jianpuEditor.jumpToPage'), description.value].join('\n'))

function onInput(event: Event): void {
  if ('isComposing' in event && event.isComposing) return
  draft.value = (event.target as HTMLInputElement).value.normalize('NFKC').trim()
}

function onFieldKey(event: KeyboardEvent): void {
  // 选词时方向键、回车和 Esc 都交给输入法，避免提前改变编辑器选区。
  if (event.isComposing || !['Enter', 'Escape', 'ArrowUp', 'ArrowDown'].includes(event.key)) return
  event.preventDefault()
  event.stopPropagation()
  if (event.key === 'Escape') field.value?.blur()
  else if (event.key === 'Enter') jump(target.value)
  else jump(props.pages[props.index + (event.key === 'ArrowUp' ? -1 : 1)])
}

function jump(page?: JianpuPageSummary): void {
  if (!page) {
    field.value?.select()
    return
  }
  draft.value = null
  emit('jump', page.markerLineIndex)
}

function onShortcut(event: KeyboardEvent): void {
  if (event.defaultPrevented || event.isComposing || event.altKey || event.shiftKey) return
  if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'g') return
  if (!field.value?.getClientRects().length || document.querySelector('[aria-modal="true"]')) return
  event.preventDefault()
  field.value.focus({ preventScroll: true })
  field.value.select()
}

onMounted(() => window.addEventListener('keydown', onShortcut))
onUnmounted(() => window.removeEventListener('keydown', onShortcut))
</script>

<style scoped src="../styles/EditorPageNavigator.css"></style>
