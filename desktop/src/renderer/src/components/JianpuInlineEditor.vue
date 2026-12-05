<template>
  <div
    ref="rootRef"
    class="inline-jianpu-editor"
  >
    <div class="inline-toolbar">
      <div class="inline-toolbar-copy">
        <span class="inline-title">{{ t('components.jianpuInlineEditor.title') }}</span>
        <span class="inline-hint">{{ t('components.jianpuInlineEditor.hint') }}</span>
      </div>
      <div class="inline-toolbar-actions">
        <span
          v-if="loading"
          class="inline-status"
        >{{ t('components.jianpuInlineEditor.rendering') }}</span>
        <span class="inline-initial-label">{{ t('components.jianpuInlineEditor.initialMeasureLabel') }}</span>
        <n-input-number
          v-model:value="initialMeasureNumberModel"
          class="inline-initial-number"
          size="tiny"
          :min="1"
          :precision="0"
          :show-button="false"
          :placeholder="t('components.jianpuInlineEditor.initialMeasurePlaceholder')"
          :aria-label="t('components.jianpuInlineEditor.initialMeasureAria')"
        />
      </div>
    </div>

    <div class="inline-scroll">
      <div
        v-if="!hasText"
        class="inline-empty"
      >
        {{ t('components.jianpuInlineEditor.empty') }}
      </div>

      <div
        v-else-if="!segments.length && loading"
        class="inline-empty"
      >
        {{ t('components.jianpuInlineEditor.rendering') }}
      </div>

      <div
        v-else-if="!segments.length"
        class="inline-empty"
      >
        {{ t('components.jianpuInlineEditor.noMeasures') }}
      </div>

      <div
        v-for="segment in segments"
        :key="segment.index"
        class="inline-segment"
      >
        <div
          v-if="showSegmentHeader(segment)"
          class="inline-segment-head"
        >
          <div class="inline-segment-heading">
            <span
              v-if="segment.part_name"
              class="inline-part-name"
            >{{ segment.part_name }}</span>
            <span
              v-else
              class="inline-part-name"
            >{{ t('components.jianpuInlineEditor.partFallback', { n: segment.part_index + 1 }) }}</span>
            <span
              v-if="showPageLabel"
              class="inline-page-label"
            >
              {{ t('components.jianpuInlineEditor.pageLabel', { n: segment.page_index + 1 }) }}
            </span>
          </div>
          <div class="inline-meta">
            <span
              v-if="segment.title"
              class="inline-meta-item"
            >{{ segment.title }}</span>
            <span class="inline-meta-item">1={{ segment.target_key }}</span>
            <span class="inline-meta-item">{{ segment.beats }}/{{ segment.beat_type }}</span>
            <span
              v-if="segment.tempo"
              class="inline-meta-item"
            >♩={{ segment.tempo }}</span>
            <button
              type="button"
              class="inline-text-button"
              :disabled="!!editing"
              @click="beginEdit('header', segment)"
            >
              {{ t('components.jianpuInlineEditor.editHeader') }}
            </button>
          </div>
        </div>

        <div
          v-if="segment.error"
          class="inline-segment-error"
        >
          <div class="inline-error-copy">
            <strong>{{ t('components.jianpuInlineEditor.headerError') }}</strong>
            <span>{{ segment.error.message }}</span>
            <pre v-if="segment.header_text.trim()">{{ segment.header_text }}</pre>
          </div>
          <button
            type="button"
            class="inline-text-button"
            @click="emit('request-source-mode')"
          >
            {{ t('components.jianpuInlineEditor.openSource') }}
          </button>
        </div>

        <div
          v-if="isEditing('header', segment.index)"
          class="inline-code-editor"
          @focusout="handleEditorFocusOut"
        >
          <div class="inline-code-editor-head">
            <span>{{ t('components.jianpuInlineEditor.headerEditorTitle') }}</span>
            <span class="inline-shortcut">{{ t('components.jianpuInlineEditor.shortcut') }}</span>
          </div>
          <textarea
            v-model="editDraft"
            class="inline-textarea"
            :rows="editRows"
            spellcheck="false"
            @keydown.esc.prevent="cancelEdit"
            @keydown.ctrl.enter.prevent="commitEdit"
            @keydown.meta.enter.prevent="commitEdit"
          />
          <div class="inline-editor-actions">
            <n-button
              size="tiny"
              quaternary
              @click="cancelEdit"
            >
              {{ t('common.action.cancel') }}
            </n-button>
            <n-button
              size="tiny"
              type="primary"
              @click="commitEdit"
            >
              {{ t('components.jianpuInlineEditor.done') }}
            </n-button>
          </div>
        </div>

        <div
          v-if="segment.measures?.length"
          class="inline-measure-flow"
        >
          <div
            v-for="measure in segment.measures"
            :key="`${segment.index}-${measure.index}`"
            class="inline-measure-slot"
            :class="{
              'is-error': !!measure.error,
              'is-editing': isEditing('measure', segment.index, measure.index),
            }"
          >
            <div
              v-if="isEditing('measure', segment.index, measure.index)"
              class="inline-code-editor measure-editor"
              @focusout="handleEditorFocusOut"
            >
              <div class="inline-code-editor-head">
                <span>{{ t('components.jianpuInlineEditor.measureEditorTitle', { n: measure.measure_number }) }}</span>
                <span class="inline-shortcut">{{ t('components.jianpuInlineEditor.shortcut') }}</span>
              </div>
              <textarea
                v-model="editDraft"
                class="inline-textarea"
                :rows="editRows"
                spellcheck="false"
                @keydown.esc.prevent="cancelEdit"
                @keydown.ctrl.enter.prevent="commitEdit"
                @keydown.meta.enter.prevent="commitEdit"
              />
              <div class="inline-editor-actions">
                <n-button
                  size="tiny"
                  quaternary
                  @click="cancelEdit"
                >
                  {{ t('common.action.cancel') }}
                </n-button>
                <n-button
                  size="tiny"
                  type="primary"
                  @click="commitEdit"
                >
                  {{ t('components.jianpuInlineEditor.done') }}
                </n-button>
              </div>
            </div>

            <button
              v-else-if="measure.error"
              type="button"
              class="inline-measure inline-measure-error"
              :title="t('components.jianpuInlineEditor.editMeasure', { n: measure.measure_number })"
              @click="beginEdit('measure', segment, measure)"
            >
              <span class="inline-measure-number">#{{ measure.measure_number }}</span>
              <pre class="inline-measure-source">{{ measure.raw_text }}</pre>
              <span class="inline-measure-error-copy">{{ measure.error.message }}</span>
            </button>

            <button
              v-else
              type="button"
              class="inline-measure inline-measure-rendered"
              :title="t('components.jianpuInlineEditor.editMeasure', { n: measure.measure_number })"
              @click="beginEdit('measure', segment, measure)"
            >
              <span class="inline-measure-number">#{{ measure.measure_number }}</span>
              <InlineMeasureSvg
                :svg="measure.svg || ''"
                :terminal="isTerminalMeasure(segment, measure)"
              />
            </button>
          </div>
        </div>

        <div
          v-if="segment.tail_text.trim()"
          class="inline-tail"
        >
          <button
            type="button"
            class="inline-tail-button"
            :disabled="!!editing"
            @click="beginEdit('tail', segment)"
          >
            <span>{{ t('components.jianpuInlineEditor.tailTitle') }}</span>
            <code>{{ firstLine(segment.tail_text) }}</code>
          </button>
          <div
            v-if="isEditing('tail', segment.index)"
            class="inline-code-editor"
            @focusout="handleEditorFocusOut"
          >
            <div class="inline-code-editor-head">
              <span>{{ t('components.jianpuInlineEditor.tailEditorTitle') }}</span>
              <span class="inline-shortcut">{{ t('components.jianpuInlineEditor.shortcut') }}</span>
            </div>
            <textarea
              v-model="editDraft"
              class="inline-textarea"
              :rows="editRows"
              spellcheck="false"
              @keydown.esc.prevent="cancelEdit"
              @keydown.ctrl.enter.prevent="commitEdit"
              @keydown.meta.enter.prevent="commitEdit"
            />
            <div class="inline-editor-actions">
              <n-button
                size="tiny"
                quaternary
                @click="cancelEdit"
              >
                {{ t('common.action.cancel') }}
              </n-button>
              <n-button
                size="tiny"
                type="primary"
                @click="commitEdit"
              >
                {{ t('components.jianpuInlineEditor.done') }}
              </n-button>
            </div>
          </div>
        </div>
      </div>

      <div
        v-if="error"
        class="inline-request-error"
        role="status"
      >
        {{ t('components.jianpuInlineEditor.renderFailed', { message: error }) }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { NButton, NInputNumber } from 'naive-ui'
import { t } from '../i18n'
import { useSettingsStore } from '../stores/settings'
import { useLiveJianpuDocument } from '../composables/useLiveJianpuDocument'
import type {
  LiveJianpuMeasurePreview,
  LiveJianpuSegmentPreview,
} from '../models/types'
import InlineMeasureSvg from './InlineMeasureSvg.vue'

type EditKind = 'header' | 'measure' | 'tail'

interface EditState {
  kind: EditKind
  segmentIndex: number
  measureIndex: number | null
  start: number
  end: number
  original: string
  draft: string
}

interface EditTarget {
  kind: EditKind
  segmentIndex: number
  measureIndex: number | null
}

const props = withDefaults(defineProps<{
  modelValue: string
  documentId?: string | null
  initialMeasureNumber?: number
}>(), {
  documentId: null,
  initialMeasureNumber: 1,
})

const emit = defineEmits<{
  'update:modelValue': [value: string]
  'update:initialMeasureNumber': [value: number]
  'request-source-mode': []
}>()

const settings = useSettingsStore()
const preview = useLiveJianpuDocument()
const { document: previewDocument, error, loading } = preview
const segments = computed(() => previewDocument.value?.segments ?? [])
const hasText = computed(() => props.modelValue.trim().length > 0)
const documentCurrent = computed(() => (
  !!previewDocument.value
  && previewDocument.value.jianpu_text === props.modelValue
))
const showPageLabel = computed(() => segments.value.some((segment) => segment.page_index > 0))
const editing = ref<EditState | null>(null)
const pendingEdit = ref<EditTarget | null>(null)
const commitPendingRefresh = ref(false)
const rootRef = ref<HTMLElement | null>(null)

const initialMeasureNumberModel = computed({
  get: () => props.initialMeasureNumber,
  set: (value: number | null) => emit(
    'update:initialMeasureNumber',
    Math.max(1, Math.trunc(value || 1)),
  ),
})

const editRows = computed(() => {
  const draft = editing.value?.draft ?? ''
  return Math.min(10, Math.max(2, draft.split('\n').length))
})

const editDraft = computed({
  get: () => editing.value?.draft ?? '',
  set: (value: string) => {
    if (editing.value) editing.value.draft = value
  },
})

function firstLine(text: string): string {
  const line = text.split(/\r?\n/, 1)[0]?.trim() ?? ''
  return line.length > 64 ? `${line.slice(0, 64)}…` : line
}

function isTerminalMeasure(
  segment: LiveJianpuSegmentPreview,
  measure: LiveJianpuMeasurePreview,
): boolean {
  const count = segment.measures?.length ?? 0
  if (measure.index !== count - 1) return false
  // A one-measure preview always ends with a final double barline. Keep it
  // only at the end of the part; page breaks and interior measures use the
  // normal single barline.
  const lastSegment = [...segments.value]
    .reverse()
    .find((item) => item.part_name === segment.part_name)
  return lastSegment?.index === segment.index
}

function showSegmentHeader(segment: LiveJianpuSegmentPreview): boolean {
  return segments.value.length > 1
    || !!segment.part_name
    || !!segment.title
    || !!segment.header_text.trim()
    || segment.page_index > 0
    || (segment.measures?.length ?? 0) === 0
}

function isEditing(
  kind: EditKind,
  segmentIndex: number,
  measureIndex: number | null = null,
): boolean {
  const value = editing.value
  return !!value
    && value.kind === kind
    && value.segmentIndex === segmentIndex
    && value.measureIndex === measureIndex
}

function beginEdit(
  kind: EditKind,
  segment: LiveJianpuSegmentPreview,
  measure?: LiveJianpuMeasurePreview,
): void {
  const target: EditTarget = {
    kind,
    segmentIndex: segment.index,
    measureIndex: measure?.index ?? null,
  }
  if (editing.value) {
    if (isEditing(kind, segment.index, target.measureIndex)) return
    const changed = editing.value.draft !== editing.value.original
    commitEdit()
    if (!changed) {
      openEdit(target, segment, measure)
    } else {
      // Source ranges move after a real edit, so wait for the refreshed preview
      // instead of opening a second editor with stale offsets.
      pendingEdit.value = target
    }
    return
  }
  if (!documentCurrent.value) {
    // Never splice into a document whose offsets were produced for older text.
    // While a refresh is pending, remember the click and reopen it afterwards.
    pendingEdit.value = target
    if (!loading.value) requestPreview()
    return
  }
  if (commitPendingRefresh.value || pendingEdit.value) {
    // A blur commit or an earlier click is still waiting for fresh offsets.
    pendingEdit.value = target
    return
  }
  openEdit(target, segment, measure)
}

function openEdit(
  target: EditTarget,
  segment: LiveJianpuSegmentPreview,
  measure?: LiveJianpuMeasurePreview,
): void {
  const start = target.kind === 'header'
    ? segment.header_start
    : target.kind === 'tail'
      ? segment.tail_start
      : measure?.source_start ?? 0
  const end = target.kind === 'header'
    ? segment.header_end
    : target.kind === 'tail'
      ? segment.tail_end
      : measure?.source_end ?? 0
  const original = target.kind === 'header'
    ? segment.header_text
    : target.kind === 'tail'
      ? segment.tail_text
      : measure?.raw_text ?? ''
  editing.value = {
    kind: target.kind,
    segmentIndex: target.segmentIndex,
    measureIndex: target.measureIndex,
    start,
    end,
    original,
    draft: original,
  }
}

function commitEdit(): void {
  const value = editing.value
  if (!value) return
  editing.value = null
  if (value.draft === value.original) return
  commitPendingRefresh.value = true
  emit(
    'update:modelValue',
    props.modelValue.slice(0, value.start)
      + value.draft
      + props.modelValue.slice(value.end),
  )
}

function cancelEdit(): void {
  editing.value = null
}

function handleEditorFocusOut(event: FocusEvent): void {
  const wrapper = event.currentTarget as HTMLElement
  const next = event.relatedTarget
  // Buttons inside the editor (done/cancel) handle the commit themselves.
  if (next instanceof Node && wrapper.contains(next)) return
  commitEdit()
}

async function flushPendingEdit(): Promise<void> {
  commitEdit()
}

defineExpose({ flushPendingEdit })

function requestPreview(): void {
  preview.update({
    documentId: props.documentId ?? null,
    enabled: true,
    request: {
      jianpu_text: props.modelValue,
      initial_measure_number: props.initialMeasureNumber,
      jianpu_break_beams_at_beat: settings.jianpuBreakBeamsAtBeat,
    },
  })
}

watch(
  [() => props.modelValue, () => props.initialMeasureNumber, () => props.documentId,
    () => settings.jianpuBreakBeamsAtBeat],
  requestPreview,
  { immediate: true },
)

watch(() => props.modelValue, () => {
  if (editing.value) editing.value = null
})

watch(previewDocument, (document) => {
  if (!document) return
  // The response may still describe the pre-commit text; its offsets are only
  // safe once the server has echoed the current document.
  if (document.jianpu_text !== props.modelValue) return
  commitPendingRefresh.value = false
  const target = pendingEdit.value
  if (!target || editing.value) return
  pendingEdit.value = null
  const segment = document.segments?.find(
    (item) => item.index === target.segmentIndex,
  )
  if (!segment) return
  if (target.kind === 'measure') {
    const measure = segment.measures?.find(
      (item) => item.index === target.measureIndex,
    )
    if (!measure) return
    openEdit(target, segment, measure)
    return
  }
  openEdit(target, segment)
})

watch(error, (value) => {
  if (!value) return
  pendingEdit.value = null
  commitPendingRefresh.value = false
})

watch(editing, async (value) => {
  if (!value) return
  await nextTick()
  // A textarea inside v-for would make a template ref an array, so query the
  // single active editor from the component root instead.
  const element = rootRef.value?.querySelector<HTMLTextAreaElement>('.inline-textarea')
  if (!element) return
  element.focus()
  element.setSelectionRange(element.value.length, element.value.length)
})

onMounted(() => {
  if (!settings.loaded) void settings.load()
})

onUnmounted(() => {
  preview.dispose()
})
</script>

<style scoped>
.inline-jianpu-editor {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
}

.inline-toolbar {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}

.inline-toolbar-copy {
  min-width: 0;
  display: flex;
  align-items: baseline;
  gap: 10px;
}

.inline-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary);
}

