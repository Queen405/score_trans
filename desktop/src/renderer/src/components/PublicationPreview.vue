<template>
  <div
    v-if="svgUrl"
    class="svg-preview"
  >
    <div
      ref="containerRef"
      class="preview-viewport"
      @click="handleScoreClick"
      @mousemove="handleScoreMouseMove"
      @mouseleave="clearSourceLinkHover"
      @dblclick="addBlockAtCursor"
    >
      <div class="zp-inner">
        <div
          v-if="svgReady"
          ref="svgHostRef"
          :class="['svg-inline', { 'source-link-active': sourceLinkHover }]"
        />
        <div
          v-else-if="svgError"
          class="svg-loading svg-error"
        >
          {{ svgError }}
        </div>
        <div
          v-else
          class="svg-loading"
        >
          {{ t('common.state.loading') }}
        </div>
        <template v-if="showOcrOverlay">
          <button
            v-for="block in ocrBlocks"
            :key="block.id"
            :class="['ocr-edit-block', { selected: selectedId === block.id }]"
            :style="ocrBlockStyle(block)"
            type="button"
            @dragstart.prevent
            @mousedown.stop="startDrag(block, $event)"
            @dblclick.stop="startEditing(block)"
            @click.stop="selectBlock(block.id)"
          >
            <input
              v-if="editingId === block.id"
              v-model="editingText"
              class="ocr-edit-input"
              @mousedown.stop
              @click.stop
              @keydown.enter.prevent="commitEditing"
              @keydown.esc.prevent="cancelEditing"
              @blur="commitEditing"
            >
            <span v-else>{{ block.text }}</span>
            <span
              v-if="editableOcr && selectedId === block.id && editingId !== block.id"
              class="ocr-resize-handle"
              @mousedown.stop.prevent="startResize(block, $event)"
            />
          </button>
        </template>
        <svg
          v-if="svgReady && layoutGuide"
          class="layout-bottom-guides"
          :width="imgW"
          :height="imgH"
          :viewBox="`0 0 ${imgW} ${imgH}`"
          aria-hidden="true"
        >
          <line
            :class="{ active: layoutGuide.marginY <= layoutGuide.footerY }"
            x1="0"
            :x2="imgW"
            :y1="Math.min(layoutGuide.marginY, imgH)"
            :y2="Math.min(layoutGuide.marginY, imgH)"
          />
          <line
            :class="{ active: layoutGuide.footerY < layoutGuide.marginY }"
            x1="0"
            :x2="imgW"
            :y1="Math.min(layoutGuide.footerY, imgH)"
            :y2="Math.min(layoutGuide.footerY, imgH)"
          />
        </svg>
      </div>
      <div
        v-if="measureEditor && !measureEditor.dismissed"
        class="measure-editor"
        :style="measureEditorStyle"
        @mousedown.stop
        @click.stop
      >
        <textarea
          ref="measureTextareaRef"
          v-model="measureDraft"
          class="measure-editor-textarea"
          rows="1"
          spellcheck="false"
          :aria-busy="measureEditor.pendingDraft !== null"
          :readonly="measureEditor.pendingDraft !== null"
          @select="captureMeasureEditorState"
          @keyup="captureMeasureEditorState"
          @click="captureMeasureEditorState"
          @input="captureMeasureEditorState"
          @keydown.esc.prevent="cancelMeasureEdit"
          @keydown.ctrl.enter.prevent="commitMeasureEdit"
          @keydown.meta.enter.prevent="commitMeasureEdit"
        />
        <div class="measure-editor-actions">
          <button
            type="button"
            class="measure-editor-action"
            :disabled="measureEditor.pendingDraft !== null"
            :title="t('common.action.cancel')"
            :aria-label="t('common.action.cancel')"
            @click="cancelMeasureEdit"
          >
            ✕
          </button>
          <button
            type="button"
            class="measure-editor-action is-primary"
            :title="t('components.publicationPreview.done')"
            :aria-label="t('components.publicationPreview.done')"
            @mousedown.prevent
            @click="commitMeasureEdit"
          >
            ✓
          </button>
        </div>
      </div>
    </div>
    <div class="zoom-bar">
      <span class="zoom-label">{{ zp.displayPercent }}</span>
      <button
        class="zoom-btn"
        :title="t('components.publicationPreview.fitPageTitle')"
        @click="zp.fitToView()"
      >
        {{ t('components.publicationPreview.fitPage') }}
      </button>
      <button
        v-if="ocrOverlayAllowed"
        :class="['zoom-btn', { active: showOcrOverlay }]"
        :title="showOcrOverlay ? t('components.publicationPreview.hideOcrOverlay') : t('components.publicationPreview.showOcrOverlay')"
        @click="showOcrOverlay = !showOcrOverlay"
      >
        {{ t('components.publicationPreview.ocrOverlay') }}
      </button>
    </div>
  </div>
  <div
    v-else
    class="svg-empty"
  >
    <n-icon
      size="32"
      :depth="3"
    >
      <ImageOutline />
    </n-icon>
    <span>{{ t('components.publicationPreview.noSvg') }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch, nextTick } from 'vue'
import type { CSSProperties } from 'vue'
import { fetchCachedFileText } from '../utils/fileTextCache'
import { t } from '../i18n'
import { ImageOutline } from '@vicons/ionicons5'
import { NIcon } from 'naive-ui'
import { useZoomPan } from '../composables/useZoomPan'
import { loadViewState, saveViewState, type ViewState } from '../composables/useViewPersistence'
import { useSettingsStore } from '../stores/settings'
import { parseOcrText, serializeOcrText, type OcrTextBlock } from '../utils/ocrText'
import { sanitizeSvg } from '../utils/svgSanitizer'
import { findMeasureGroup, isLocalMeasureUpdate } from '../utils/publicationMeasureSvg'
import type { LayoutPagePreview } from '../utils/layoutPreview'
import type { PublicationMeasureEdit, RenderPageMeasureBox } from '../models/types'
import type { BatchMeasurePreviewResponse } from '../models/contracts'
import { playbackTargets } from '../utils/playbackNavigation'
import { LatestAsyncGate } from '../utils/latestAsyncGate'
import {
  nearestSourceHitCandidate,
  scopedPublicationNoteSourceId,
  transformSourceHitBox,
  type SourceHitBox,
} from '../utils/sourceAnchorSelection'

const props = withDefaults(defineProps<{
  svgFileId: string
  viewStateKey?: string
  persistViewState?: boolean
  recenterOnResize?: boolean
  ocrText?: string
  editableOcr?: boolean
  ocrOverlayAllowed?: boolean
  sourceInteractionsEnabled?: boolean
  layoutGuide?: LayoutPagePreview | null
  currentNoteIndex?: number
  playbackGroupIndex?: number
  playbackPosition?: { tick: number; onsetTick: number; ppq: number }
  measureBoxes?: RenderPageMeasureBox[]
  measurePageTexts?: Record<number, string>
  editableMeasures?: boolean
  previewMeasure?: (edit: PublicationMeasureEdit, signal: AbortController['signal']) => Promise<BatchMeasurePreviewResponse | null>
}>(), {
  viewStateKey: undefined,
  persistViewState: true,
  recenterOnResize: false,
  ocrText: '',
  editableOcr: false,
  ocrOverlayAllowed: true,
  sourceInteractionsEnabled: true,
  currentNoteIndex: -1,
  playbackGroupIndex: -1,
  playbackPosition: () => ({ tick: -1, onsetTick: -1, ppq: 480 }),
  measureBoxes: () => [],
  measurePageTexts: () => ({}),
  editableMeasures: false,
  previewMeasure: undefined,
})
interface TextAttachmentUpdate {
  sourcePageIndex: number
  sourceAttachmentId: string
  text?: string
  fontSize?: number
  offsetX?: number
  offsetY?: number
  deleted?: boolean
}
interface MeasureEditCommit extends PublicationMeasureEdit {
  getSwitchTarget?: () => RenderPageMeasureBox | null
  onSettled?: (accepted: boolean) => void
}
const emit = defineEmits<{
  'update:ocrText': [value: string]
  'update:textAttachment': [value: TextAttachmentUpdate]
  'locate-source': [sourceId: string | null]
  'commit-measure': [value: MeasureEditCommit]
}>()
const svgUrl = computed(() => props.svgFileId)
const currentViewStateKey = (url = svgUrl.value) => props.viewStateKey || url
let loadedViewStateKey = currentViewStateKey()
let volatileViewState: ViewState | null = null

