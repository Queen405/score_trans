<template>
  <div class="editor-shell">
    <div
      v-if="showPageSummary || $slots['toolbar-actions']"
      class="editor-pages"
    >
      <button
        v-for="page in showPageSummary ? pageSummaries : []"
        :key="`${page.pageNumber}-${page.markerLineIndex}`"
        type="button"
        class="editor-page-link"
        :title="page.inputFileName || t('components.jianpuEditor.pageLabel', { n: page.pageNumber })"
        @click="scrollToPage(page.markerLineIndex)"
      >
        <span class="editor-page-number">P{{ page.pageNumber }}</span>
        <span class="editor-page-range">{{ pageRangeText(page) }}</span>
      </button>
      <div class="editor-page-actions">
        <slot name="toolbar-actions" />
        <div
          v-if="showPageSummary"
          class="editor-initial-measure-group"
        >
          <span class="editor-initial-measure-label">{{ t('components.jianpuEditor.initialMeasureLabel') }}</span>
          <n-input-number
            v-model:value="initialMeasureNumberModel"
            class="editor-initial-measure-number"
            size="tiny"
            :min="1"
            :precision="0"
            :disabled="readOnly"
            :show-button="false"
            :placeholder="t('components.jianpuEditor.initialMeasurePlaceholder')"
            :aria-label="t('components.jianpuEditor.firstPageMeasureAria')"
          />
        </div>
      </div>
    </div>
    <div class="editor-body">
      <div
        ref="gutterRef"
        class="editor-gutter"
      >
        <div
          v-for="(label, i) in measureLabels"
          :key="i"
          class="editor-gutter-line"
          :class="{
            'has-number': !!label && !label.startsWith('P'),
            'page-marker': label.startsWith('P'),
          }"
        >
          {{ label }}
        </div>
      </div>
      <div
        class="editor-main"
        :class="{ 'is-transposing': transposing }"
      >
        <div
          v-if="syntaxHighlight || syntaxDiagnostics.length || ctrlHoverOffset !== null"
          class="editor-highlight"
          aria-hidden="true"
        >
          <div
            class="editor-highlight-content"
            :style="highlightScrollStyle"
          >
            <div
              v-for="(line, lineIndex) in highlightedLines"
              :key="lineIndex"
              class="editor-highlight-line"
            >
              <span
                v-for="(token, tokenIndex) in line"
                :key="tokenIndex"
                :class="[
                  `token-${token.type}`,
                  {
                    'syntax-error-token': token.syntaxError,
                    'syntax-warning-token': token.syntaxWarning,
                    'active-diagnostic': token.activeDiagnostic,
                    'source-note-link-hover': token.sourceNoteLinkHover,
                  },
                ]"
              >{{ token.text }}</span>
            </div>
          </div>
        </div>
        <textarea
          ref="textareaRef"
          :value="modelValue"
          :readonly="readOnly || transposing"
          :placeholder="readOnly ? undefined : t('components.jianpuEditor.placeholder')"
          :aria-describedby="readOnly && !modelValue ? 'jianpu-empty-hint' : undefined"
          :class="['editor-textarea', {
            'syntax-highlight-enabled': syntaxHighlight || syntaxDiagnostics.length || ctrlHoverOffset !== null,
            'source-note-link-active': ctrlHoverAnchor !== null,
          }]"
          spellcheck="false"
          @input="onInput"
          @scroll="syncScroll"
          @click="handleEditorClick"
          @keyup="handleEditorKeyUp"
          @mouseup="emitCursorChange()"
          @select="handleEditorSelection"
          @mousemove="handleEditorMouseMove"
          @mouseleave="clearCtrlHover"
        />
        <div
          v-if="transposing"
          class="editor-transpose-lock"
          role="status"
        >
          <span class="editor-transpose-lock-dot" />
          {{ t('components.jianpuEditor.transposing') }}
        </div>
        <div
          v-for="(style, i) in playbackHighlightStyles"
          :key="i"
          class="editor-playback-highlight"
          :style="style"
        />
        <div
          v-if="errorHighlightStyle"
          class="editor-error-line"
          :style="errorHighlightStyle"
        />
        <div
          v-if="errorHighlightStyle && errorBlinkActive"
          :key="`error-blink-${errorBlinkKey}`"
          class="editor-error-line-blink"
          :style="errorHighlightStyle"
        />
        <div
          v-if="pageFlashStyle && pageFlashActive"
          :key="`page-flash-${pageFlashKey}`"
          class="editor-page-flash"
          :style="pageFlashStyle"
        />
      </div>
      <div
        v-if="readOnly && !modelValue"
        id="jianpu-empty-hint"
        class="editor-empty-hint"
      >
        {{ t('components.jianpuEditor.noBatchPlaceholder') }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { NInputNumber } from 'naive-ui'
import { computed, ref, nextTick, onMounted, onUnmounted, watch } from 'vue'
import { findJianpuNoteSpans } from '../utils/jianpuPlayback'
import { playbackTextHash, sourceRangeSpans, type PlaybackHighlight } from '../utils/midiSourceMap'
import { horizontalScrollIntoView } from '../utils/editorViewport'
import { lyricBlockLineIndexes, tokenizeJianpuLine, type JianpuSyntaxToken } from '../utils/jianpuSyntax'
import type { SyntaxDiagnostic, TextAnchor } from '../models/types'
import { t } from '../i18n'
import { hasLiveJianpuPageMarkers, jianpuGutterLabels, jianpuPageSummaries, type JianpuPageSummary } from '../utils/jianpuPageSections'
import { loadEditorScroll, saveEditorScroll } from '../composables/useViewPersistence'
import type { RekeySpanMapping } from '../utils/textAnchorTracking'
import { sourceNoteAnchorNearOffset, textOffsetAtLineColumn } from '../utils/sourceAnchorSelection'
import { useAutoTranspose } from '../composables/useAutoTranspose'



const props = withDefaults(defineProps<{
  modelValue: string
  readOnly?: boolean
  currentNoteIndex?: number
  playbackHighlight?: PlaybackHighlight | null
  syntaxHighlight?: boolean
  syntaxDiagnostics?: SyntaxDiagnostic[]
  activeDiagnosticId?: string | null
  errorLine?: number
  flashLine?: number
  initialMeasureNumber?: number
  scrollPersistenceKey?: string | null
  sourceAnchors?: TextAnchor[]
}>(), {
  currentNoteIndex: -1,
  playbackHighlight: null,
  syntaxHighlight: false,
  syntaxDiagnostics: () => [],
  activeDiagnosticId: null,
  errorLine: -1,
  flashLine: -1,
  initialMeasureNumber: 1,
  scrollPersistenceKey: null,
  sourceAnchors: () => [],
})

const emit = defineEmits<{
  'update:modelValue': [value: string]
  'update:initialMeasureNumber': [value: number]
  'cursor-change': [offset: number]
  'locate-source': [sourceId: string | null]
  'rekey-applied': [payload: {
    before: string
    after: string
    anchorMapping: RekeySpanMapping[] | null
  }]
}>()

const initialMeasureNumberModel = computed({
  get: () => props.initialMeasureNumber,
  set: (value: number | null) => emit(
    'update:initialMeasureNumber',
    Math.max(1, Math.trunc(value || 1)),
  ),
})

const gutterRef = ref<HTMLDivElement | null>(null)
const textareaRef = ref<HTMLTextAreaElement | null>(null)
const transposing = ref(false)
const scrollTop = ref(0)
const scrollLeft = ref(0)
const editorMetrics = ref({
  charWidth: 7.8,
  lineHeight: 22.75,
  paddingLeft: 10,
  paddingTop: 8,
})
let resizeObserver: ResizeObserver | null = null

function selectRange(
  start: number,
  end: number,
  options: { flash?: boolean; selectText?: boolean } = {},
): boolean {
  const element = textareaRef.value
  if (!element || start < 0 || end <= start || end > props.modelValue.length) return false
  const savedScrollTop = element.scrollTop
  element.focus()
  element.setSelectionRange(start, options.selectText === false ? start : end)
  emit('cursor-change', start)
  element.scrollTop = savedScrollTop
  const line = props.modelValue.slice(0, start).split('\n').length - 1
  if (options.flash !== false) triggerPageFlash(line)
  nextTick(() => scrollRangeIntoView(element, start, end))
  return true
}

function getSelectionRange(): { start: number; end: number } | null {
  const element = textareaRef.value
  if (!element) return null
  return { start: element.selectionStart ?? 0, end: element.selectionEnd ?? 0 }
}

function focus(): void {
  textareaRef.value?.focus()
}
const {
  autoTransposeGate, clearKeyChangeTimer, scheduleKeyChangeCheck,
  flushPendingAutoTranspose,
} = useAutoTranspose({ props, transposing, textareaRef, emit })

defineExpose({ selectRange, getSelectionRange, flushPendingAutoTranspose, focus, transposing })

const noteSpans = computed(() => findJianpuNoteSpans(props.modelValue))
interface HighlightToken extends JianpuSyntaxToken {
  syntaxError?: boolean
  syntaxWarning?: boolean
  activeDiagnostic?: boolean
  sourceNoteLinkHover?: boolean
}

const lineOffsets = computed(() => {
  const offsets: number[] = []
  let offset = 0
  for (const line of props.modelValue.split('\n')) {
    offsets.push(offset)
    offset += line.length + 1
  }
  return offsets
})
const ctrlHoverOffset = ref<number | null>(null)
const pointerTextPosition = ref<{ offset: number; horizontalBias: number } | null>(null)
const ctrlHoverAnchor = computed(() => ctrlHoverOffset.value === null
  ? null
  : sourceNoteAnchorNearOffset(props.sourceAnchors, props.modelValue, ctrlHoverOffset.value))

const highlightedLines = computed(() => {
  const lyricLines = lyricBlockLineIndexes(props.modelValue)
  return props.modelValue.split('\n').map((line, lineIndex) => {
    const lineStart = lineOffsets.value[lineIndex] ?? 0
    const lineEnd = lineStart + line.length
    const ranges = props.syntaxDiagnostics
      .filter((diagnostic) => diagnostic.end > lineStart && diagnostic.start < lineEnd)
      .map((diagnostic) => ({
        start: Math.max(lineStart, diagnostic.start) - lineStart,
        end: Math.min(lineEnd, diagnostic.end) - lineStart,
        active: diagnostic.id === props.activeDiagnosticId,
        severity: diagnostic.severity ?? 'error',
      }))
      .filter((range) => range.end > range.start)
      .sort((a, b) => a.start - b.start)

    if (lyricLines.has(lineIndex)) {
      return [{ text: line, type: 'lyrics' as const }]
    }
    const hoverRange = ctrlHoverAnchor.value
      && ctrlHoverAnchor.value.start_utf16 < lineEnd
      && ctrlHoverAnchor.value.end_utf16 > lineStart
      ? {
          start: Math.max(lineStart, ctrlHoverAnchor.value.start_utf16) - lineStart,
          end: Math.min(lineEnd, ctrlHoverAnchor.value.end_utf16) - lineStart,
        }
      : null
    if (!ranges.length && !hoverRange) {
      const tokens = tokenizeJianpuLine(line) as HighlightToken[]
      if (props.syntaxHighlight) return tokens
      return tokens.map((token) => ({ ...token, type: 'plain' }))
    }
    const result: HighlightToken[] = []
    let cursor = 0
    for (const token of tokenizeJianpuLine(line)) {
      const tokenStart = cursor
      const tokenEnd = cursor + token.text.length
      cursor = tokenEnd
      const boundaries = new Set<number>([tokenStart, tokenEnd])
      for (const range of ranges) {
        if (range.start < tokenEnd && range.end > tokenStart) {
          boundaries.add(Math.max(tokenStart, range.start))
          boundaries.add(Math.min(tokenEnd, range.end))
        }
      }
      if (hoverRange && hoverRange.start < tokenEnd && hoverRange.end > tokenStart) {
        boundaries.add(Math.max(tokenStart, hoverRange.start))
        boundaries.add(Math.min(tokenEnd, hoverRange.end))
      }
      const sortedBoundaries = [...boundaries].sort((a, b) => a - b)
      for (let i = 0; i < sortedBoundaries.length - 1; i += 1) {
        const start = sortedBoundaries[i]
        const end = sortedBoundaries[i + 1]
        const matching = ranges.find((range) => range.start < end && range.end > start)
        const sourceNoteLinkHover = !!hoverRange
          && hoverRange.start < end
          && hoverRange.end > start
        result.push({
          text: token.text.slice(start - tokenStart, end - tokenStart),
          type: props.syntaxHighlight ? token.type : 'plain',
          syntaxError: matching?.severity === 'error',
          syntaxWarning: matching?.severity === 'warning',
          activeDiagnostic: matching?.active,
          sourceNoteLinkHover,
        })
      }
    }
    return result
  })
})
const highlightScrollStyle = computed(() => ({
  transform: `translate(${-scrollLeft.value}px, ${-scrollTop.value}px)`,
}))
const playbackSourceHash = ref('')
watch(() => props.modelValue, async (text, _previous, onCleanup) => {
  let cancelled = false
  onCleanup(() => { cancelled = true })
  playbackSourceHash.value = ''
  const hash = await playbackTextHash(text)
  if (!cancelled) playbackSourceHash.value = hash
}, { immediate: true })
const activeNoteSpans = computed(() => {
  if (props.playbackHighlight !== null) {
    return props.playbackHighlight.textHash === playbackSourceHash.value
      ? sourceRangeSpans(props.modelValue, props.playbackHighlight.ranges)
      : []
  }
  return props.currentNoteIndex >= 0
    ? noteSpans.value.filter((span) => span.index === props.currentNoteIndex)
    : []
})
const playbackHighlightStyles = computed(() => {
  const metrics = editorMetrics.value
  return activeNoteSpans.value.map((span) => {
    const top = metrics.paddingTop + span.line * metrics.lineHeight - scrollTop.value
    const left = metrics.paddingLeft + span.startColumn * metrics.charWidth - scrollLeft.value
    const width = Math.max(metrics.charWidth, (span.endColumn - span.startColumn) * metrics.charWidth)
    return {
      transform: `translate(${left}px, ${top}px)`,
      width: `${width}px`,
      height: `${metrics.lineHeight}px`,
    }
  })
})

const errorBlinkKey = ref(0)
const errorBlinkActive = ref(false)
let errorBlinkTimer: ReturnType<typeof setTimeout> | null = null

const pageFlashKey = ref(0)
const pageFlashActive = ref(false)
const pageFlashLine = ref(-1)
let pageFlashTimer: ReturnType<typeof setTimeout> | null = null

const pageFlashStyle = computed(() => {
  if (pageFlashLine.value < 0) return null
  const metrics = editorMetrics.value
  const top = metrics.paddingTop + pageFlashLine.value * metrics.lineHeight - scrollTop.value
  return {
    transform: `translateY(${top}px)`,
    height: `${metrics.lineHeight}px`,
  }
})

const PAGE_FLASH_MS = 1200

function triggerPageFlash(line: number): void {
  const el = textareaRef.value
  if (!el || line < 0) return
  if (pageFlashTimer !== null) {
    clearTimeout(pageFlashTimer)
    pageFlashTimer = null
  }
  nextTick(() => {
    scrollLineIntoView(el, line)
    pageFlashLine.value = line
    pageFlashKey.value++
    pageFlashActive.value = true
    pageFlashTimer = setTimeout(() => {
      pageFlashActive.value = false
      pageFlashTimer = null
    }, PAGE_FLASH_MS)
  })
}

function scrollLineIntoView(el: HTMLTextAreaElement, line: number): void {
  const metrics = editorMetrics.value
  const top = metrics.paddingTop + line * metrics.lineHeight
  const bottom = top + metrics.lineHeight
  if (top < el.scrollTop) {
    el.scrollTop = Math.max(0, top - metrics.lineHeight)
  } else if (bottom > el.scrollTop + el.clientHeight) {
    el.scrollTop = bottom - el.clientHeight + metrics.lineHeight
  }
  syncScrollPosition(el)
}

function scrollRangeIntoView(el: HTMLTextAreaElement, start: number, end: number): void {
  const metrics = editorMetrics.value
  const lineStart = props.modelValue.lastIndexOf('\n', Math.max(0, start - 1)) + 1
  const lineEnd = props.modelValue.indexOf('\n', start)
  const selectedEnd = lineEnd < 0 ? end : Math.min(end, lineEnd)
  const startColumn = start - lineStart
  const endColumn = Math.max(startColumn + 1, selectedEnd - lineStart)
  const line = props.modelValue.slice(0, start).split('\n').length - 1
  const top = metrics.paddingTop + line * metrics.lineHeight
  const bottom = top + metrics.lineHeight
  if (top < el.scrollTop) {
    el.scrollTop = Math.max(0, top - metrics.lineHeight)
  } else if (bottom > el.scrollTop + el.clientHeight) {
    el.scrollTop = bottom - el.clientHeight + metrics.lineHeight
  }
  el.scrollLeft = horizontalScrollIntoView({
    scrollLeft: el.scrollLeft,
    clientWidth: el.clientWidth,
    paddingLeft: metrics.paddingLeft,
    charWidth: metrics.charWidth,
    startColumn,
    endColumn,
  })
  syncScrollPosition(el)
}

const errorHighlightStyle = computed(() => {
  if (props.errorLine < 0) return null
  const metrics = editorMetrics.value
  const top = metrics.paddingTop + props.errorLine * metrics.lineHeight - scrollTop.value
  return {
    transform: `translateY(${top}px)`,
    height: `${metrics.lineHeight}px`,
  }
})

function scrollErrorLineIntoView(line: number): void {
  const el = textareaRef.value
  if (!el || line < 0) return

  const metrics = editorMetrics.value
  const top = metrics.paddingTop + line * metrics.lineHeight
  const bottom = top + metrics.lineHeight

  if (top < el.scrollTop) {
    el.scrollTop = Math.max(0, top - metrics.lineHeight)
  } else if (bottom > el.scrollTop + el.clientHeight) {
    el.scrollTop = bottom - el.clientHeight + metrics.lineHeight
  }

  syncScrollPosition(el)
}

watch(() => props.errorLine, (line, oldLine) => {
  if (errorBlinkTimer !== null) {
    clearTimeout(errorBlinkTimer)
    errorBlinkTimer = null
  }
  if (line < 0) {
    errorBlinkActive.value = false
    return
  }
  if (line === oldLine) return
  nextTick(() => {
    scrollErrorLineIntoView(line)
    errorBlinkKey.value++
    errorBlinkActive.value = true
    errorBlinkTimer = setTimeout(() => {
      errorBlinkActive.value = false
      errorBlinkTimer = null
    }, 1400)
  })
})

/** 当前光标前的 | 是否是独立小节线（非 ||、|:、:| 的一部分） */
function isStandaloneBarline(value: string, cursor: number): boolean {
  if (cursor > 0 && value[cursor - 1] === '|') {
    const before = cursor >= 2 ? value[cursor - 2] : ''
    const after = cursor < value.length ? value[cursor] : ''
    if (before === ':' || before === '|') return false
    if (after === '|' || after === ':') return false
    return true
  }
  return false
}

function isCursorInLineComment(value: string, cursor: number): boolean {
  const lineStart = value.lastIndexOf('\n', Math.max(0, cursor - 1)) + 1
  const linePrefix = value.slice(lineStart, cursor)
  return linePrefix.includes('//')
}

function emitCursorChange(): void {
  const element = textareaRef.value
  if (element) emit('cursor-change', element.selectionStart)
}

function handleEditorSelection(event: Event): void {
  const element = event.target as HTMLTextAreaElement
  if (element.selectionStart !== element.selectionEnd) emit('cursor-change', element.selectionStart)
}

let automaticBarlineNewline: number | null = null

function onInput(e: Event): void {
  const target = e.target as HTMLTextAreaElement
  if (props.readOnly || transposing.value) {
    target.value = props.modelValue
    return
  }
  const value = target.value
  const cursor = target.selectionStart
  const input = e as InstanceType<typeof window.InputEvent>
  const typedCharacter = input.inputType === 'insertText' && !input.isComposing ? input.data : null
  // 此刻 props.modelValue 仍是编辑前的文本（emit 在下面才发生），
  // 它就是自动转调需要的旧调来源。
  const before = props.modelValue
  const previousBreak = automaticBarlineNewline
  automaticBarlineNewline = null

  if (
    typedCharacter === '*' &&
    previousBreak === cursor - 2 &&
    value.slice(cursor - 3, cursor) === '|\n*' &&
    /(?:^|[ \t])w0[ \t]*\|$/.test(value.slice(value.lastIndexOf('\n', cursor - 3) + 1, cursor - 2))
  ) {
    const suffix = value.slice(cursor)
    const newValue = value.slice(0, cursor - 2) + '*' + (suffix && !suffix.startsWith('\n') ? '\n' : '') + suffix
    emit('update:modelValue', newValue)
    emit('cursor-change', cursor - 1)
    nextTick(() => {
      const el = textareaRef.value
      if (el) el.selectionStart = el.selectionEnd = cursor - 1
    })
    scheduleKeyChangeCheck(before, newValue)
    return
  }

  // 输入了 |：检查是否是独立小节线，自动换行
  if (
    typedCharacter === '|' &&
    !isCursorInLineComment(value, cursor) &&
    isStandaloneBarline(value, cursor) &&
    (cursor >= value.length || value[cursor] !== '\n')
  ) {
    const newValue = value.slice(0, cursor) + '\n' + value.slice(cursor)
    automaticBarlineNewline = cursor
    emit('update:modelValue', newValue)
    emit('cursor-change', cursor + 1)
    nextTick(() => {
      const el = textareaRef.value
      if (el) {
        el.selectionStart = el.selectionEnd = cursor + 1
      }
    })
    scheduleKeyChangeCheck(before, newValue)
    return
  }

  // 输入了 |: 中的 :——撤回之前 | 的自动换行
  if (
    typedCharacter === ':' &&
    cursor >= 2 &&
    value[cursor - 1] === ':' &&
    value[cursor - 2] === '|' &&
    cursor < value.length &&
    value[cursor] === '\n'
  ) {
    const newValue = value.slice(0, cursor) + value.slice(cursor + 1)
    emit('update:modelValue', newValue)
    emit('cursor-change', cursor)
    nextTick(() => {
      const el = textareaRef.value
      if (el) {
        el.selectionStart = el.selectionEnd = cursor
      }
    })
    scheduleKeyChangeCheck(before, newValue)
    return
  }

  emit('update:modelValue', value)
  emit('cursor-change', cursor)
  scheduleKeyChangeCheck(before, value)
}

function syncScroll(e: Event): void {
  const target = e.target as HTMLTextAreaElement
  syncScrollPosition(target)
}

function textPositionAtPointer(
  event: MouseEvent,
): { offset: number; horizontalBias: number } | null {
  const textarea = textareaRef.value
  if (!textarea) return null

  const rect = textarea.getBoundingClientRect()
  const x = event.clientX - rect.left - editorMetrics.value.paddingLeft + textarea.scrollLeft
  const y = event.clientY - rect.top - editorMetrics.value.paddingTop + textarea.scrollTop
  const lineIndex = Math.floor(y / editorMetrics.value.lineHeight)
  const columnWithFraction = x / editorMetrics.value.charWidth
  const column = Math.floor(columnWithFraction)
  const lines = props.modelValue.split('\n')
  if (lineIndex < 0 || lineIndex >= lines.length || column < 0) return null
  const offset = textOffsetAtLineColumn(props.modelValue, lineIndex, column)
  return offset === null ? null : {
    offset,
    horizontalBias: columnWithFraction - column,
  }
}

function handleEditorMouseMove(event: MouseEvent): void {
  pointerTextPosition.value = textPositionAtPointer(event)
  const position = pointerTextPosition.value
  if (!(event.ctrlKey || event.metaKey)) {
    ctrlHoverOffset.value = null
    return
  }
  ctrlHoverOffset.value = position && sourceNoteAnchorNearOffset(
    props.sourceAnchors,
    props.modelValue,
    position.offset,
    position.horizontalBias,
  ) ? position.offset : null
}

function clearCtrlHover(): void {
  ctrlHoverOffset.value = null
}

function handleEditorKeyUp(event: KeyboardEvent): void {
  emitCursorChange()
  if (event.key === 'Control' || event.key === 'Meta') clearCtrlHover()
}

function handleWindowKeyDown(event: KeyboardEvent): void {
  const position = pointerTextPosition.value
  if ((event.key === 'Control' || event.key === 'Meta') && position) {
    ctrlHoverOffset.value = sourceNoteAnchorNearOffset(
      props.sourceAnchors,
      props.modelValue,
      position.offset,
      position.horizontalBias,
    ) ? position.offset : null
  }
}

function handleWindowKeyUp(event: KeyboardEvent): void {
  if (event.key === 'Control' || event.key === 'Meta') clearCtrlHover()
}

function handleEditorClick(event: MouseEvent): void {
  emitCursorChange()
  if (!(event.ctrlKey || event.metaKey)) return
  event.preventDefault()
  const position = textPositionAtPointer(event)
  const anchor = position === null
    ? null
    : sourceNoteAnchorNearOffset(
        props.sourceAnchors,
        props.modelValue,
        position.offset,
        position.horizontalBias,
      )
  emit('locate-source', anchor?.source_id ?? null)
}

const measureLabels = computed(() =>
  jianpuGutterLabels(props.modelValue, props.initialMeasureNumber),
)
const pageSummaries = computed(() =>
  jianpuPageSummaries(props.modelValue, props.initialMeasureNumber),
)
const showPageSummary = computed(() =>
  hasLiveJianpuPageMarkers(props.modelValue) && pageSummaries.value.length > 0,
)

function pageRangeText(page: JianpuPageSummary): string {
  if (page.lastMeasureNumber === null) return `${page.firstMeasureNumber}+`
  if (page.lastMeasureNumber === page.firstMeasureNumber) return String(page.firstMeasureNumber)
  return `${page.firstMeasureNumber}-${page.lastMeasureNumber}`
}

function scrollToPage(markerLineIndex: number): void {
  triggerPageFlash(markerLineIndex)
  textareaRef.value?.focus()
}

watch(() => props.flashLine, (line, oldLine) => {
  if (line < 0) {
    pageFlashActive.value = false
    return
  }
  if (line === oldLine) return
  triggerPageFlash(line)
})

// 注意：这里刻意不监听 props.modelValue 来维护转调基线。
// modelValue 的变化里既有外部同步(切页/历史恢复)，也有本组件 emit 的回环，
// 二者无法区分；一旦在 watcher 里重置基线，用户刚敲入的新调号就会被当成旧调，
// 使 debounce 到期时检测不到变化。基线由 onInput 显式提供，
// 外部覆盖则由 AutoTransposeGate 的 takePending / acceptResponse 用文本比对拦掉。

watch(activeNoteSpans, (spans) => {
  if (props.playbackHighlight !== null) return
  const span = spans[0]
  if (!span) return
  nextTick(() => scrollNoteIntoView(span))
})

// Note-off changes the highlight set, but only a new focus requests scrolling.
watch([() => props.playbackHighlight?.focusRange, playbackSourceHash], ([range]) => {
  const highlight = props.playbackHighlight
  if (!range || highlight?.textHash !== playbackSourceHash.value) return
  const span = sourceRangeSpans(props.modelValue, [range])[0]
  if (span) nextTick(() => scrollNoteIntoView(span))
})

onMounted(() => {
  if (typeof window !== 'undefined') {
    window.addEventListener('keydown', handleWindowKeyDown)
    window.addEventListener('keyup', handleWindowKeyUp)
  }
  refreshEditorMetrics()
  const el = textareaRef.value
  if (!el) return
  const saved = loadEditorScroll(props.scrollPersistenceKey)
  if (saved) {
    scrollTop.value = saved.scrollTop
    scrollLeft.value = saved.scrollLeft
    if (gutterRef.value) gutterRef.value.scrollTop = saved.scrollTop
    nextTick(() => {
      const current = textareaRef.value
      if (!current) return
      current.scrollTop = saved.scrollTop
      current.scrollLeft = saved.scrollLeft
    })
  }
  resizeObserver = new ResizeObserver(refreshEditorMetrics)
  resizeObserver.observe(el)
})

onUnmounted(() => {
  if (typeof window !== 'undefined') {
    window.removeEventListener('keydown', handleWindowKeyDown)
    window.removeEventListener('keyup', handleWindowKeyUp)
  }
  if (props.scrollPersistenceKey) {
    saveEditorScroll(props.scrollPersistenceKey, {
      scrollTop: scrollTop.value,
      scrollLeft: scrollLeft.value,
    })
  }
  resizeObserver?.disconnect()
  resizeObserver = null
  if (errorBlinkTimer !== null) {
    clearTimeout(errorBlinkTimer)
    errorBlinkTimer = null
  }
  if (pageFlashTimer !== null) {
    clearTimeout(pageFlashTimer)
    pageFlashTimer = null
  }
  clearKeyChangeTimer()
  autoTransposeGate.reset()
})

function syncScrollPosition(target: HTMLTextAreaElement): void {
  scrollTop.value = target.scrollTop
  scrollLeft.value = target.scrollLeft
  if (gutterRef.value) {
    gutterRef.value.scrollTop = target.scrollTop
  }
}

function refreshEditorMetrics(): void {
  const el = textareaRef.value
  if (!el) return

  const style = window.getComputedStyle(el)
  const canvas = document.createElement('canvas')
  const context = canvas.getContext('2d')
  if (context) {
    context.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`
  }
  const fontSize = parseFloat(style.fontSize) || 13
  editorMetrics.value = {
    charWidth: context?.measureText('0').width || fontSize * 0.6,
    lineHeight: parseFloat(style.lineHeight) || fontSize * 1.75,
    paddingLeft: parseFloat(style.paddingLeft) || 0,
    paddingTop: parseFloat(style.paddingTop) || 0,
  }
}

function scrollNoteIntoView(span: { line: number; startColumn: number; endColumn: number }): void {
  const el = textareaRef.value
  if (!el) return

  const metrics = editorMetrics.value
  const top = metrics.paddingTop + span.line * metrics.lineHeight
  const bottom = top + metrics.lineHeight
  const left = metrics.paddingLeft + span.startColumn * metrics.charWidth
  const right = metrics.paddingLeft + span.endColumn * metrics.charWidth

  if (top < el.scrollTop) {
    el.scrollTop = Math.max(0, top - metrics.lineHeight)
  } else if (bottom > el.scrollTop + el.clientHeight) {
    el.scrollTop = bottom - el.clientHeight + metrics.lineHeight
  }

  if (left < el.scrollLeft) {
    el.scrollLeft = Math.max(0, left - metrics.charWidth * 2)
  } else if (right > el.scrollLeft + el.clientWidth) {
    el.scrollLeft = right - el.clientWidth + metrics.charWidth * 2
  }

  syncScrollPosition(el)
}
</script>

<style scoped src="../styles/JianpuEditor.css"></style>