.inline-hint {
  overflow: hidden;
  color: var(--text-tertiary);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inline-toolbar-actions {
  flex: none;
  display: flex;
  align-items: center;
  gap: 6px;
}

.inline-status {
  color: var(--text-tertiary);
  font-size: 11px;
}

.inline-initial-label {
  color: var(--text-tertiary);
  font-size: 11px;
}

.inline-initial-number {
  width: 76px;
}

.inline-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 14px 16px 28px;
}

.inline-empty {
  height: 100%;
  min-height: 180px;
  display: grid;
  place-items: center;
  color: var(--text-tertiary);
  font-size: 13px;
  text-align: center;
}

.inline-segment + .inline-segment {
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px dashed var(--border);
}

.inline-segment-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.inline-segment-heading {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}

.inline-part-name {
  overflow: hidden;
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inline-page-label {
  color: var(--text-tertiary);
  font-size: 11px;
}

.inline-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}

.inline-meta-item {
  padding: 2px 7px;
  border: 1px solid var(--border);
  border-radius: 999px;
  color: var(--text-secondary);
  font-size: 11px;
  white-space: nowrap;
}

.inline-text-button {
  padding: 2px 6px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--accent);
  cursor: pointer;
  font-size: 11px;
}

.inline-text-button:hover:not(:disabled) {
  background: color-mix(in srgb, var(--accent) 10%, transparent);
}