const containerRef = ref<HTMLElement>()
const svgHostRef = ref<HTMLElement>()
const zp = useZoomPan(containerRef, { recenterOnResize: props.recenterOnResize })
const imgW = ref(0)
const imgH = ref(0)
const svgReady = ref(false)
const svgError = ref('')
const sourceLinkHover = ref(false)
const noteGlyphBBoxCache = new WeakMap<SVGGraphicsElement, SourceHitBox>()
const selectedId = ref('')
const editingId = ref('')
const editingText = ref('')
const ocrBlocks = ref<OcrTextBlock[]>([])
const settings = useSettingsStore()
const showOcrOverlay = ref(settings.showOcrOverlay && props.ocrOverlayAllowed)
let svgLoadGeneration = 0
const svgLoadGate = new LatestAsyncGate()
let svgLoadController: AbortController | null = null
let lastScorePointer: MouseEvent | null = null
let dragging: {
  id: string
  startClientX: number
  startClientY: number
  startBbox: number[]
  startOffsetX: number
  startOffsetY: number
} | null = null
let resizing: {
  id: string
  startClientX: number
  startClientY: number
  startBbox: number[]
} | null = null
function selectBlock(id: string): void {
  selectedId.value = id
}

// --- Measure editing -------------------------------------------------------
// Hot zones are injected as SVG rects into `.publication-content` so they
// inherit the group's scale transform; the editor itself is an HTML overlay
// positioned from the rect's on-screen box.
const measureTextareaRef = ref<HTMLTextAreaElement>()
interface MeasureEditorSession {
  box: RenderPageMeasureBox
  original: string
  pendingDraft: string | null
  selectionStart: number
  selectionEnd: number
  selectionDirection: 'forward' | 'backward' | 'none'
  restoreFocus: boolean
  preserveOnNextBoxes: boolean
  dismissed: boolean
  switchTarget: RenderPageMeasureBox | null
}
const measureEditor = ref<MeasureEditorSession | null>(null)
const measureDraft = ref('')
let canonicalSvg: SVGSVGElement | null = null
let mountedSvgFileId = ''
let undoDraftSvg: (() => void) | null = null
const draftPageBoxes = ref<RenderPageMeasureBox[] | null>(null)

function restoreMeasureDraft(): void {
  if (!undoDraftSvg) return
  undoDraftSvg()
  undoDraftSvg = null
  draftPageBoxes.value = null
  applyPlaybackHighlight(false)
}

function showMeasureDraft(editor: MeasureEditorSession, result: BatchMeasurePreviewResponse): void {
  if (!result.svg || !result.scope || mountedSvgFileId !== props.svgFileId) return
  const safeSvg = sanitizeSvg(result.svg)
  restoreMeasureDraft()
  const svg = svgRoot()
  if (!svg) return
  clearSourceLinkHover()

  if (result.scope === 'page') {
    const mounted = document.importNode(safeSvg, true)
    svg.replaceWith(mounted)
    undoDraftSvg = () => mounted.replaceWith(svg)
    const boxes = result.measure_boxes ?? []
    draftPageBoxes.value = boxes.some((box) => measureKey(box) === measureKey(editor.box))
      ? boxes : [...boxes, editor.box]
    mountMeasureHotZones()
    return
  }

  const key = measureKey(editor.box)
  const original = findMeasureGroup(svg, key)
  const preview = safeSvg.querySelector<SVGGElement>('g[data-measure-key]')
  if (!original || preview?.getAttribute('data-measure-key') !== key) return
  const mounted = document.importNode(preview, true)
  original.replaceWith(mounted)
  undoDraftSvg = () => mounted.replaceWith(original)
  applyPlaybackHighlight(false)
}

watch([
  measureEditor,
  measureDraft,
  () => measureEditor.value?.pendingDraft,
  () => measureEditor.value?.preserveOnNextBoxes,
  () => measureEditor.value?.dismissed,
  () => props.svgFileId,
], ([editor, draft, pending, awaitingSvg, dismissed, fileId], _previous, onCleanup) => {
  if (pending != null || awaitingSvg || dismissed) return
  if (!props.previewMeasure || !editor || draft === editor.original) {
    restoreMeasureDraft()
    return
  }
  const controller = new AbortController()
  const timer = window.setTimeout(async () => {
    try {
      const result = await props.previewMeasure?.({
        box: editor.box, original: editor.original, draft,
      }, controller.signal)
      if (result?.svg && !controller.signal.aborted
        && !editor.dismissed && editor.pendingDraft === null && props.svgFileId === fileId) {
        showMeasureDraft(editor, result)
      }
    } catch {
      // Incomplete input or a failed request leaves the last valid draft on screen.
    }
  }, 100)
  onCleanup(() => {
    window.clearTimeout(timer)
    controller.abort()
  })
})

function measureOriginalText(box: RenderPageMeasureBox): string {
  const start = box.source_start
  const end = box.source_end
  if (start === null || start === undefined || end === null || end === undefined) return ''
  const pageIndex = box.source_page_index
  if (pageIndex === null || pageIndex === undefined) return ''
  const pageText = props.measurePageTexts[pageIndex]
  if (typeof pageText !== 'string') return ''
  // Offsets are UTF-16 code units, matching JavaScript string indexes.
  return pageText.slice(start, end)
}

function measureKey(box: RenderPageMeasureBox): string {
  return `${box.part_index}:${box.index}`
}

function clearMeasureHotZones(): void {
  svgRoot()?.querySelectorAll('.measure-hot-zone').forEach((node) => node.remove())
}

/** Highlight the measure whose editor is open; clear it when it closes. */
function syncMeasureSelection(): void {
  const svg = svgRoot()
  if (!svg) return
  const editor = measureEditor.value
  const activeKey = editor && !editor.dismissed ? measureKey(editor.box) : null
  svg.querySelectorAll('.measure-hot-zone').forEach((node) => {
    if (node.getAttribute('data-measure-key') === activeKey) {
      node.classList.add('is-selected')
    } else {
      node.classList.remove('is-selected')
    }
  })
}

function canEditMeasure(box: RenderPageMeasureBox): boolean {
  if (box.source_start === null || box.source_start === undefined) return false
  if (box.source_end === null || box.source_end === undefined) return false
  const pageIndex = box.source_page_index
  if (pageIndex === null || pageIndex === undefined) return false
  return typeof props.measurePageTexts[pageIndex] === 'string'
}

function mountMeasureHotZones(): void {
  const svg = svgRoot()
  const content = svg?.querySelector<SVGGElement>('.publication-content')
  if (!svg || !content) return
  if (!props.editableMeasures) {
    clearMeasureHotZones()
    return
  }
  const previous = new Map(
    Array.from(content.querySelectorAll<SVGGraphicsElement>('.measure-hot-zone'))
      .map((rect) => [rect.getAttribute('data-measure-key'), rect]),
  )
  const boxes = draftPageBoxes.value ?? props.measureBoxes
  for (const box of boxes) {
    // A box without a resolvable source range cannot be edited safely.
    if (!canEditMeasure(box)) continue
    const key = measureKey(box)
    let rect = previous.get(key)
    if (rect) {
      previous.delete(key)
    } else {
      rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
      rect.setAttribute('class', 'measure-hot-zone')
      rect.setAttribute('data-measure-key', key)
      rect.addEventListener('click', (event) => {
        // Ctrl/Cmd-click takes priority and locates the original staff.
        if (event.ctrlKey || event.metaKey || mountedSvgFileId !== props.svgFileId) return
        const current = (draftPageBoxes.value ?? props.measureBoxes)
          .find((item) => measureKey(item) === key)
        if (!current) return
        event.stopPropagation()
        selectMeasure(current)
      })
      content.appendChild(rect)
    }
    for (const [name, value] of Object.entries({
      x: box.x, y: box.y, width: Math.max(1, box.width), height: Math.max(1, box.height),
    })) {
      if (rect.getAttribute(name) !== String(value)) rect.setAttribute(name, String(value))
    }
  }
  for (const rect of previous.values()) rect.remove()
  syncMeasureSelection()
}

