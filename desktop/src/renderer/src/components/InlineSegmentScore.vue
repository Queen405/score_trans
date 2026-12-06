<template>
  <div
    ref="rootRef"
    class="inline-segment-score"
    :style="rootStyle"
  >
    <div
      ref="hostRef"
      class="inline-segment-svg"
      :class="{ 'is-measuring': !viewBox }"
      v-html="safeSvg"
    />
    <div
      v-if="overlayReady"
      class="inline-segment-overlay"
    >
      <template
        v-for="measure in measures"
        :key="measure.index"
      >
        <div
          v-if="measure.index === editingMeasureIndex"
          class="inline-measure-editor"
          :style="editorStyle(measure)"
          :title="t('components.jianpuInlineEditor.shortcut')"
          @focusout="handleEditorFocusOut"
        >
          <div class="inline-measure-editor-head">
            <span class="inline-measure-editor-title">
              {{ t('components.jianpuInlineEditor.measureEditorTitle', { n: measure.measure_number }) }}
            </span>
          </div>
          <textarea
            class="inline-textarea inline-measure-textarea"
            :value="draft"
            rows="1"
            spellcheck="false"
            @input="handleDraftInput"
            @keydown.esc.prevent="emit('cancel')"
            @keydown.ctrl.enter.prevent="emit('commit')"
            @keydown.meta.enter.prevent="emit('commit')"
          />
          <div class="inline-measure-editor-actions">
            <button
              type="button"
              class="inline-measure-action"
              @click="emit('cancel')"
            >
              {{ t('common.action.cancel') }}
            </button>
            <button
              type="button"
              class="inline-measure-action is-primary"
              @click="emit('commit')"
            >
              {{ t('components.jianpuInlineEditor.done') }}
            </button>
          </div>
        </div>

        <button
          v-else
          type="button"
          class="inline-measure-hit"
          :class="{ 'is-error': !!measure.error }"
          :style="hitStyle(measure)"
          :title="t('components.jianpuInlineEditor.editMeasure', { n: measure.measure_number })"
          :aria-label="t('components.jianpuInlineEditor.editMeasure', { n: measure.measure_number })"
          @click="emit('edit-measure', measure)"
        >
          <template v-if="measure.error">
            <span class="inline-measure-error-badge">#{{ measure.measure_number }}</span>
            <pre class="inline-measure-error-source">{{ measure.raw_text }}</pre>
            <span class="inline-measure-error-message">{{ measure.error.message }}</span>
          </template>
          <span
            v-else
            class="inline-measure-number"
          >#{{ measure.measure_number }}</span>
        </button>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { t } from '../i18n'
import type {
  LiveJianpuMeasurePreview,
  LiveJianpuSegmentPreview,
} from '../models/types'
import { sanitizeSvg } from '../utils/svgSanitizer'
import {
  contentViewBox,
  measureEditorStyle,
  measureOverlayStyle,
  type InlineScoreRect,
} from '../utils/inlineScoreGeometry'

const props = defineProps<{
  segment: LiveJianpuSegmentPreview
  editingMeasureIndex: number | null
  draft: string
}>()

const emit = defineEmits<{
  'edit-measure': [measure: LiveJianpuMeasurePreview]
  'update:draft': [value: string]
  commit: []
  cancel: []
}>()

const CONTENT_PADDING = 12
const MIN_EDITOR_WIDTH = 168
const MIN_EDITOR_HEIGHT = 84

const rootRef = ref<HTMLElement | null>(null)
const hostRef = ref<HTMLElement | null>(null)
const viewBox = ref<InlineScoreRect | null>(null)
const renderedWidth = ref(0)
const measures = computed(() => props.segment.measures ?? [])
const overlayReady = computed(
  () => viewBox.value !== null && renderedWidth.value > 0,
)
const rootStyle = computed(() => (
  viewBox.value ? { maxWidth: `${viewBox.value.width}px` } : {}
))