.inline-text-button:disabled {
  cursor: default;
  opacity: 0.45;
}

.inline-segment-error {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
  padding: 8px 10px;
  border: 1px solid color-mix(in srgb, var(--danger) 35%, var(--border));
  border-radius: 7px;
  background: color-mix(in srgb, var(--danger) 7%, var(--bg-surface));
}

.inline-error-copy {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
  color: var(--danger);
  font-size: 12px;
  line-height: 1.5;
}

.inline-error-copy pre {
  max-width: 100%;
  margin: 2px 0 0;
  overflow: hidden;
  color: var(--text-secondary);
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: pre-wrap;
  word-break: break-word;
}

.inline-measure-flow {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 2px 4px;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #fff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.06);
}

.inline-measure-slot {
  min-width: 0;
  max-width: 100%;
}

.inline-measure-slot.is-editing {
  flex: 1 1 100%;
}

.inline-measure-slot.is-error {
  flex: 1 1 260px;
}

.inline-measure {
  position: relative;
  display: inline-flex;
  align-items: center;
  max-width: 100%;
  margin: 0;
  padding: 3px 2px;
  border: 1px solid transparent;
  border-radius: 4px;
  background: transparent;
  color: #181818;
  cursor: text;
  text-align: left;
  transition: background-color 0.12s, border-color 0.12s;
}