function selectMeasure(box: RenderPageMeasureBox): void {
  const editor = measureEditor.value
  if (editor && !editor.dismissed) {
    if (measureKey(editor.box) === measureKey(box)) {
      editor.switchTarget = null
      measureTextareaRef.value?.focus({ preventScroll: true })
      return
    }
    if (editor.pendingDraft !== null || editor.preserveOnNextBoxes || measureDraft.value !== editor.original) {
      editor.switchTarget = box
      commitMeasureEdit()
      return
    }
  }
  openMeasureEditor(box)
}

function openMeasureEditor(box: RenderPageMeasureBox): void {
  const previous = measureEditor.value
  if (previous?.pendingDraft != null || previous?.preserveOnNextBoxes) return
  restoreMeasureDraft()
  const original = measureOriginalText(box)
  const draft = previous?.dismissed && measureKey(previous.box) === measureKey(box)
    && previous.original === original ? measureDraft.value : original
  measureEditor.value = {
    box,
    original,
    pendingDraft: null,
    selectionStart: original.length,
    selectionEnd: original.length,
    selectionDirection: 'none',
    restoreFocus: true,
    preserveOnNextBoxes: false,
    dismissed: false,
    switchTarget: null,
  }
  measureDraft.value = draft
  void nextTick(() => {
    const element = measureTextareaRef.value
    if (!element) return
    element.focus()
    element.setSelectionRange(element.value.length, element.value.length)
  })
}

function captureMeasureEditorState(): void {
  const editor = measureEditor.value
  const element = measureTextareaRef.value
  if (!editor || !element) return
  editor.selectionStart = element.selectionStart
  editor.selectionEnd = element.selectionEnd
  editor.selectionDirection = element.selectionDirection
  editor.restoreFocus = document.activeElement === element
}

function restoreMeasureEditorState(): void {
  const editor = measureEditor.value
  if (!editor) return
  void nextTick(() => {
    const element = measureTextareaRef.value
    if (!element || measureEditor.value !== editor) return
    if (editor.restoreFocus) element.focus({ preventScroll: true })
    element.setSelectionRange(
      editor.selectionStart,
      editor.selectionEnd,
      editor.selectionDirection,
    )
  })
}

function cancelMeasureEdit(): void {
  if (measureEditor.value?.pendingDraft != null) return
  restoreMeasureDraft()
  measureEditor.value = null
  measureDraft.value = ''
}

function refreshMeasureEditorBox(): void {
  const editor = measureEditor.value
  if (!editor?.preserveOnNextBoxes) return
  editor.preserveOnNextBoxes = false
  const target = editor.switchTarget
  if (target && !editor.dismissed) {
    editor.switchTarget = null
    const next = props.measureBoxes.find((box) =>
      measureKey(box) === measureKey(target) && box.source_page_index === target.source_page_index,
    )
    if (next && canEditMeasure(next)) {
      openMeasureEditor(next)
      return
    }
  }
  const nextBox = props.measureBoxes.find((box) => measureKey(box) === measureKey(editor.box))
  if (!nextBox || editor.dismissed) {
    cancelMeasureEdit()
    return
  }
  editor.box = nextBox
  const original = measureOriginalText(nextBox)
  if (measureDraft.value === editor.original) measureDraft.value = original
  editor.original = original
}

function commitMeasureEdit(): void {
  const editor = measureEditor.value
  if (!editor) return
  const start = editor.box.source_start
  const end = editor.box.source_end
  const draft = measureDraft.value
  if (start === null || start === undefined || end === null || end === undefined) return
  if (draft === editor.original || editor.pendingDraft !== null) return
  captureMeasureEditorState()
  editor.pendingDraft = draft
  emit('commit-measure', {
    box: editor.box,
    original: editor.original,
    draft,
    getSwitchTarget: () => editor.dismissed ? null : editor.switchTarget,
    onSettled: (accepted) => {
      if (measureEditor.value !== editor) return
      if (!accepted) {
        editor.pendingDraft = null
        restoreMeasureDraft()
        if (editor.switchTarget) editor.restoreFocus = true
        editor.switchTarget = null
        if (!editor.dismissed) restoreMeasureEditorState()
        return
      }
      if (editor.pendingDraft !== null) {
        editor.original = draft
        editor.pendingDraft = null
        editor.preserveOnNextBoxes = true
      }
    },
  })
}

function handleMeasureOutsideClick(event: MouseEvent): void {
  const editor = measureEditor.value
  if (!editor || editor.dismissed || !measureTextareaRef.value) return
  const wrapper = measureTextareaRef.value.closest('.measure-editor')
  const target = event.target
  if (target instanceof Node && wrapper?.contains(target)) return

  // Measure hot zones handle switching in their own click handler.
  if (!event.ctrlKey && !event.metaKey && target instanceof SVGGraphicsElement
    && target.closest('.measure-hot-zone') && svgHostRef.value?.contains(target)
    && mountedSvgFileId === props.svgFileId) return
  if (measureDraft.value !== editor.original || editor.pendingDraft !== null || editor.preserveOnNextBoxes) {
    editor.dismissed = true
    commitMeasureEdit()
    syncMeasureSelection()
  } else {
    cancelMeasureEdit()
  }
}

// The editor is a fixed-size box pinned just below its measure, so it does not
// grow with the page zoom the way an in-SVG overlay would.
const MEASURE_EDITOR_MIN_WIDTH = 260
const MEASURE_EDITOR_GAP = 6
// Padding, borders, the gap and the two action buttons: everything in the popup
// that is not the draft text itself.
const MEASURE_EDITOR_CHROME = 130
const MEASURE_EDITOR_HEIGHT = 40

let measureEditorCharWidthCache = 0
/** Advance of one character in the editor's monospace font, measured once. */
function measureEditorCharWidth(): number {
  if (measureEditorCharWidthCache > 0) return measureEditorCharWidthCache
  const context = document.createElement('canvas').getContext('2d')
  if (!context) return 7.8
  context.font = '13px ui-monospace, SFMono-Regular, Consolas, monospace'
  measureEditorCharWidthCache = context.measureText('0'.repeat(40)).width / 40
  return measureEditorCharWidthCache
}

// Position the editor under the measure, following zoom and pan. The zoom
// values are read explicitly so the computed re-evaluates when the view moves.
const measureEditorStyle = computed<CSSProperties>(() => {
  const editor = measureEditor.value
  if (!editor) return { display: 'none' }
  // Reactive dependencies: zoom/pan must reposition the editor.
  void zp.scale.value
  void zp.tx.value
  void zp.ty.value
  void draftPageBoxes.value
  const svg = svgRoot()
  const container = containerRef.value
  if (!svg || !container) return { display: 'none' }
  const key = measureKey(editor.box)
  const rect = svg.querySelector<SVGGraphicsElement>(`.measure-hot-zone[data-measure-key="${key}"]`)
  if (!rect) return { display: 'none' }
  const box = rect.getBoundingClientRect()
  const host = container.getBoundingClientRect()
  // Always one line: size the popup to the draft so it grows sideways, and
  // only fall back to scrolling once the draft exceeds what the viewport allows.
  const textWidth = Math.max(8, measureDraft.value.length) * measureEditorCharWidth()
  const desired = textWidth + MEASURE_EDITOR_CHROME
  const width = Math.min(desired, Math.max(MEASURE_EDITOR_MIN_WIDTH, host.width - 8))
  const estimatedHeight = MEASURE_EDITOR_HEIGHT
  // Centre horizontally on the measure, then keep it inside the viewport.
  let left = box.left - host.left + (box.width - width) / 2
  left = Math.max(4, Math.min(left, host.width - width - 4))
  let top = box.bottom - host.top + MEASURE_EDITOR_GAP
  // Flip above the measure when there is no room below it.
  if (top + estimatedHeight > host.height - 4) {
    const above = box.top - host.top - MEASURE_EDITOR_GAP - estimatedHeight
    if (above >= 4) top = above
    else top = Math.max(4, host.height - estimatedHeight - 4)
  }
  return {
    left: `${left}px`,
    top: `${top}px`,
    width: `${width}px`,
  }
})