const safeSvg = computed(() => {
  if (!props.segment.svg) return ''
  try {
    return sanitizeSvg(props.segment.svg).outerHTML
  } catch {
    return ''
  }
})

function hitStyle(measure: LiveJianpuMeasurePreview): Record<string, string> {
  if (!viewBox.value || !measure.box) return { display: 'none' }
  return { ...measureOverlayStyle(measure.box, viewBox.value, renderedWidth.value) }
}

function editorStyle(measure: LiveJianpuMeasurePreview): Record<string, string> {
  if (!viewBox.value || !measure.box) return { display: 'none' }
  return {
    ...measureEditorStyle(measure.box, viewBox.value, renderedWidth.value, {
      minWidth: MIN_EDITOR_WIDTH,
      minHeight: MIN_EDITOR_HEIGHT,
      padding: 4,
    }),
  }
}

function handleDraftInput(event: Event): void {
  const target = event.target as HTMLTextAreaElement | null
  if (target) emit('update:draft', target.value)
}

function handleEditorFocusOut(event: FocusEvent): void {
  const wrapper = event.currentTarget as HTMLElement
  const next = event.relatedTarget
  // The editor's own buttons handle commit/cancel on click.
  if (next instanceof Node && wrapper.contains(next)) return
  emit('commit')
}

function contentRect(svg: SVGSVGElement): InlineScoreRect | null {
  const content = svg.querySelector<SVGGElement>('.publication-content')
  if (!content) return null
  const svgRect = svg.getBoundingClientRect()
  const rect = content.getBoundingClientRect()
  if (svgRect.width <= 0 || svgRect.height <= 0) return null
  if (rect.width <= 0 || rect.height <= 0) return null
  const rootBox = svg.viewBox.baseVal
  if (rootBox.width <= 0 || rootBox.height <= 0) return null
  const scaleX = rootBox.width / svgRect.width
  const scaleY = rootBox.height / svgRect.height
  return {
    x: rootBox.x + (rect.left - svgRect.left) * scaleX,
    y: rootBox.y + (rect.top - svgRect.top) * scaleY,
    width: rect.width * scaleX,
    height: rect.height * scaleY,
  }
}

function fitSvg(): void {
  const host = hostRef.value
  const svg = host?.querySelector<SVGSVGElement>('svg')
  if (!host || !svg) {
    viewBox.value = null
    return
  }
  if (svg.hasAttribute('data-inline-fit')) {
    updateRenderedWidth()
    return
  }
  for (const chrome of Array.from(
    svg.querySelectorAll('.page-background, .page-number, text[opacity="0"]'),
  )) {
    chrome.remove()
  }
  const rect = contentRect(svg)
  if (!rect) {
    viewBox.value = null
    return
  }
  const fitted = contentViewBox(rect, CONTENT_PADDING)
  svg.setAttribute(
    'viewBox',
    `${fitted.x} ${fitted.y} ${fitted.width} ${fitted.height}`,
  )
  svg.setAttribute('width', `${fitted.width}`)
  svg.setAttribute('height', `${fitted.height}`)
  svg.setAttribute('data-inline-fit', '')
  viewBox.value = fitted
  void nextTick(updateRenderedWidth)
}

function updateRenderedWidth(): void {
  const svg = hostRef.value?.querySelector<SVGSVGElement>('svg')
  renderedWidth.value = svg?.getBoundingClientRect().width ?? 0
}

watch(() => props.segment.svg, () => {
  viewBox.value = null
  renderedWidth.value = 0
  void nextTick(fitSvg)
})

let observer: ResizeObserver | null = null
onMounted(() => {
  void nextTick(fitSvg)
  // The editor may be mounted while its tab is hidden; getBoundingClientRect
  // returns zero there. Re-fit once the host gets a layout box.
  if (typeof ResizeObserver !== 'undefined' && hostRef.value) {
    observer = new ResizeObserver(() => {
      fitSvg()
      updateRenderedWidth()
    })
    observer.observe(hostRef.value)
  }
})