.inline-measure:hover {
  border-color: color-mix(in srgb, var(--accent) 40%, transparent);
  background: color-mix(in srgb, var(--accent) 5%, transparent);
}

.inline-measure:focus-visible {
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
  opacity: 0.5;
  pointer-events: none;
  transition: opacity 0.12s;
}

.inline-measure:hover .inline-measure-number,
.inline-measure:focus-visible .inline-measure-number {
  opacity: 1;
}

.inline-measure-error {
  width: 100%;
  flex-direction: column;
  align-items: flex-start;
  padding: 8px 10px;
  border: 1px dashed color-mix(in srgb, var(--danger) 50%, transparent);
  background: color-mix(in srgb, var(--danger) 5%, #fff);
}

.inline-measure-error:hover {
  border-color: color-mix(in srgb, var(--danger) 70%, transparent);
  background: color-mix(in srgb, var(--danger) 8%, #fff);
}

.inline-measure-error .inline-measure-number {
  position: static;
  margin-bottom: 3px;
  background: color-mix(in srgb, var(--danger) 10%, #fff);
  color: var(--danger);
  opacity: 1;
}

.inline-measure-source {
  max-width: 100%;
  margin: 0;
  overflow: hidden;
  color: #a12626;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 12px;
  line-height: 1.55;
  text-overflow: ellipsis;
  white-space: pre-wrap;
  word-break: break-word;
}

.inline-measure-error-copy {
  margin-top: 4px;
  color: #a12626;
  font-size: 10px;
  line-height: 1.4;
}

.inline-code-editor {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  padding: 8px 10px 9px;
  border: 1px solid color-mix(in srgb, var(--accent) 45%, var(--border));
  border-radius: 8px;
  background: var(--bg-surface);
  box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 10%, transparent);
}

.measure-editor {
  min-width: min(100%, 360px);
}

.inline-code-editor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  color: var(--text-secondary);
  font-size: 11px;
}

.inline-shortcut {
  color: var(--text-tertiary);
  font-size: 10px;
}

.inline-textarea {
  width: 100%;
  min-height: 48px;
  max-height: 220px;
  padding: 7px 9px;
  border: 1px solid var(--border);
  border-radius: 6px;
  outline: none;
  background: var(--bg-base);
  color: var(--text-primary);
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 12px;
  line-height: 1.6;
  resize: vertical;
}

.inline-textarea:focus {
  border-color: var(--accent);
}

.inline-editor-actions {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
}

.inline-tail {
  margin-top: 12px;
}

.inline-tail-button {
  display: flex;
  align-items: center;
  gap: 8px;
  max-width: 100%;
  padding: 5px 8px;
  border: 1px dashed var(--border);
  border-radius: 6px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 11px;
}

.inline-tail-button:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--accent);
}

.inline-tail-button:disabled {
  cursor: default;
  opacity: 0.5;
}

.inline-tail-button code {
  overflow: hidden;
  max-width: 420px;
  color: var(--text-tertiary);
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.inline-request-error {
  margin-top: 16px;
  padding: 8px 10px;
  border-radius: 6px;
  background: color-mix(in srgb, var(--danger) 9%, transparent);
  color: var(--danger);
  font-size: 12px;
  line-height: 1.5;
}
</style>