function ocrBlockStyle(block: OcrTextBlock): CSSProperties {
  const bbox = block.bbox ?? [12, 12, 120, 36]
  const [x1, y1, x2, y2] = scaleBBoxToImage(bbox)
  const fontSize = block.fontSize ?? Math.max(10, (y2 - y1) * 0.78)
  return {
    transform: `translate3d(${x1}px, ${y1}px, 0)`,
    width: `${Math.max(24, x2 - x1)}px`,
    height: `${Math.max(18, y2 - y1)}px`,
    fontSize: `${fontSize}px`,
    cursor: props.editableOcr ? 'move' : 'default',
    pointerEvents: props.editableOcr ? 'auto' : 'none',
  }
}

function scaleBBoxToImage(bbox: number[]): number[] {
  if (Math.max(...bbox.map((value) => Math.abs(value))) <= 1.5) {
    return [bbox[0] * imgW.value, bbox[1] * imgH.value, bbox[2] * imgW.value, bbox[3] * imgH.value]
  }
  return bbox
}

function normalizeBBoxFromImage(bbox: number[]): number[] {
  return bbox.map((value) => Number(value.toFixed(3)))
}

function eventToImagePoint(event: MouseEvent): { x: number; y: number } | null {
  const el = containerRef.value
  if (!el) return null
  const rect = el.getBoundingClientRect()
  return {
    x: (event.clientX - rect.left - zp.tx.value) / zp.scale.value,
    y: (event.clientY - rect.top - zp.ty.value) / zp.scale.value,
  }
}

function noteSourceId(target: SVGGraphicsElement | null): string | null {
  if (!target?.classList.contains('source-anchor')) return null
  const noteIds = (target.getAttribute('data-source-role-note') ?? '')
    .split(/\s+/)
    .filter(Boolean)
  const restIds = (target.getAttribute('data-source-role-rest') ?? '')
    .split(/\s+/)
    .filter(Boolean)
  return noteIds[0] ?? restIds[0] ?? null
}

interface ScoreSourceHit {
  target: SVGGraphicsElement
  noteGlyph: SVGGraphicsElement | null
  box: SourceHitBox
}

function scoreTargetAtPoint(event: MouseEvent): ScoreSourceHit | null {
  const svg = svgRoot()
  const point = eventToImagePoint(event)
  if (!svg || !point) return null

  // Use each digit's own visible ink box. Resolve this before trusting the DOM
  // event target: invisible accessibility text can overlap another chord tone.
  const padding = 5 / Math.max(0.01, zp.scale.value)
  const candidates = Array.from(
    svg.querySelectorAll<SVGGraphicsElement>('.source-anchor [data-source-role="note"]'),
  ).flatMap((noteGlyph) => {
    const target = noteGlyph.closest<SVGGraphicsElement>('.source-anchor')
    const box = targetBBox(noteGlyph, svg)
    return target && noteSourceId(target) && box
      ? [{ value: { target, noteGlyph, box }, box }]
      : []
  })
  const hit = nearestSourceHitCandidate(candidates, point, padding)?.value
  if (hit) return hit

  // Duration lines, octave dots, and accidentals retain their owning event as
  // a fallback even when they lie outside the digit's padded hit box.
  // Measure hot zones sit above the score, so the raw event target can be a
  // zone rather than a note; look through the stack for the real anchor.
  const eventTarget = event.target as { closest?: (selector: string) => SVGGraphicsElement | null }
  let direct = eventTarget.closest?.('.source-anchor') ?? null
  if (!direct) {
    const stack = document.elementsFromPoint(event.clientX, event.clientY)
    for (const element of stack) {
      const anchor = element.closest<SVGGraphicsElement>('.source-anchor') ?? null
      if (anchor && noteSourceId(anchor)) {
        direct = anchor
        break
      }
    }
  }
  if (direct && noteSourceId(direct)) {
    const directCandidates = Array.from(
      direct.querySelectorAll<SVGGraphicsElement>('[data-source-role="note"]'),
    ).flatMap((noteGlyph) => {
      const box = targetBBox(noteGlyph, svg)
      return box ? [{ value: { target: direct, noteGlyph, box }, box }] : []
    })
    return nearestSourceHitCandidate(
      directCandidates,
      point,
      Number.POSITIVE_INFINITY,
    )?.value ?? null
  }
  return null
}

function handleScoreClick(event: MouseEvent): void {
  if (!props.sourceInteractionsEnabled || draftPageBoxes.value) return
  if (!(event.ctrlKey || event.metaKey)) return
  event.preventDefault()
  event.stopPropagation()
  const hit = scoreTargetAtPoint(event)
  updateSourceLinkHover(event)
  // The destination staff flashes after navigation; flashing the clicked
  // Jianpu glyph here made both sides pulse at the same time.

  // A chord has several note glyphs inside one event anchor. Prefer the
  // actually clicked pitch, but retain the event anchor's source-page scope.
  const noteGlyph = hit?.noteGlyph ?? null
  const glyphSourceId = (noteGlyph?.getAttribute('data-source-ids') ?? '')
    .split(/\s+/)
    .find(Boolean)
  const scopedGroupId = noteSourceId(hit?.target ?? null)
  emit('locate-source', scopedPublicationNoteSourceId(glyphSourceId, scopedGroupId))
}

function updateSourceLinkHover(event: MouseEvent, forceEnabled = false): void {
  if (!props.sourceInteractionsEnabled || draftPageBoxes.value) {
    clearSourceLinkHover()
    return
  }
  const enabled = forceEnabled || event.ctrlKey || event.metaKey
  const hit = enabled ? scoreTargetAtPoint(event) : null
  sourceLinkHover.value = hit !== null
  const svg = svgRoot()
  svg?.querySelectorAll('.source-link-hover-overlay').forEach((node) => node.remove())
  if (!sourceLinkHover.value || !svg || !hit) return
  const box = hit.box
  const pad = 1.5
  const frame = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
  frame.setAttribute('class', 'source-link-hover-overlay')
  frame.setAttribute('x', String(box.x - pad))
  frame.setAttribute('y', String(box.y - pad))
  frame.setAttribute('width', String(box.width + pad * 2))
  frame.setAttribute('height', String(box.height + pad * 2))
  svg.appendChild(frame)
}

function handleScoreMouseMove(event: MouseEvent): void {
  lastScorePointer = event
  updateSourceLinkHover(event)
}

function clearSourceLinkHover(): void {
  sourceLinkHover.value = false
  svgRoot()?.querySelectorAll('.source-link-hover-overlay').forEach((node) => node.remove())
}

function addBlockAtCursor(event: MouseEvent): void {
  if (!props.editableOcr || editingId.value) return
  const point = eventToImagePoint(event)
  if (!point) return
  const width = 120
  const height = 28
  const id = `ocr-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`
  const block: OcrTextBlock = {
    id,
    text: '',
    bbox: normalizeBBoxFromImage([point.x, point.y, point.x + width, point.y + height]),
    role: 'other',
    fontSize: Number((height * 0.78).toFixed(1)),
  }
  ocrBlocks.value = [...ocrBlocks.value, block]
  selectedId.value = id
  editingId.value = id
  editingText.value = ''
  nextTick(() => {
    containerRef.value?.querySelector<HTMLInputElement>('.ocr-edit-input')?.focus()
  })
}

function startDrag(block: OcrTextBlock, event: MouseEvent): void {
  if (!props.editableOcr || editingId.value) return
  const bbox = scaleBBoxToImage(block.bbox ?? [12, 12, 120, 36])
  dragging = {
    id: block.id,
    startClientX: event.clientX,
    startClientY: event.clientY,
    startBbox: bbox,
    startOffsetX: block.anchor?.offset_x ?? 0,
    startOffsetY: block.anchor?.offset_y ?? 0,
  }
  selectedId.value = block.id
  document.body.style.userSelect = 'none'
}

