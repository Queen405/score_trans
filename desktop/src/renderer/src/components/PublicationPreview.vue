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
          :key="svgUrl"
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
        <div
          v-if="measureEditor"
          class="measure-editor"
          :style="measureEditorStyle"
          @mousedown.stop
          @click.stop
          @focusout="handleMeasureEditorFocusOut"
        >
          <div class="measure-editor-head">
            <span class="measure-editor-title">
              {{ measureEditorTitle }}
            </span>
            <span class="measure-editor-shortcut">
              {{ t('components.jianpuInlineEditor.shortcut') }}
            </span>
          </div>
          <div
            v-if="measurePreviewVisible"
            class="measure-editor-preview"
          >
            <div
              v-if="measurePreviewSvg"
              ref="measurePreviewHostRef"
              class="measure-editor-preview-svg"
            />
            <div
              v-else-if="measurePreviewError"
              class="measure-editor-preview-error"
            >
              {{ measurePreviewError }}
            </div>
            <div
              v-else
              class="measure-editor-preview-pending"
            >
              {{ t('components.jianpuInlineEditor.rendering') }}
            </div>
          </div>
          <textarea
            ref="measureTextareaRef"
            v-model="measureDraft"
            class="measure-editor-textarea"
            rows="1"
            spellcheck="false"
            @keydown.esc.prevent="cancelMeasureEdit"
            @keydown.ctrl.enter.prevent="commitMeasureEdit"
            @keydown.meta.enter.prevent="commitMeasureEdit"
          />
          <div class="measure-editor-actions">
            <button
              type="button"
              class="measure-editor-action"
              @click="cancelMeasureEdit"
            >
              {{ t('common.action.cancel') }}
            </button>
            <button
              type="button"
              class="measure-editor-action is-primary"
              @click="commitMeasureEdit"
            >
              {{ t('components.jianpuInlineEditor.done') }}
            </button>
          </div>
        </div>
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
import { renderApi } from '../api/render'
import type { LayoutPagePreview } from '../utils/layoutPreview'
import type { RenderPageMeasureBox } from '../models/types'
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
interface MeasureEditCommit {
  sourceStart: number
  sourceEnd: number
  original: string
  draft: string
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
const measureEditor = ref<{
  box: RenderPageMeasureBox
  original: string
} | null>(null)
const measureDraft = ref('')
const measureHotZonesReady = ref(false)

const measureEditorTitle = computed(() => {
  const editor = measureEditor.value
  if (!editor) return ''
  const number = editor.box.measure_number
  return number === null || number === undefined
    ? t('components.jianpuInlineEditor.measureEditorTitle', { n: '?' })
    : t('components.jianpuInlineEditor.measureEditorTitle', { n: number })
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
  measureHotZonesReady.value = false
}

function canEditMeasure(box: RenderPageMeasureBox): boolean {
  if (box.source_start === null || box.source_start === undefined) return false
  if (box.source_end === null || box.source_end === undefined) return false
  const pageIndex = box.source_page_index
  if (pageIndex === null || pageIndex === undefined) return false
  return typeof props.measurePageTexts[pageIndex] === 'string'
}

function mountMeasureHotZones(): void {
  clearMeasureHotZones()
  if (!props.editableMeasures) return
  const svg = svgRoot()
  const content = svg?.querySelector<SVGGElement>('.publication-content')
  if (!svg || !content) return
  for (const box of props.measureBoxes) {
    // A box without a resolvable source range cannot be edited safely.
    if (!canEditMeasure(box)) continue
    const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
    rect.setAttribute('class', 'measure-hot-zone')
    rect.setAttribute('x', String(box.x))
    rect.setAttribute('y', String(box.y))
    rect.setAttribute('width', String(Math.max(1, box.width)))
    rect.setAttribute('height', String(Math.max(1, box.height)))
    rect.setAttribute('data-measure-key', measureKey(box))
    rect.addEventListener('click', (event) => {
      event.stopPropagation()
      openMeasureEditor(box)
    })
    content.appendChild(rect)
  }
  measureHotZonesReady.value = true
}

function openMeasureEditor(box: RenderPageMeasureBox): void {
  const original = measureOriginalText(box)
  measureEditor.value = { box, original }
  measureDraft.value = original
  scheduleMeasurePreview()
  void nextTick(() => {
    const element = measureTextareaRef.value
    if (!element) return
    element.focus()
    element.setSelectionRange(element.value.length, element.value.length)
  })
}

function cancelMeasureEdit(): void {
  clearMeasurePreview()
  measureEditor.value = null
  measureDraft.value = ''
}

function commitMeasureEdit(): void {
  const editor = measureEditor.value
  if (!editor) return
  const start = editor.box.source_start
  const end = editor.box.source_end
  const draft = measureDraft.value
  clearMeasurePreview()
  measureEditor.value = null
  measureDraft.value = ''
  if (start === null || start === undefined || end === null || end === undefined) return
  if (draft === editor.original) return
  emit('commit-measure', {
    sourceStart: start,
    sourceEnd: end,
    original: editor.original,
    draft,
  })
}

function handleMeasureEditorFocusOut(event: FocusEvent): void {
  const wrapper = event.currentTarget as HTMLElement
  const next = event.relatedTarget
  // The editor's own buttons handle commit/cancel on click.
  if (next instanceof Node && wrapper.contains(next)) return
  commitMeasureEdit()
}

// --- Instant measure preview ----------------------------------------------
// Rendering one measure slice costs ~3 ms server-side, so the preview can
// follow typing. Requests are debounced and stale ones aborted so a fast
// typist never sees an older frame land after a newer one.
const measurePreviewSvg = ref('')
const measurePreviewHostRef = ref<HTMLElement>()
const measurePreviewError = ref('')
let measurePreviewTimer: ReturnType<typeof setTimeout> | null = null
let measurePreviewController: AbortController | null = null
let measurePreviewSeq = 0

const measurePreviewVisible = computed(() => measureEditor.value !== null)

function clearMeasurePreview(): void {
  if (measurePreviewTimer !== null) {
    clearTimeout(measurePreviewTimer)
    measurePreviewTimer = null
  }
  measurePreviewController?.abort()
  measurePreviewController = null
  measurePreviewSeq += 1
  measurePreviewSvg.value = ''
  measurePreviewError.value = ''
}

function scheduleMeasurePreview(): void {
  const editor = measureEditor.value
  if (!editor) return
  if (measurePreviewTimer !== null) clearTimeout(measurePreviewTimer)
  const seq = ++measurePreviewSeq
  measurePreviewTimer = setTimeout(() => {
    measurePreviewTimer = null
    void runMeasurePreview(editor, seq)
  }, 90)
}

async function runMeasurePreview(
  editor: { box: RenderPageMeasureBox },
  seq: number,
): Promise<void> {
  measurePreviewController?.abort()
  const controller = new AbortController()
  measurePreviewController = controller
  const pageIndex = editor.box.source_page_index
  const context = pageIndex == null ? '' : measurePageContext(pageIndex)
  const result = await renderApi.measurePreview(
    {
      measure_text: measureDraft.value,
      context,
      initial_measure_number: editor.box.measure_number ?? 1,
      jianpu_break_beams_at_beat: settings.jianpuBreakBeamsAtBeat,
    },
    controller.signal,
  )
  // A newer request superseded this one.
  if (seq !== measurePreviewSeq) return
  if (result.data?.svg) {
    try {
      const node = sanitizeSvg(result.data.svg)
      measurePreviewSvg.value = node.outerHTML
      measurePreviewError.value = ''
      await nextTick()
      if (seq !== measurePreviewSeq) return
      measurePreviewHostRef.value?.replaceChildren(node)
    } catch {
      measurePreviewSvg.value = ''
      measurePreviewError.value = ''
    }
    return
  }
  measurePreviewSvg.value = ''
  measurePreviewError.value = result.data?.error?.message ?? result.error?.message ?? ''
}

// Header context (key/time signature etc.) that precedes the measure in its
// source page, so the slice parses with the right meter.
function measurePageContext(pageIndex: number): string {
  const pageText = props.measurePageTexts[pageIndex]
  if (typeof pageText !== 'string') return ''
  const lines: string[] = []
  for (const line of pageText.split(/\r?\n/)) {
    const trimmed = line.trim()
    if (!trimmed) continue
    // Stop at the first bar: everything after is measure content.
    if (trimmed.startsWith('|')) break
    if (trimmed.startsWith('//')) continue
    lines.push(line)
    if (/^\d+\s*\/\s*\d+$/.test(trimmed) || /^1\s*=/.test(trimmed)) {
      // Key and meter are enough context for a single measure.
      if (lines.some((item) => /^\d+\s*\/\s*\d+$/.test(item.trim()))) break
    }
  }
  return lines.join('\n')
}

watch(measureDraft, () => {
  if (!measureEditor.value) return
  scheduleMeasurePreview()
})

// Position the HTML editor over the measure's on-screen rectangle.
const measureEditorStyle = computed<CSSProperties>(() => {
  const editor = measureEditor.value
  if (!editor) return { display: 'none' }
  const svg = svgRoot()
  const container = containerRef.value
  if (!svg || !container) return { display: 'none' }
  const rect = svg.querySelector<SVGGraphicsElement>(
    `.measure-hot-zone[data-measure-key="${measureKey(editor.box)}"]`,
  )
  if (!rect) return { display: 'none' }
  const box = rect.getBoundingClientRect()
  const host = container.getBoundingClientRect()
  const minWidth = 168
  const minHeight = 84
  let left = box.left - host.left
  let top = box.top - host.top
  const width = Math.max(minWidth, box.width)
  const height = Math.max(minHeight, box.height)
  // Keep the editor inside the viewport.
  left = Math.max(4, Math.min(left, host.width - width - 4))
  top = Math.max(4, Math.min(top, host.height - height - 4))
  return {
    left: `${left}px`,
    top: `${top}px`,
    minWidth: `${width}px`,
    minHeight: `${height}px`,
  }
})

function ocrBlockStyle(block: OcrTextBlock): CSSProperties {
  const bbox = block.bbox ?? [12, 12, 120, 36]
  const [x1, y1, x2, y2] = scaleBBoxToImage(bbox)
  const fontSize = block.fontSize ?? Math.max(10, (y2 - y1) * 0.78)
  return {
    left: `${x1}px`,
    top: `${y1}px`,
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
  const eventTarget = event.target as { closest?: (selector: string) => SVGGraphicsElement | null }
  const direct = eventTarget.closest?.('.source-anchor') ?? null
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
  if (!props.sourceInteractionsEnabled) return
  if (!(event.ctrlKey || event.metaKey)) return
  event.preventDefault()
  event.stopPropagation()
  const hit = scoreTargetAtPoint(event)
  updateSourceLinkHover(event)
  if (hit) flashBoxes([hit.box])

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
  if (!props.sourceInteractionsEnabled) {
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
  svgReady.value = false
  svgError.value = ''
  clearSourceLinkHover()
  clearMeasureHotZones()
  clearMeasurePreview()
  measureEditor.value = null
  measureDraft.value = ''
  lastScorePointer = null
  imgW.value = 0
  imgH.value = 0
  clearPlaybackHighlight()
  zp.unbind()

  if (!url) return

  const controller = new AbortController()
  svgLoadController = controller
  const timeout = window.setTimeout(() => controller.abort(), 15000)
  try {
    const text = await fetchCachedFileText(url, controller.signal)
    if (generation !== svgLoadGeneration) return
    const safeSvg = sanitizeSvg(text)

    const size = readSvgSize(safeSvg)
    imgW.value = size.width
    imgH.value = size.height
    svgReady.value = true

    await nextTick()
    const mountedSvg = document.importNode(safeSvg, true)
    if (generation !== svgLoadGeneration) return
    svgHostRef.value?.replaceChildren(mountedSvg)
    mountMeasureHotZones()
    applyPlaybackHighlight(false)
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
  if (!svg || !sourceId) return false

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
  if (!svg) return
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
  () => {
    if (!svgReady.value) return
    // A pending edit's offsets belong to the previous document revision.
    measureEditor.value = null
    measureDraft.value = ''
    clearMeasurePreview()
    mountMeasureHotZones()
  },
)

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
  clearMeasurePreview()
  svgLoadGate.dispose()
  zp.unbind()
  window.removeEventListener('mousemove', onDragMove)
  window.removeEventListener('mouseup', endDrag)
  window.removeEventListener('keydown', onKeyDown)
  window.removeEventListener('keyup', onKeyUp)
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
}

.svg-inline :deep(svg) {
  max-width: none;
  max-height: none;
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
  cursor: text;
  transition: fill 0.12s, stroke 0.12s;
}

.svg-inline :deep(.measure-hot-zone:hover) {
  fill: rgba(37, 99, 235, 0.06);
  stroke: rgba(37, 99, 235, 0.45);
}

.measure-editor {
  position: absolute;
  z-index: 6;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 5px 7px 6px;
  border: 1.5px solid var(--accent);
  border-radius: 6px;
  background: #fff;
  box-shadow:
    0 4px 14px rgba(15, 23, 42, 0.18),
    0 0 0 2px color-mix(in srgb, var(--accent) 12%, transparent);
}

.measure-editor-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
  color: var(--text-secondary);
  font-size: 10px;
  line-height: 1.2;
}

.measure-editor-title {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.measure-editor-shortcut {
  flex: none;
  color: var(--text-tertiary);
  font-size: 9px;
}

.measure-editor-textarea {
  flex: 1;
  width: 100%;
  min-height: 28px;
  padding: 3px 5px;
  border: 1px solid var(--border);
  border-radius: 4px;
  outline: none;
  background: #fff;
  color: #181818;
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Consolas, monospace);
  font-size: 11px;
  line-height: 1.45;
  resize: none;
}

.measure-editor-preview {
  flex: none;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 34px;
  padding: 2px 4px;
  border: 1px dashed var(--border);
  border-radius: 4px;
  background: #fff;
  overflow: hidden;
}

.measure-editor-preview-svg {
  width: 100%;
}

.measure-editor-preview-svg :deep(svg) {
  display: block;
  width: 100%;
  height: auto;
  max-height: 64px;
}

.measure-editor-preview-error,
.measure-editor-preview-pending {
  color: var(--danger, #ef4444);
  font-size: 10px;
  line-height: 1.4;
  text-align: center;
}

.measure-editor-preview-pending {
  color: var(--text-tertiary);
}

.measure-editor-textarea:focus {
  border-color: var(--accent);
}

.measure-editor-actions {
  display: flex;
  flex: none;
  justify-content: flex-end;
  gap: 4px;
}

.measure-editor-action {
  padding: 1px 7px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  font-size: 10px;
  line-height: 1.5;
}

.measure-editor-action:hover {
  border-color: var(--accent);
  color: var(--accent);
}

.measure-editor-action.is-primary {
  border-color: var(--accent);
  background: var(--accent);
  color: #fff;
}

.measure-editor-action.is-primary:hover {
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
  z-index: 3;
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