onUnmounted(() => {
  observer?.disconnect()
  observer = null
})
</script>

<style scoped>
.inline-segment-score {
  position: relative;
  width: 100%;
  margin: 0 auto;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
}

.inline-segment-svg {
  width: 100%;
}

.inline-segment-svg.is-measuring {
  position: absolute;
  top: 0;
  left: 0;
  visibility: hidden;
  pointer-events: none;
}

.inline-segment-svg :deep(svg) {
  display: block;
  width: 100%;
  height: auto;
  overflow: visible;
}

.inline-segment-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.inline-measure-hit {
  position: absolute;
  margin: 0;
  padding: 0;
  overflow: hidden;
  border: 1px solid transparent;
  border-radius: 4px;
  background: transparent;
  color: #181818;
  cursor: text;
  pointer-events: auto;
  text-align: left;
  transition: background-color 0.12s, border-color 0.12s;
}

.inline-measure-hit:hover {
  border-color: color-mix(in srgb, var(--accent) 40%, transparent);
  background: color-mix(in srgb, var(--accent) 5%, transparent);
}

.inline-measure-hit:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}

.inline-measure-number {
  position: absolute;
  top: 1px;
  left: 2px;
  padding: 0 3px;
  border-radius: 3px;
  background: color-mix(in srgb, var(--accent) 10%, #fff);
  color: var(--accent);
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 9px;
  line-height: 1.4;
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.12s;
}

.inline-measure-hit:hover .inline-measure-number,
.inline-measure-hit:focus-visible .inline-measure-number {
  opacity: 0.9;
}

.inline-measure-hit.is-error {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 4px 6px;
  border: 1px dashed color-mix(in srgb, var(--danger) 55%, transparent);
  background: color-mix(in srgb, var(--danger) 6%, #fff);
}

.inline-measure-hit.is-error:hover {
  border-color: color-mix(in srgb, var(--danger) 75%, transparent);
  background: color-mix(in srgb, var(--danger) 9%, #fff);
}

.inline-measure-error-badge {
  flex: none;
  color: var(--danger);
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 9px;
  line-height: 1.3;
}

.inline-measure-error-source {
  max-width: 100%;
  margin: 0;
  overflow: hidden;
  color: #a12626;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 11px;
  line-height: 1.45;
  text-overflow: ellipsis;
  white-space: pre-wrap;
  word-break: break-word;
}

.inline-measure-error-message {
  display: -webkit-box;
  overflow: hidden;
  color: #a12626;
  font-size: 9px;
  line-height: 1.35;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.inline-measure-editor {
  position: absolute;
  z-index: 5;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 4px 6px 5px;
  border: 1.5px solid var(--accent);
  border-radius: 6px;
  background: #fff;
  box-shadow:
    0 4px 14px rgba(15, 23, 42, 0.16),
    0 0 0 2px color-mix(in srgb, var(--accent) 12%, transparent);
  pointer-events: auto;
}

.inline-measure-editor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  min-width: 0;
  color: var(--text-secondary);
  font-size: 10px;
  line-height: 1.2;
}

.inline-measure-editor-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inline-measure-textarea {
  flex: 1;
  width: 100%;
  min-height: 24px;
  padding: 3px 5px;
  border: 1px solid var(--border);
  border-radius: 4px;
  outline: none;
  background: #fff;
  color: #181818;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 11px;
  line-height: 1.4;
  resize: none;
}

.inline-measure-textarea:focus {
  border-color: var(--accent);
}

.inline-measure-editor-actions {
  display: flex;
  flex: none;
  justify-content: flex-end;
  gap: 4px;
}

.inline-measure-action {
  padding: 1px 6px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 10px;
  line-height: 1.4;
}

.inline-measure-action:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.inline-measure-action.is-primary {
  border-color: var(--accent);
  background: var(--accent);
  color: #fff;
}

.inline-measure-action.is-primary:hover {
  color: #fff;
}
</style>