function startResize(block: OcrTextBlock, event: MouseEvent): void {
  if (!props.editableOcr || editingId.value) return
  const bbox = scaleBBoxToImage(block.bbox ?? [12, 12, 120, 36])
  resizing = {
    id: block.id,
    startClientX: event.clientX,
    startClientY: event.clientY,
    startBbox: bbox,
  }
  selectedId.value = block.id
  document.body.style.userSelect = 'none'
}

function onDragMove(event: MouseEvent): void {
  if (resizing) {
    const dx = (event.clientX - resizing.startClientX) / zp.scale.value
    const dy = (event.clientY - resizing.startClientY) / zp.scale.value
    const minW = 24
    const minH = 18
    updateBlock(resizing.id, {
      bbox: normalizeBBoxFromImage([
        resizing.startBbox[0],
        resizing.startBbox[1],
        Math.max(resizing.startBbox[0] + minW, resizing.startBbox[2] + dx),
        Math.max(resizing.startBbox[1] + minH, resizing.startBbox[3] + dy),
      ]),
      fontSize: Number((Math.max(minH, resizing.startBbox[3] + dy - resizing.startBbox[1]) * 0.78).toFixed(1)),
    }, false)
    return
  }
  if (!dragging) return
  const dx = (event.clientX - dragging.startClientX) / zp.scale.value
  const dy = (event.clientY - dragging.startClientY) / zp.scale.value
  updateBlock(dragging.id, {
    bbox: normalizeBBoxFromImage([
      dragging.startBbox[0] + dx,
      dragging.startBbox[1] + dy,
      dragging.startBbox[2] + dx,
      dragging.startBbox[3] + dy,
    ]),
  }, false)
}

function endDrag(): void {
  if (!dragging && !resizing) return
  const activeDrag = dragging
  const activeResize = resizing
  if (activeDrag) {
    const block = ocrBlocks.value.find((item) => item.id === activeDrag.id)
    if (block?.bbox) {
      emitTextAttachmentUpdate(block, {
        offsetX: activeDrag.startOffsetX + block.bbox[0] - activeDrag.startBbox[0],
        offsetY: activeDrag.startOffsetY + block.bbox[1] - activeDrag.startBbox[1],
      })
    }
  } else if (activeResize) {
    const block = ocrBlocks.value.find((item) => item.id === activeResize.id)
    if (block?.fontSize !== undefined) {
      emitTextAttachmentUpdate(block, { fontSize: block.fontSize })
    }
  }
  dragging = null
  resizing = null
  document.body.style.userSelect = ''
  emitOcr()
}

function startEditing(block: OcrTextBlock): void {
  if (!props.editableOcr) return
  selectedId.value = block.id
  editingId.value = block.id
  editingText.value = block.text
  nextTick(() => {
    containerRef.value?.querySelector<HTMLInputElement>('.ocr-edit-input')?.focus()
  })
}

function commitEditing(): void {
  if (!editingId.value) return
  const text = editingText.value.trim()
  if (!text) {
    removeBlock(editingId.value)
  } else {
    updateBlock(editingId.value, { text }, true)
    const block = ocrBlocks.value.find((item) => item.id === editingId.value)
    if (block) emitTextAttachmentUpdate(block, { text })
  }
  editingId.value = ''
  editingText.value = ''
}

function cancelEditing(): void {
  editingId.value = ''
  editingText.value = ''
}

function updateBlock(id: string, patch: Partial<OcrTextBlock>, emitNow: boolean): void {
  ocrBlocks.value = ocrBlocks.value.map((block) => (block.id === id ? { ...block, ...patch } : block))
  if (emitNow) emitOcr()
}

function removeBlock(id: string): void {
  const removed = ocrBlocks.value.find((block) => block.id === id)
  ocrBlocks.value = ocrBlocks.value.filter((block) => block.id !== id)
  if (selectedId.value === id) selectedId.value = ''
  if (removed) emitTextAttachmentUpdate(removed, { deleted: true })
  emitOcr()
}

function emitTextAttachmentUpdate(
  block: OcrTextBlock,
  patch: Omit<TextAttachmentUpdate, 'sourcePageIndex' | 'sourceAttachmentId'>,
): void {
  if (block.sourcePageIndex === undefined || !block.sourceAttachmentId) return
  emit('update:textAttachment', {
    sourcePageIndex: block.sourcePageIndex,
    sourceAttachmentId: block.sourceAttachmentId,
    ...patch,
  })
}

function emitOcr(): void {
  emit('update:ocrText', serializeOcrText(ocrBlocks.value))
}

function onKeyUp(event: KeyboardEvent): void {
  if (event.key === 'Control' || event.key === 'Meta') clearSourceLinkHover()
}

function onKeyDown(event: KeyboardEvent): void {
  if ((event.ctrlKey || event.metaKey) && lastScorePointer) {
    updateSourceLinkHover(lastScorePointer, true)
  }
  if (!props.editableOcr || editingId.value || !selectedId.value) return
  if (event.key !== 'Delete' && event.key !== 'Backspace') return
  event.preventDefault()
  removeBlock(selectedId.value)
}

async function loadSvg(url: string): Promise<void> {
  const generation = ++svgLoadGeneration
  svgLoadController?.abort()
  svgLoadController = null
  svgError.value = ''
  const editor = measureEditor.value
  const preserveEditor = editor !== null && (
    editor.preserveOnNextBoxes || (editor.pendingDraft !== null && !editor.dismissed)
  )
  if (!preserveEditor) {
    restoreMeasureDraft()
    canonicalSvg = null
    mountedSvgFileId = ''
    svgReady.value = false
    clearSourceLinkHover()
    clearMeasureHotZones()
    measureEditor.value = null
    measureDraft.value = ''
    lastScorePointer = null
    imgW.value = 0
    imgH.value = 0
    clearPlaybackHighlight()
    zp.unbind()
  }

  if (!url) return

  const controller = new AbortController()
  svgLoadController = controller
  const timeout = window.setTimeout(() => controller.abort(), 15000)
  try {
    const text = await fetchCachedFileText(url, controller.signal)
    if (generation !== svgLoadGeneration) return
    const safeSvg = sanitizeSvg(text)
    const mountedRoot = svgRoot()
    if (preserveEditor && mountedRoot && canonicalSvg && editor && !draftPageBoxes.value) {
      const key = measureKey(editor.box)
      const current = findMeasureGroup(mountedRoot, key)
      const updated = findMeasureGroup(safeSvg, key)
      if (current && updated && isLocalMeasureUpdate(canonicalSvg, safeSvg, key)) {
        current.replaceWith(document.importNode(updated, true))
        const drawing = safeSvg.getAttribute('data-layout-drawing')
        if (drawing) mountedRoot.setAttribute('data-layout-drawing', drawing)
        undoDraftSvg = null
        canonicalSvg = safeSvg
        mountedSvgFileId = url
        clearSourceLinkHover()
        mountMeasureHotZones()
        refreshMeasureEditorBox()
        applyPlaybackHighlight(false)
        return
      }
    }

    const size = readSvgSize(safeSvg)
    imgW.value = size.width
    imgH.value = size.height
    svgReady.value = true

    await nextTick()
    const mountedSvg = document.importNode(safeSvg, true)
    if (generation !== svgLoadGeneration) return
    svgHostRef.value?.replaceChildren(mountedSvg)
    canonicalSvg = safeSvg
    mountedSvgFileId = url
    undoDraftSvg = null
    draftPageBoxes.value = null
    mountMeasureHotZones()
    refreshMeasureEditorBox()
    applyPlaybackHighlight(false)
    if (preserveEditor && mountedRoot) return
    zp.bind()
    const savedView = props.persistViewState
      ? loadViewState(currentViewStateKey(url))
      : volatileViewState
    requestAnimationFrame(() => {
      if (generation !== svgLoadGeneration) return
      if (savedView && (!props.recenterOnResize || savedView.scale !== savedView.fitScale)) {
        zp.scale.value = savedView.scale
        zp.fitScale.value = savedView.fitScale ?? savedView.scale
        zp.tx.value = savedView.tx
        zp.ty.value = savedView.ty
        zp.applyTransform()
        zp.setAutoFit(false)
      } else {
        zp.fitToView()
      }
      applyPlaybackHighlight(false)
    })
  } catch {
    if (generation !== svgLoadGeneration) return
    if (preserveEditor) {
      restoreMeasureDraft()
    }
    svgReady.value = false
    svgError.value = t('components.publicationPreview.svgLoadFailed')
  } finally {
    window.clearTimeout(timeout)
    if (svgLoadController === controller) svgLoadController = null
  }
}

function readSvgSize(svg: SVGSVGElement): { width: number; height: number } {
  const viewBox = (svg.getAttribute('viewBox') || '').split(/\s+/).map(Number)
  const viewBoxWidth = viewBox.length === 4 && Number.isFinite(viewBox[2]) ? viewBox[2] : 0
  const viewBoxHeight = viewBox.length === 4 && Number.isFinite(viewBox[3]) ? viewBox[3] : 0
  return {
    width: parseSvgLength(svg.getAttribute('width')) || viewBoxWidth || 800,
    height: parseSvgLength(svg.getAttribute('height')) || viewBoxHeight || 600,
  }
}

function parseSvgLength(value: string | null): number {
  if (!value) return 0
  const match = value.match(/^-?\d+(?:\.\d+)?/)
  return match ? Number(match[0]) : 0
}

function svgRoot(): SVGSVGElement | null {
  return containerRef.value?.querySelector<SVGSVGElement>('.zp-inner svg') ?? null
}

function clearPlaybackHighlight(): void {
  svgRoot()?.querySelectorAll('.playback-current, .playback-group-highlight').forEach((node) => {
    node.classList.remove('playback-current')
    if (node.classList.contains('playback-group-highlight')) node.remove()
  })
}

async function highlightSource(sourceId: string): Promise<boolean> {
  if (!(await svgLoadGate.waitForLatest())) return false
  await nextTick()
  if (!(await svgLoadGate.waitForLatest())) return false
  const svg = svgRoot()
  if (!svg || !sourceId || draftPageBoxes.value) return false

  svg.querySelectorAll(".source-current").forEach((node) => {
    node.classList.remove("source-current")
  })

  const roleSelector = "[data-source-role=note], [data-source-role=rest], [data-source-role=octave-dot], [data-source-role=tie], [data-source-role=slur]"

  const anchors = Array.from(
    svg.querySelectorAll<SVGGraphicsElement>(".source-anchor"),
  ).filter((element) => sourceIdsOf(element).includes(sourceId))
  const targets: SVGGraphicsElement[] = []
  for (const anchor of anchors) {
    const notes = Array.from(anchor.children).filter(
      (child): child is SVGGraphicsElement => (
        child instanceof SVGGraphicsElement
        && child.getAttribute("data-source-role") === "note"
      ),
    )
    const roleIds = (anchor.getAttribute("data-source-role-note") ?? "")
      .split(/\s+/)
      .filter(Boolean)
    // Old cached SVGs put all chord ids on every digit. The complete ordered
    // role list still identifies the exact pitch without changing the score.
    const exactNote = notes.length > 1 && roleIds.length === notes.length
      ? notes[roleIds.indexOf(sourceId)]
      : undefined
    const descendants = Array.from(
      anchor.querySelectorAll<SVGGraphicsElement>(roleSelector),
    ).filter((element) => sourceIdsOf(element).includes(sourceId))
    const filtered = exactNote
      ? descendants.filter((element) => (
        element === exactNote
        || element.getAttribute("data-source-role") !== "note"
      ))
      : descendants
    targets.push(...filtered)
  }
  // Spans live outside note event anchors and must remain independently visible.
  for (const element of svg.querySelectorAll<SVGGraphicsElement>(roleSelector)) {
    const role = element.getAttribute("data-source-role")
    if (
      (role === "tie" || role === "slur")
      && sourceIdsOf(element).includes(sourceId)
    ) {
      targets.push(element)
    }
  }
  const resolvedTargets = targets.length ? [...new Set(targets)] : anchors
  if (!resolvedTargets.length) return false

  resolvedTargets.forEach((target) => target.classList.add("source-current"))
  keepTargetVisible(resolvedTargets[0]!)
  flashTargets(resolvedTargets)
  return true
}

function sourceIdsOf(element: SVGGraphicsElement): string[] {
  return (element.getAttribute('data-source-ids') ?? '').split(/\s+/).filter(Boolean)
}

function rootCoordinateBBox(
  target: SVGGraphicsElement,
  svg: SVGSVGElement,
): SourceHitBox | null {
  try {
    return coordinateBBox(target.getBBox(), target, svg)
  } catch {
    return null
  }
}

function coordinateBBox(
  box: SourceHitBox,
  coordinateElement: SVGGraphicsElement | SVGSVGElement,
  svg: SVGSVGElement,
): SourceHitBox | null {
  try {
    const targetMatrix = coordinateElement.getScreenCTM()
    const svgMatrix = svg.getScreenCTM()
    if (!targetMatrix || !svgMatrix) return null
    return transformSourceHitBox(box, svgMatrix.inverse().multiply(targetMatrix))
  } catch {
    return null
  }
}

defineExpose({ highlightSource })

function applyPlaybackHighlight(reveal: boolean): void {
  const svg = svgRoot()
  if (!svg || draftPageBoxes.value) return
  svg.querySelectorAll('.playback-current, .playback-group-highlight').forEach((node) => {
    node.classList.remove('playback-current')
    if (node.classList.contains('playback-group-highlight')) node.remove()
  })
  const targets = playbackTargets(svg, props.playbackPosition)
  if (!targets.length) return
  targets.forEach((target) => target.classList.add('playback-current'))
  const boxes = targets.map((target) => targetBBox(target, svg)).filter(
    (box): box is { x: number; y: number; width: number; height: number } => box !== null,
  )
  if (!boxes.length) return
  // Make one tight rectangle per staff row. Never union the vertical gap between parts.
  const rows: Array<{ boxes: typeof boxes }> = []
  for (const box of boxes) {
    const row = rows.find((candidate) => candidate.boxes.some((other) =>
      Math.min(box.y + box.height, other.y + other.height) - Math.max(box.y, other.y) > 0,
    ))
    if (row) row.boxes.push(box)
    else rows.push({ boxes: [box] })
  }
  for (const row of rows) {
    const left = Math.min(...row.boxes.map((box) => box.x)) - 3
    const top = Math.min(...row.boxes.map((box) => box.y)) - 3
    const right = Math.max(...row.boxes.map((box) => box.x + box.width)) + 3
    const bottom = Math.max(...row.boxes.map((box) => box.y + box.height)) + 3
    const frame = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
    frame.setAttribute('class', 'playback-group-highlight')
    frame.setAttribute('x', String(left))
    frame.setAttribute('y', String(top))
    frame.setAttribute('width', String(Math.max(1, right - left)))
    frame.setAttribute('height', String(Math.max(1, bottom - top)))
    svg.appendChild(frame)
  }
  if (reveal) keepTargetVisible(targets[0]!)
}
function keepTargetVisible(target: SVGGraphicsElement): void {
  const viewport = containerRef.value
  const svg = svgRoot()
  if (!viewport || !svg) return
  const box = targetBBox(target, svg)
  if (!box) return

  const margin = 32
  const scale = zp.scale.value
  const vw = viewport.clientWidth
  const vh = viewport.clientHeight
  const left = zp.tx.value + box.x * scale
  const right = zp.tx.value + (box.x + box.width) * scale
  const top = zp.ty.value + box.y * scale
  const bottom = zp.ty.value + (box.y + box.height) * scale
  const targetW = right - left
  const targetH = bottom - top
  const availW = vw - 2 * margin
  const availH = vh - 2 * margin

  if (targetW <= availW) {
    if (left < margin) {
      zp.tx.value += margin - left
    } else if (right > vw - margin) {
      zp.tx.value -= right - (vw - margin)
    }
  } else {
    zp.tx.value += (vw - targetW) / 2 - left
  }

  if (targetH <= availH) {
    if (top < margin) {
      zp.ty.value += margin - top
    } else if (bottom > vh - margin) {
      zp.ty.value -= bottom - (vh - margin)
    }
  } else {
    zp.ty.value += (vh - targetH) / 2 - top
  }

  zp.applyTransform()
}

function flashTargets(targets: SVGGraphicsElement[]): void {
  const svg = svgRoot()
  if (!svg || !targets.length) return
  const boxes = targets
    .map((target) => targetBBox(target, svg))
    .filter((box): box is SourceHitBox => !!box)
  flashBoxes(boxes)
}

function flashBoxes(boxes: SourceHitBox[]): void {
  const svg = svgRoot()
  if (!svg) return
  if (!boxes.length) return
  // Ties can produce separate occurrences. Frame each visible target tightly
  // instead of filling the unrelated space between their bounding boxes.
  const pad = 1
  svg.querySelectorAll(".source-flash-overlay").forEach((node) => node.remove())
  for (const box of boxes) {
    const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect")
    rect.setAttribute("class", "source-flash-overlay")
    rect.setAttribute("x", String(box.x - pad))
    rect.setAttribute("y", String(box.y - pad))
    rect.setAttribute("width", String(box.width + pad * 2))
    rect.setAttribute("height", String(box.height + pad * 2))
    svg.appendChild(rect)
    const cleanup = () => rect.remove()
    rect.addEventListener("animationend", cleanup, { once: true })
    setTimeout(cleanup, 1300)
  }
}

function targetBBox(
  target: SVGGraphicsElement,
  svg: SVGSVGElement,
): { x: number; y: number; width: number; height: number } | null {
  if (target.getAttribute('data-source-role') === 'note') {
    const cached = noteGlyphBBoxCache.get(target)
    if (cached) return cached
    // The SVG serializer already scales data-bbox into page coordinates. Use
    // the visible glyph paths themselves so nested page/glyph transforms and
    // font-metric rounding cannot move the hit area to another staff.
    const boxes = Array.from(target.querySelectorAll<SVGGraphicsElement>('path'))
      .map((path) => rootCoordinateBBox(path, svg))
      .filter((box): box is SourceHitBox => box !== null)
    if (boxes.length) {
      const left = Math.min(...boxes.map((box) => box.x))
      const top = Math.min(...boxes.map((box) => box.y))
      const right = Math.max(...boxes.map((box) => box.x + box.width))
      const bottom = Math.max(...boxes.map((box) => box.y + box.height))
      const box = { x: left, y: top, width: right - left, height: bottom - top }
      noteGlyphBBoxCache.set(target, box)
      return box
    }
  }
  const raw = target.getAttribute('data-bbox')
  if (raw) {
    const parts = raw.split(/\s+/).map(Number)
    if (parts.length === 4 && parts.every((value) => Number.isFinite(value))) {
      const box = { x: parts[0]!, y: parts[1]!, width: parts[2]!, height: parts[3]! }
      return box
    }
  }
  return rootCoordinateBBox(target, svg)
}

watch(svgUrl, (url, prevUrl) => {
  if (prevUrl && svgReady.value) {
    const viewState = {
      scale: zp.scale.value,
      fitScale: zp.fitScale.value,
      tx: zp.tx.value,
      ty: zp.ty.value,
    }
    if (props.persistViewState) {
      saveViewState(loadedViewStateKey, viewState)
    } else {
      volatileViewState = viewState
    }
  }
  loadedViewStateKey = currentViewStateKey(url)
  showOcrOverlay.value = settings.showOcrOverlay && props.ocrOverlayAllowed
  svgLoadGate.track(loadSvg(url))
}, { immediate: true })

watch(() => props.sourceInteractionsEnabled, (enabled) => {
  if (!enabled) clearSourceLinkHover()
})

watch(() => props.ocrOverlayAllowed, (allowed) => {
  showOcrOverlay.value = allowed && settings.showOcrOverlay
})

watch(() => props.viewStateKey, () => {
  const nextKey = currentViewStateKey()
  if (nextKey === loadedViewStateKey) return
  if (svgReady.value && props.persistViewState) {
    saveViewState(nextKey, {
      scale: zp.scale.value,
      fitScale: zp.fitScale.value,
      tx: zp.tx.value,
      ty: zp.ty.value,
    })
  }
  loadedViewStateKey = nextKey
})

watch(() => props.playbackPosition.onsetTick, () => {
  nextTick(() => applyPlaybackHighlight(true))
})

watch(() => props.ocrText, (value) => {
  ocrBlocks.value = parseOcrText(value || '')
}, { immediate: true })

watch(
  [() => props.measureBoxes, () => props.editableMeasures],
  ([boxes], [previousBoxes]) => {
    if (!svgReady.value || mountedSvgFileId !== props.svgFileId) return
    const editor = measureEditor.value
    if (editor && boxes !== previousBoxes && editor.preserveOnNextBoxes) {
      refreshMeasureEditorBox()
    } else if (boxes !== previousBoxes && !editor?.pendingDraft) {
      cancelMeasureEdit()
    }
    mountMeasureHotZones()
  },
)

// Keep the highlighted measure in step with the open editor.
watch(measureEditor, () => {
  syncMeasureSelection()
})

onMounted(() => {
  if (svgReady.value) {
    zp.unbind()
    zp.bind()
    requestAnimationFrame(() => {
      zp.fitToView()
      applyPlaybackHighlight(false)
    })
  }
  window.addEventListener('mousemove', onDragMove)
  window.addEventListener('mouseup', endDrag)
  window.addEventListener('keydown', onKeyDown)
  window.addEventListener('keyup', onKeyUp)
  document.addEventListener('click', handleMeasureOutsideClick, true)
})
onUnmounted(() => {
  if (svgUrl.value && svgReady.value && props.persistViewState) {
    saveViewState(currentViewStateKey(), {
      scale: zp.scale.value,
      fitScale: zp.fitScale.value,
      tx: zp.tx.value,
      ty: zp.ty.value,
    })
  }
  svgLoadGeneration += 1
  svgLoadController?.abort()
  svgLoadController = null
  svgLoadGate.dispose()
  zp.unbind()
  window.removeEventListener('mousemove', onDragMove)
  window.removeEventListener('mouseup', endDrag)
  window.removeEventListener('keydown', onKeyDown)
  window.removeEventListener('keyup', onKeyUp)
  document.removeEventListener('click', handleMeasureOutsideClick, true)
})
</script>

<style scoped>
.svg-preview {
  flex: 1;
  min-height: 0;
  display: flex;
  position: relative;
}

.preview-viewport {
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  cursor: default;
  position: relative;
}

.zp-inner {
  position: absolute;
  top: 0;
  left: 0;
  display: inline-block;
}

.layout-bottom-guides {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.layout-bottom-guides line {
  stroke: var(--text-tertiary, #94a3b8);
  stroke-dasharray: 5 5;
  vector-effect: non-scaling-stroke;
}

.layout-bottom-guides line.active {
  stroke: var(--accent, #4c6ef5);
  stroke-width: 1.5;
  stroke-dasharray: none;
}

.svg-inline,
.svg-inline :deep(svg) {
  display: block;
  /* Without this, hovering the score's own <text> glyphs shows the text
     cursor even where no hot zone covers them. */
  user-select: none;
}

.svg-inline :deep(svg) {
  max-width: none;
  max-height: none;
}

.theme-dark .svg-inline :deep(.page-background) {
  fill: var(--score-preview-paper);
}

.svg-inline.source-link-active,
.svg-inline.source-link-active :deep(.source-anchor) {
  cursor: pointer;
}

.svg-inline :deep(.source-anchor text[opacity="0"]) {
  pointer-events: none;
}

.svg-inline :deep(.playback-group-highlight) {
  fill: rgba(224, 82, 82, 0.08);
  stroke: #e05252;
  stroke-width: 2;
  rx: 3;
  pointer-events: none;
}

.svg-inline :deep(.playback-note.playback-current .note),
.svg-inline :deep(.source-anchor.source-current .note),
.svg-inline :deep(.playback-note.playback-current .accidental),
.svg-inline :deep(.source-anchor.source-current .accidental),
.svg-inline :deep(.playback-note.playback-current .dynamic),
.svg-inline :deep(.source-anchor.source-current .dynamic),
.svg-inline :deep(.playback-note.playback-current .ornament),
.svg-inline :deep(.source-anchor.source-current .ornament),
.svg-inline :deep(.playback-note.playback-current .technical),
.svg-inline :deep(.source-anchor.source-current .technical),
.svg-inline :deep(.playback-note.playback-current .technique-mark),
.svg-inline :deep(.source-anchor.source-current .technique-mark),
.svg-inline :deep(.playback-note.playback-current .performance-mark-fill),
.svg-inline :deep(.source-anchor.source-current .performance-mark-fill),
.svg-inline :deep(.playback-note.playback-current .lyric),
.svg-inline :deep(.source-anchor.source-current .lyric) {
  fill: #d97706;
}

.svg-inline :deep([data-source-role].source-current path),
.svg-inline :deep([data-source-role].source-current text) {
  fill: #d97706;
}

.svg-inline :deep(line[data-source-role].source-current),
.svg-inline :deep(path[data-source-role].source-current) {
  stroke: #d97706;
}

.svg-inline :deep(.playback-note.playback-current .performance-mark-stroke),
.svg-inline :deep(.source-anchor.source-current .performance-mark-stroke) {
  stroke: #d97706;
}

.svg-inline :deep(.playback-note.playback-current .duration-line),
.svg-inline :deep(.source-anchor.source-current .duration-line),
.svg-inline :deep(.playback-note.playback-current .extension-line),
.svg-inline :deep(.source-anchor.source-current .extension-line),
.svg-inline :deep(.playback-note.playback-current .tie),
.svg-inline :deep(.source-anchor.source-current .tie),
.svg-inline :deep(.playback-note.playback-current .slur),
.svg-inline :deep(.source-anchor.source-current .slur),
.svg-inline :deep(.playback-note.playback-current .articulation),
.svg-inline :deep(.source-anchor.source-current .articulation) {
  stroke: #d97706;
}

.svg-inline :deep(.playback-note.playback-current .octave-dot),
.svg-inline :deep(.source-anchor.source-current .octave-dot),
.svg-inline :deep(.playback-note.playback-current .rhythm-dot),
.svg-inline :deep(.source-anchor.source-current .rhythm-dot),
.svg-inline :deep(.playback-note.playback-current .staccato),
.svg-inline :deep(.source-anchor.source-current .staccato) {
  fill: #d97706;
}

.svg-inline :deep([data-source-role="octave-dot"].source-current) {
  fill: #d97706;
}

.svg-inline :deep([data-source-role="tie"].source-current),
.svg-inline :deep([data-source-role="slur"].source-current) {
  fill: #d97706;
  stroke: #d97706;
}

.svg-inline :deep(.source-link-hover-overlay) {
  fill: rgba(37, 99, 235, 0.14);
  stroke: #2563eb;
  stroke-width: 2;
  vector-effect: non-scaling-stroke;
  pointer-events: none;
}

.svg-inline :deep(.source-flash-overlay) {
  fill: rgba(217, 119, 6, 0.22);
  stroke: #d97706;
  stroke-width: 1.5;
  vector-effect: non-scaling-stroke;
  pointer-events: none;
  animation: source-flash 1.2s ease-out forwards;
}

@keyframes source-flash {
  0% { opacity: 0; }
  10% { opacity: 1; }
  40% { opacity: 0; }
  55% { opacity: 1; }
  85% { opacity: 0; }
  100% { opacity: 0; }
}

.svg-inline :deep(.measure-hot-zone) {
  fill: transparent;
  stroke: transparent;
  stroke-width: 1.5;
  /* A click opens the measure editor, so show the clickable affordance. The
     text cursor implied the score itself was selectable text. */
  cursor: pointer;
  transition: fill 0.12s, stroke 0.12s;
}

.svg-inline :deep(.measure-hot-zone:hover) {
  fill: rgba(37, 99, 235, 0.06);
  stroke: rgba(37, 99, 235, 0.45);
}

/* The measure being edited stays highlighted while its editor is open, so the
   popup does not look detached from what it edits. */
.svg-inline :deep(.measure-hot-zone.is-selected) {
  fill: rgba(37, 99, 235, 0.12);
  stroke: rgba(37, 99, 235, 0.85);
  stroke-width: 2;
}

.measure-editor {
  position: absolute;
  z-index: 6;
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 8px;
  box-sizing: border-box;
  padding: 5px 7px;
  border: 1.5px solid var(--accent);
  border-radius: 7px;
  background: #fff;
  box-shadow:
    0 4px 14px rgba(15, 23, 42, 0.18),
    0 0 0 2px color-mix(in srgb, var(--accent) 12%, transparent);
}

.measure-editor-textarea {
  flex: 1 1 auto;
  min-width: 0;
  height: 28px;
  padding: 4px 8px;
  border: 1px solid var(--border);
  border-radius: 5px;
  outline: none;
  background: #fff;
  color: #181818;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 13px;
  line-height: 18px;
  /* Always one line: grow sideways instead of wrapping, and never scroll
     vertically. A horizontal scrollbar only appears once the draft is wider
     than the viewport allows. */
  white-space: pre;
  overflow-x: auto;
  overflow-y: hidden;
  resize: none;
}

.theme-dark .measure-editor {
  background: var(--bg-elevated);
}

.theme-dark .measure-editor-textarea {
  background: var(--bg-base);
  color: var(--text-primary);
}

.measure-editor-textarea:focus {
  border-color: var(--accent);
}


.measure-editor-actions {
  display: flex;
  flex: none;
  gap: 3px;
}

.measure-editor-action {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: 5px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 14px;
  line-height: 1;
  transition: background 0.12s, border-color 0.12s, color 0.12s, transform 0.08s;
}

.measure-editor-action:hover {
  border-color: var(--accent);
  background: color-mix(in srgb, var(--accent) 16%, transparent);
  color: var(--accent);
}

.measure-editor-action:active {
  transform: scale(0.9);
}

.measure-editor-action.is-primary {
  border-color: var(--accent);
  background: var(--accent);
  color: #fff;
}

.measure-editor-action.is-primary:hover {
  /* The primary button is already filled, so darkening the fill is what reads
     as hover here; a border-only change is invisible against it. */
  border-color: color-mix(in srgb, var(--accent) 78%, #000);
  background: color-mix(in srgb, var(--accent) 78%, #000);
  color: #fff;
}

.svg-loading {
  width: 160px;
  height: 80px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-tertiary);
  font-size: 12px;
}

.svg-error {
  color: var(--danger, #ef4444);
}

.ocr-edit-block {
  position: absolute;
  top: 0;
  left: 0;
  z-index: 3;
  user-select: none;
  border: 1px solid transparent;
  background: transparent;
  color: #111827;
  font-family: "Microsoft YaHei", SimSun, Arial, sans-serif;
  text-align: left;
  padding: 0 2px;
  line-height: 1;
  overflow: visible;
  white-space: nowrap;
}

.ocr-edit-block:hover,
.ocr-edit-block.selected {
  border-color: var(--accent);
  background: rgba(255, 255, 255, 0.68);
}

.ocr-edit-input {
  width: 100%;
  user-select: text;
  min-width: 80px;
  height: 100%;
  border: 0;
  outline: 1px solid var(--accent);
  background: #fff;
  color: #111827;
  font: inherit;
  padding: 0 2px;
}

.ocr-resize-handle {
  position: absolute;
  right: -5px;
  bottom: -5px;
  width: 10px;
  height: 10px;
  border-radius: 2px;
  border: 1px solid var(--accent);
  background: #fff;
  cursor: nwse-resize;
}

.svg-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--text-tertiary);
  font-size: 13px;
}

.zoom-bar {
  position: absolute;
  bottom: 8px;
  right: 8px;
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 3px 6px;
  border-radius: 6px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  box-shadow: 0 2px 6px rgba(0, 0, 0, 0.08);
  z-index: 5;
}

.zoom-label {
  font-size: 11px;
  color: var(--text-tertiary);
  min-width: 32px;
  text-align: center;
  font-variant-numeric: tabular-nums;
}

.zoom-btn {
  border: 0;
  background: transparent;
  color: var(--text-secondary);
  font-size: 11px;
  cursor: pointer;
  padding: 2px 6px;
  border-radius: 4px;
}

.zoom-btn:hover {
  background: var(--accent-light);
  color: var(--accent);
}

.zoom-btn.active {
  background: var(--accent-light);
  color: var(--accent);
}
</style>
