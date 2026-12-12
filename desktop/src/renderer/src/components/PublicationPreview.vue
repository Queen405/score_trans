<template>
  <div
    v-if="svgUrl || keepPaperVisible"
    class="svg-preview"
  >
    <div
      ref="containerRef"
      class="preview-viewport"
      :class="{ 'preview-viewport-paper': keepPaperVisible }"
      @click="handleScoreClick"
      @mousemove="handleScoreMouseMove"
      @mouseleave="clearSourceLinkHover"
      @dblclick="addBlockAtCursor"
    >
      <div
        v-if="keepPaperVisible && !svgReady"
        class="preview-paper"
        aria-hidden="true"
      />
      <div
        v-if="keepPaperVisible && svgError"
        class="preview-paper-error"
        role="alert"
      >
        {{ svgError }}
      </div>
      <div class="zp-inner">
        <div
          v-if="svgReady || keepPaperVisible"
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
        <layout-guide-overlay
          v-if="svgReady && visibleLayoutGuide"
          v-bind="visibleLayoutGuide"
          :width="imgW"
          :height="imgH"
          :scale="zp.scale.value"
        />
      </div>
      <template v-if="hoveredMeasure">
        <div
          ref="measureHoverRef"
          class="measure-hover"
          aria-hidden="true"
        />
        <!-- Use the editor's intrinsic size to reserve the same gap between staves. -->
        <div
          ref="measureSizerRef"
          class="measure-popup measure-sizer"
          aria-hidden="true"
        >
          <pre class="measure-highlight">{{ measureOriginalText(hoveredMeasure) }}</pre>
        </div>
      </template>
      <div
        v-if="measureEditor"
        ref="measureSelectionRef"
        class="measure-selection"
        aria-hidden="true"
      />
      <div
        v-if="measureEditor"
        ref="measurePopupRef"
        class="measure-popup measure-editor"
        :class="{ 'has-error': measureDraftError }"
        @mousedown.stop
        @click.stop
        @dblclick.stop
        @keydown="handleMeasureKey"
      >
        <div
          class="measure-field"
          :class="{ 'is-composing': composingMeasure }"
          @wheel.stop
        >
          <pre
            ref="measureHighlightRef"
            class="measure-highlight"
            aria-hidden="true"
          ><span
            v-for="(token, index) in measureTokens"
            :key="index"
            :class="'token-' + token.type"
          >{{ token.text }}</span></pre>
          <textarea
            ref="measureTextareaRef"
            v-model="measureDraft"
            class="measure-editor-textarea"
            wrap="off"
            :aria-label="t('convert.panel.jianpuEdit')"
            spellcheck="false"
            :aria-busy="measureEditor.pendingDraft !== null"
            :aria-invalid="!!measureDraftError"
            :readonly="measureEditor.pendingDraft !== null"
            @select="captureMeasureEditorState"
            @keyup="captureMeasureEditorState"
            @click="captureMeasureEditorState"
            @input="captureMeasureEditorState"
            @scroll="syncMeasureScroll"
            @compositionstart="composingMeasure = true"
            @compositionend="composingMeasure = false"
          />
        </div>
        <div class="measure-editor-actions">
          <button
            type="button"
            class="measure-editor-action"
            :disabled="measureEditor.pendingDraft !== null"
            :title="t('common.action.cancel')"
            :aria-label="t('common.action.cancel')"
            aria-keyshortcuts="Escape"
            @mousedown.prevent
            @click="cancelMeasureEdit"
          >
            <n-icon
              :size="16"
              :component="CloseOutline"
            />
          </button>
          <button
            type="button"
            class="measure-editor-action is-primary"
            :disabled="measureEditor.pendingDraft !== null || !!measureDraftError"
            :title="t('components.publicationPreview.done')"
            :aria-label="t('components.publicationPreview.done')"
            aria-keyshortcuts="Control+Enter Meta+Enter"
            @mousedown.prevent
            @click="confirmMeasureEdit"
          >
            <n-icon
              :size="16"
              :component="CheckmarkOutline"
            />
          </button>
        </div>
        <div
          v-if="measureDraftError"
          class="measure-draft-error"
          role="status"
        >
          <n-icon
            :size="15"
            :component="AlertCircleOutline"
          />
          <span>{{ measureDraftError }}</span>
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
import { AlertCircleOutline, CheckmarkOutline, CloseOutline, ImageOutline } from '@vicons/ionicons5'
import { NIcon } from 'naive-ui'
import { useZoomPan } from '../composables/useZoomPan'
import { loadViewState, saveViewState, type ViewState } from '../composables/useViewPersistence'
import { useSettingsStore } from '../stores/settings'
import { parseOcrText, serializeOcrText, type OcrTextBlock } from '../utils/ocrText'
import { sanitizeSvg } from '../utils/svgSanitizer'
import { findMeasureGroup, legacyMeasureGeometry, measureNoteBaseline } from '../utils/publicationMeasureSvg'
import { isPitchOnlyMeasureEdit, type MeasureChange } from '../utils/measureEdits'
import { measureEditorLayout, measureEditorTokens } from '../utils/measureEditor'
import type { LayoutPreviewGuides } from '../utils/layoutPreview'
import LayoutGuideOverlay from './LayoutGuideOverlay.vue'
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
  keepPaperVisible?: boolean
  recenterOnResize?: boolean
  ocrText?: string
  editableOcr?: boolean
  ocrOverlayAllowed?: boolean
  sourceInteractionsEnabled?: boolean
  layoutGuide?: LayoutPreviewGuides | null
  currentNoteIndex?: number
  playbackGroupIndex?: number
  playbackPosition?: { tick: number; onsetTick: number; ppq: number }
  measureBoxes?: RenderPageMeasureBox[]
  acceptedMeasureEdits?: MeasureChange[]
  measurePageTexts?: Record<number, string>
  editableMeasures?: boolean
  previewMeasure?: (edit: PublicationMeasureEdit, signal: AbortController['signal']) => Promise<BatchMeasurePreviewResponse | null>
}>(), {
  viewStateKey: undefined,
  persistViewState: true,
  keepPaperVisible: false,
  recenterOnResize: false,
  ocrText: '',
  editableOcr: false,
  ocrOverlayAllowed: true,
  sourceInteractionsEnabled: true,
  currentNoteIndex: -1,
  playbackGroupIndex: -1,
  playbackPosition: () => ({ tick: -1, onsetTick: -1, ppq: 480 }),
  measureBoxes: () => [],
  acceptedMeasureEdits: () => [],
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
const measurePopupRef = ref<HTMLElement>()
const measureSelectionRef = ref<HTMLElement>()
const measureHoverRef = ref<HTMLElement>()
const measureSizerRef = ref<HTMLElement>()
const hoverKey = ref('')
const measureHighlightRef = ref<HTMLElement>()
const composingMeasure = ref(false)
interface MeasureEditorSession {
  box: RenderPageMeasureBox
  original: string
  pendingDraft: string | null
  selectionStart: number
  selectionEnd: number
  selectionDirection: 'forward' | 'backward' | 'none'
  restoreFocus: boolean
}
const measureEditor = ref<MeasureEditorSession | null>(null)
const hoveredMeasure = computed(() => {
  const key = hoverKey.value
  if (!key || (measureEditor.value && measureKey(measureEditor.value.box) === key)) return
  return props.measureBoxes.find(box => measureKey(box) === key)
})
const measureDraft = ref('')
const measureTokens = computed(() => settings.jianpuSyntaxHighlight
  ? measureEditorTokens(measureDraft.value)
  : [{ type: 'plain', text: measureDraft.value }])
const mountedSvgFileId = ref('')
const visibleLayoutGuide = computed(() => {
  const guide = props.layoutGuide
  if (!guide) return null
  if (mountedSvgFileId.value === props.svgFileId) return guide
  // Keep immediate margin guides on the retained paper; measured guides belong to the new SVG.
  return guide.margins ? { margins: guide.margins, footerProtectionY: null, headerGap: null } : null
})
const measureDraftError = ref('')
let undoDraftSvg: (() => void) | null = null
const undoAcceptedEdits = new Map<string, () => void>()
let pendingCommit: Promise<boolean> | null = null
let diagnosticMeasureFrame: SVGGElement | null = null
let diagnosticMeasureTimer: ReturnType<typeof setTimeout> | null = null

function restoreMeasureDraft(): void {
  const undo = undoDraftSvg
  undoDraftSvg = null
  undo?.()
}

function renderAcceptedEdit(change: MeasureChange): void {
  if (!change.previewSvg && change.text.trim()) return
  const svg = change.previewSvg ? sanitizeSvg(change.previewSvg) : null
  const undo = replaceMeasureDrawing(change.box, change.original, change.text, svg)
  if (undo) undoAcceptedEdits.set(measureKey(change.box), undo)
}

function renderAcceptedEdits(): void {
  restoreMeasureDraft()
  for (const undo of undoAcceptedEdits.values()) undo()
  undoAcceptedEdits.clear()
  if (mountedSvgFileId.value !== props.svgFileId) return
  for (const change of props.acceptedMeasureEdits) renderAcceptedEdit(change)
}

function measureGeometry(box: RenderPageMeasureBox, svg: SVGSVGElement) {
  return box.width > 0 ? box : legacyMeasureGeometry(svg, measureKey(box))
}

function replaceMeasureDrawing(
  box: RenderPageMeasureBox, original: string, draft: string, preview: SVGSVGElement | null,
): (() => void) | null {
  const svg = svgRoot()
  if (!svg) return null
  if (preview) {
    const undo = patchSimplePitchEdit(box, original, draft, preview)
    if (undo) return undo
  }
  const content = svg.querySelector<SVGGElement>('.publication-content')
  const originals = Array.from(content?.querySelectorAll<SVGGElement>(':scope > g[data-measure-key]') ?? [])
    .filter((group) => group.getAttribute('data-measure-key') === measureKey(box))
  const slot = measureGeometry(box, svg)
  if (!content || !originals.length || !slot || slot.width <= 0 || slot.height <= 0) return null

  // Leave the surrounding page and its source-link geometry in place. Copy the
  // original outer barlines and measure label instead of importing a miniature
  // score's closing double bar into the middle of this system.
  const overlay = document.createElementNS('http://www.w3.org/2000/svg', 'g')
  overlay.classList.add('measure-inline-preview')
  overlay.setAttribute('data-preview-measure-key', measureKey(box))
  overlay.setAttribute('pointer-events', 'none')
  overlay.setAttribute('aria-hidden', 'true')
  for (const group of originals) {
    for (const node of Array.from(group.children)) {
      if (node.matches('.measure, .measure-no')) overlay.append(node.cloneNode(true))
    }
  }
  const ink = document.createElementNS('http://www.w3.org/2000/svg', 'g')
  if (preview) {
    const groups = Array.from(preview.querySelectorAll<SVGGElement>('.publication-content > g[data-measure-key]'))
    for (const [index, source] of groups.entries()) {
      const group = document.importNode(source, true)
      group.removeAttribute('data-measure-key')
      // The SVG includes transparent text for selection. Its font box is not
      // ink and would otherwise shrink the entire draft to fit an invisible glyph.
      group.querySelectorAll('text[opacity="0"]').forEach((text) => text.remove())
      if (index === groups.length - 1) group.querySelectorAll('.measure').forEach((line) => line.remove())
      // Retain source locations on the canonical measure, even when a draft
      // temporarily adds or removes notes.
      group.querySelectorAll('.source-anchor').forEach((node) => node.classList.remove('source-anchor'))
      ink.append(group)
    }
    const originalTicks = isPitchOnlyMeasureEdit(original, draft)
      ? originals.flatMap((group) => Array.from(group.querySelectorAll('.playback-note'), (note) =>
        note.getAttribute('data-playback-tick')))
      : []
    const draftNotes = [...ink.querySelectorAll('.playback-note')]
    draftNotes.forEach((note, index) => {
      const tick = originalTicks.length === draftNotes.length ? originalTicks[index] : null
      if (tick != null) note.setAttribute('data-playback-tick', tick)
      else note.classList.remove('playback-note')
    })
  }
  overlay.append(ink)
  originals[0]!.before(overlay)
  if (ink.childElementCount) {
    const bounds = ink.getBBox()
    if (bounds.width > 0 && bounds.height > 0) {
      const inset = Math.min(7, slot.width * .1, slot.height * .1)
      const left = slot.x + inset
      let scale = Math.min(1, (slot.width - 2 * inset) / bounds.width, (slot.height - 2 * inset) / bounds.height)
      let targetY = slot.y + slot.height / 2
      let draftY = bounds.y + bounds.height / 2
      const originalBaseline = measureNoteBaseline(originals, content)
      const draftBaseline = measureNoteBaseline(Array.from(ink.children) as SVGGElement[], ink)
      if (originalBaseline !== undefined && draftBaseline !== undefined) {
        targetY = originalBaseline
        draftY = draftBaseline
        const above = draftY - bounds.y
        const below = bounds.y + bounds.height - draftY
        if (above > 0 && targetY > slot.y) scale = Math.min(scale, (targetY - slot.y) / above)
        if (below > 0 && targetY < slot.y + slot.height) {
          scale = Math.min(scale, (slot.y + slot.height - targetY) / below)
        }
      }
      ink.setAttribute('transform', `translate(${left} ${targetY}) scale(${scale}) translate(${-bounds.x} ${-draftY})`)
    }
  }
  const visibility = originals.map((group) => group.getAttribute('opacity'))
  originals.forEach((group) => group.setAttribute('opacity', '0'))
  return () => {
    overlay.remove()
    originals.forEach((group, index) => {
      const value = visibility[index]
      if (value == null) group.removeAttribute('opacity')
      else group.setAttribute('opacity', value)
    })
  }
}

function patchSimplePitchEdit(
  box: RenderPageMeasureBox, original: string, draft: string, preview: SVGSVGElement,
): (() => void) | null {
  const svg = svgRoot()
  if (!svg || !isPitchOnlyMeasureEdit(original, draft)) return null
  const groups = Array.from(svg.querySelectorAll('g[data-measure-key]'))
    .filter((group) => group.getAttribute('data-measure-key') === measureKey(box))
  const group = groups[0]
  if (groups.length !== 1 || !group || group.querySelector('.tie, .slur, .slide, .accidental')) return null
  const oldDigits = original.match(/[1-7]/g) ?? []
  const newDigits = draft.match(/[1-7]/g) ?? []
  const notes = [...group.querySelectorAll<SVGGElement>('g.playback-note > g.note')]
  if (!notes.length || notes.length !== oldDigits.length) return null
  const edits: Array<{
    note: SVGGElement
    path: SVGPathElement
    digit: string
    next: string
    before: string
    transform: string | null
    index: number
  }> = []
  for (const [index, note] of notes.entries()) {
    if (oldDigits[index] === newDigits[index]) continue
    const path = note.querySelector<SVGPathElement>('path')
    const digit = newDigits[index]!
    const glyph = preview.querySelector<SVGPathElement>(`g.note[aria-label="${digit}"] > path`)
    const before = path?.getAttribute('d')
    const next = glyph?.getAttribute('d')
    if (!path || !before || !next) return null
    edits.push({ note, path, before, next, digit, index, transform: path.getAttribute('transform') })
  }
  const undo = () => edits.forEach(({ note, path, before, index, transform }) => {
    path.setAttribute('d', before)
    if (transform === null) path.removeAttribute('transform')
    else path.setAttribute('transform', transform)
    note.setAttribute('aria-label', oldDigits[index]!)
  })
  for (const { note, path, next, digit, transform } of edits) {
    const before = path.getBBox()
    path.setAttribute('d', next)
    const after = path.getBBox()
    const scaleX = before.width / after.width
    const scaleY = before.height / after.height
    if (scaleX < .65 || scaleX > 1.55 || scaleY < .85 || scaleY > 1.15
      || !Number.isFinite(scaleX) || !Number.isFinite(scaleY)) {
      undo()
      return null
    }
    // Fit the new outline inside the old ink slot. Staff positions, stems,
    // duration marks and the original source hit area remain fixed.
    const x = before.x - after.x * scaleX
    const y = before.y - after.y * scaleY
    path.setAttribute('transform', `${transform ?? ''} translate(${x} ${y}) scale(${scaleX} ${scaleY})`.trim())
    note.setAttribute('aria-label', digit)
  }
  return undo
}

function showMeasureDraft(editor: MeasureEditorSession, result: BatchMeasurePreviewResponse): void {
  restoreMeasureDraft()
  measureDraftError.value = result.error ?? ''
  if (result.error || mountedSvgFileId.value !== props.svgFileId || (!result.svg && measureDraft.value.trim())) return
  const key = measureKey(editor.box)
  const accepted = props.acceptedMeasureEdits.find((change) => measureKey(change.box) === key)
  undoAcceptedEdits.get(key)?.()
  undoAcceptedEdits.delete(key)
  const preview = result.svg ? sanitizeSvg(result.svg) : null
  const undo = replaceMeasureDrawing(editor.box, accepted?.original ?? editor.original, measureDraft.value, preview)
  undoDraftSvg = () => {
    undo?.()
    if (accepted) renderAcceptedEdit(accepted)
  }
}

watch([measureEditor, measureDraft, () => props.svgFileId], ([editor, draft, fileId], _previous, onCleanup) => {
  if (!editor || editor.pendingDraft !== null) return
  measureDraftError.value = ''
  if (draft === editor.original) {
    restoreMeasureDraft()
    return
  }
  const controller = new AbortController()
  const timer = window.setTimeout(async () => {
    try {
      const result = await props.previewMeasure?.({ box: editor.box, original: editor.original, draft }, controller.signal)
      if (result && !controller.signal.aborted && props.svgFileId === fileId && editor.pendingDraft === null) {
        showMeasureDraft(editor, result)
        positionMeasureEditor()
      }
    } catch {
      // The last source edit remains in the textarea while the preview retries.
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
  hoverKey.value = ''
  pageInk = undefined
  svgRoot()?.querySelectorAll('.measure-hot-zone').forEach((node) => node.remove())
}

/** Highlight the measure whose editor is open; clear it when it closes. */
function syncMeasureSelection(): void {
  const svg = svgRoot()
  if (!svg) return
  const editor = measureEditor.value
  const activeKey = editor ? measureKey(editor.box) : null
  svg.querySelectorAll('.measure-hot-zone').forEach((node) => {
    node.classList.toggle('is-selected', node.getAttribute('data-measure-key') === activeKey)
  })
  positionMeasureEditor()
}

function canEditMeasure(box: RenderPageMeasureBox): boolean {
  if (box.source_start === null || box.source_start === undefined) return false
  if (box.source_end === null || box.source_end === undefined) return false
  const pageIndex = box.source_page_index
  if (pageIndex === null || pageIndex === undefined) return false
  return typeof props.measurePageTexts[pageIndex] === 'string'
}

function mountMeasureHotZones(): void {
  pageInk = undefined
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
  const boxes = props.measureBoxes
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
      rect.addEventListener('mouseenter', () => { hoverKey.value = key })
      rect.addEventListener('mouseleave', () => {
        if (hoverKey.value === key) hoverKey.value = ''
      })
      rect.addEventListener('click', (event) => {
        // Ctrl/Cmd-click takes priority and locates the original staff.
        if (event.ctrlKey || event.metaKey || mountedSvgFileId.value !== props.svgFileId) return
        const current = props.measureBoxes
          .find((item) => measureKey(item) === key)
        if (!current) return
        event.stopPropagation()
        selectMeasure(current)
      })
      content.appendChild(rect)
    }
    const geometry = measureGeometry(box, svg)
    if (!geometry || geometry.width <= 0 || geometry.height <= 0) {
      rect.remove()
      continue
    }
    rect.classList.toggle('has-local-edit', props.acceptedMeasureEdits.some((change) => measureKey(change.box) === key))
    for (const [name, value] of Object.entries({
      x: geometry.x - 2, y: geometry.y - 2, width: geometry.width + 4, height: geometry.height + 4,
    })) {
      if (rect.getAttribute(name) !== String(value)) rect.setAttribute(name, String(value))
    }
  }
  for (const rect of previous.values()) rect.remove()
  if (hoverKey.value && !content.querySelector(`.measure-hot-zone[data-measure-key="${hoverKey.value}"]`)) {
    hoverKey.value = ''
  }
  syncMeasureSelection()
}

async function selectMeasure(box: RenderPageMeasureBox): Promise<void> {
  const editor = measureEditor.value
  if (editor && measureKey(editor.box) === measureKey(box)) {
    measureTextareaRef.value?.focus({ preventScroll: true })
    return
  }
  if (!(await flushMeasureEdit())) return
  const next = props.measureBoxes.find((item) => measureKey(item) === measureKey(box))
  if (next && canEditMeasure(next)) openMeasureEditor(next)
}

function openMeasureEditor(box: RenderPageMeasureBox): void {
  restoreMeasureDraft()
  const original = measureOriginalText(box)
  measureEditor.value = {
    box,
    original,
    pendingDraft: null,
    selectionStart: original.length,
    selectionEnd: original.length,
    selectionDirection: 'none',
    restoreFocus: true,
  }
  measureDraft.value = original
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

function commitMeasureEdit(): Promise<boolean> {
  if (pendingCommit) return pendingCommit
  const editor = measureEditor.value
  const draft = measureDraft.value
  if (!editor || draft === editor.original) return Promise.resolve(true)
  if (editor.box.source_start == null || editor.box.source_end == null) return Promise.resolve(false)
  captureMeasureEditorState()
  editor.pendingDraft = draft
  const task = new Promise<boolean>((resolve) => {
    emit('commit-measure', {
      box: editor.box, original: editor.original, draft,
      onSettled: (accepted) => {
        if (measureEditor.value !== editor) {
          resolve(false)
          return
        }
        editor.pendingDraft = null
        if (accepted) {
          const box = props.measureBoxes.find((item) => measureKey(item) === measureKey(editor.box))
          if (box) editor.box = box
          editor.original = draft
        } else {
          restoreMeasureEditorState()
        }
        resolve(accepted)
      },
    })
  })
  pendingCommit = task
  void task.finally(() => {
    if (pendingCommit === task) pendingCommit = null
  })
  return task
}

function flushMeasureEdit(): Promise<boolean> {
  return commitMeasureEdit()
}

async function confirmMeasureEdit(): Promise<void> {
  const editor = measureEditor.value
  if (editor && await flushMeasureEdit() && measureEditor.value === editor) {
    cancelMeasureEdit()
  }
}

function handleMeasureOutsideClick(event: MouseEvent): void {
  if (!measureEditor.value || !measureTextareaRef.value) return
  const target = event.target
  // Selecting a diagnostic must never confirm an unfinished measure draft.
  if (target instanceof Element && target.closest('[data-syntax-diagnostic-target]')) return
  if (target instanceof Node && measureTextareaRef.value.closest('.measure-editor')?.contains(target)) return
  // The measure click handler performs the switch after the edit is accepted.
  if (!event.ctrlKey && !event.metaKey && target instanceof SVGGraphicsElement
    && target.closest('.measure-hot-zone') && svgHostRef.value?.contains(target)) return
  void confirmMeasureEdit()
}

function handleMeasureKey(event: KeyboardEvent): void {
  if (event.isComposing || composingMeasure.value) return
  if (event.key === 'Escape') {
    event.preventDefault()
    cancelMeasureEdit()
  } else if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    if (!measureDraftError.value) void confirmMeasureEdit()
  }
}

function syncMeasureScroll(): void {
  const textarea = measureTextareaRef.value
  const highlight = measureHighlightRef.value
  if (!textarea || !highlight) return
  highlight.scrollTop = textarea.scrollTop
  highlight.scrollLeft = textarea.scrollLeft
}

// Cache page coordinates until the drawing changes. Moving across measures
// should not require a new SVG layout for every glyph on the page.
interface MeasureInk {
  key: string
  label: boolean
  bounds: SourceHitBox
}
let pageInk: MeasureInk[] | undefined

function collectMeasureInk(svg: SVGSVGElement): MeasureInk[] {
  const ink: MeasureInk[] = []
  const groups = svg.querySelectorAll<SVGGElement>(
    '.publication-content > g[data-measure-key], .publication-content > .measure-inline-preview',
  )
  for (const group of groups) {
    const preview = group.getAttribute('data-preview-measure-key')
    const key = preview ?? group.getAttribute('data-measure-key')
    if (!key || group.getAttribute('opacity') === '0') continue
    for (const node of Array.from(group.children)) {
      if (!(node instanceof SVGGraphicsElement) || node.getAttribute('opacity') === '0') continue
      // Inline previews are fitted to the original slot, so their stored page boxes no longer apply.
      const bounds = preview ? rootCoordinateBBox(node, svg) : targetBBox(node, svg)
      if (bounds && bounds.height > 0) ink.push({ key, label: node.classList.contains('measure-no'), bounds })
    }
  }
  return ink
}

function positionMeasureFrame(box: RenderPageMeasureBox, frame: HTMLElement, popup: HTMLElement): void {
  const container = containerRef.value
  const svg = svgRoot()
  if (!container || !svg) return
  const key = measureKey(box)
  const zone = svg.querySelector(`.measure-hot-zone[data-measure-key="${key}"]`)
  const matrix = svg.getScreenCTM()
  if (!zone || !matrix || !container.clientWidth) {
    popup.hidden = frame.hidden = true
    return
  }
  popup.hidden = frame.hidden = false
  const host = container.getBoundingClientRect()
  const rect = zone.getBoundingClientRect()
  const slot = {
    left: rect.left - host.left, right: rect.right - host.left,
    top: rect.top - host.top, bottom: rect.bottom - host.top,
  }
  // The page transform is a translation and a uniform zoom.
  const project = (box: SourceHitBox) => ({
    left: matrix.e - host.left + box.x * matrix.a,
    right: matrix.e - host.left + (box.x + box.width) * matrix.a,
    top: matrix.f - host.top + box.y * matrix.d,
    bottom: matrix.f - host.top + (box.y + box.height) * matrix.d,
  })
  const preview = svg.querySelector(`g[data-preview-measure-key="${key}"] > g`)?.getBoundingClientRect()
  const ink = { top: Infinity, bottom: -Infinity }
  const neighbors: (typeof slot)[] = []
  pageInk ??= collectMeasureInk(svg)
  for (const item of pageInk) {
    const bounds = project(item.bounds)
    if (item.key !== key) {
      neighbors.push(bounds)
    } else if (!item.label) {
      ink.top = Math.min(ink.top, bounds.top)
      ink.bottom = Math.max(ink.bottom, bounds.bottom)
    }
  }
  if (preview?.height) {
    ink.top = preview.top - host.top
    ink.bottom = preview.bottom - host.top
  }
  ink.top = Math.max(ink.top, slot.top)
  ink.bottom = Math.min(ink.bottom, slot.bottom)
  const bounds = measureEditorLayout(
    host, popup.getBoundingClientRect(), slot, ink.top < ink.bottom ? ink : slot, neighbors,
  )
  if (popup === measurePopupRef.value) {
    popup.style.left = `${Math.round(bounds.left)}px`
    popup.style.top = `${Math.round(bounds.top)}px`
    syncMeasureScroll()
  }
  const { left, top, width, height } = bounds.selection
  Object.assign(frame.style, { left: `${left}px`, top: `${top}px`, width: `${width}px`, height: `${height}px` })
}

function positionMeasureEditor(): void {
  if (measureEditor.value && measureSelectionRef.value && measurePopupRef.value) {
    positionMeasureFrame(measureEditor.value.box, measureSelectionRef.value, measurePopupRef.value)
  }
  if (hoveredMeasure.value && measureHoverRef.value && measureSizerRef.value) {
    positionMeasureFrame(hoveredMeasure.value, measureHoverRef.value, measureSizerRef.value)
  }
}

watch([zp.scale, zp.tx, zp.ty, measureDraft, measureDraftError, hoveredMeasure], positionMeasureEditor, { flush: 'post' })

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
  if (!props.sourceInteractionsEnabled) return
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
  svgError.value = ''
  clearDiagnosticMeasureHighlight()
  restoreMeasureDraft()
  undoAcceptedEdits.clear()
  mountedSvgFileId.value = ''
  const retainPaper = props.keepPaperVisible && !!url && svgReady.value
  if (!retainPaper) {
    svgReady.value = false
    imgW.value = 0
    imgH.value = 0
    svgHostRef.value?.replaceChildren()
  }
  clearSourceLinkHover()
  clearMeasureHotZones()
  measureEditor.value = null
  measureDraft.value = ''
  lastScorePointer = null
  clearPlaybackHighlight()
  if (!retainPaper) zp.unbind()

  if (!url) return

  const controller = new AbortController()
  svgLoadController = controller
  const timeout = window.setTimeout(() => controller.abort(), 15000)
  try {
    const text = await fetchCachedFileText(url, controller.signal)
    if (generation !== svgLoadGeneration) return
    const safeSvg = sanitizeSvg(text)
    const size = readSvgSize(safeSvg)
    if (!props.keepPaperVisible) svgReady.value = true

    await nextTick()
    const mountedSvg = document.importNode(safeSvg, true)
    if (generation !== svgLoadGeneration) return
    svgHostRef.value?.replaceChildren(mountedSvg)
    imgW.value = size.width
    imgH.value = size.height
    svgReady.value = true
    mountedSvgFileId.value = url
    undoDraftSvg = null
    renderAcceptedEdits()
    mountMeasureHotZones()
    applyPlaybackHighlight(false)
    if (!retainPaper) zp.bind()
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
    if (!retainPaper) svgReady.value = false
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
  coordinateSpace: SVGGraphicsElement,
): SourceHitBox | null {
  try {
    return coordinateBBox(target.getBBox(), target, coordinateSpace)
  } catch {
    return null
  }
}

function coordinateBBox(
  box: SourceHitBox,
  coordinateElement: SVGGraphicsElement | SVGSVGElement,
  coordinateSpace: SVGGraphicsElement,
): SourceHitBox | null {
  try {
    const targetMatrix = coordinateElement.getScreenCTM()
    const spaceMatrix = coordinateSpace.getScreenCTM()
    if (!targetMatrix || !spaceMatrix) return null
    return transformSourceHitBox(box, spaceMatrix.inverse().multiply(targetMatrix))
  } catch {
    return null
  }
}

function hasPendingMeasureEdit(): boolean {
  return !!measureEditor.value && measureDraft.value !== measureEditor.value.original
}

function isMeasureEditorOpen(): boolean {
  return measureEditor.value !== null
}

function clearDiagnosticMeasureHighlight(): void {
  if (diagnosticMeasureTimer !== null) clearTimeout(diagnosticMeasureTimer)
  diagnosticMeasureTimer = null
  diagnosticMeasureFrame?.remove()
  diagnosticMeasureFrame = null
}

function hasDiagnosticMeasureHighlight(): boolean {
  return diagnosticMeasureFrame !== null
}

function diagnosticMeasureFrameBounds(content: SVGGElement, key: string, slot: SourceHitBox) {
  const groups = content.querySelectorAll<SVGGElement>(
    `:scope > g[data-measure-key="${key}"], :scope > g[data-preview-measure-key="${key}"]`,
  )
  const ink = Array.from(groups)
    .filter(group => group.getAttribute('opacity') !== '0')
    .flatMap(group => Array.from(group.querySelectorAll<SVGGraphicsElement>(
      '[data-note-token], .duration-line, .extension-line',
    )))
    .map(node => rootCoordinateBBox(node, content))
    .filter((bounds): bounds is SourceHitBox => !!bounds && bounds.height >= 0)
  const scale = Math.abs(content.getScreenCTM()?.a ?? 0) || zp.scale.value
  const unit = 1 / scale
  const insetX = Math.min(2 * unit, slot.width / 4)
  // The editable slot extends above the score ink for hit testing. Keep the
  // flash around the notes and rhythm marks so it stays on the affected voice.
  const top = Math.max(slot.y, Math.min(...ink.map(bounds => bounds.y)) - 3 * unit)
  const bottom = Math.min(slot.y + slot.height, Math.max(...ink.map(bounds => bounds.y + bounds.height)) + 3 * unit)
  const y = top < bottom ? top : slot.y
  const height = top < bottom ? bottom - top : slot.height
  return { x: slot.x + insetX, y, width: slot.width - 2 * insetX, height }
}

async function highlightDiagnosticMeasure(
  fileId: string, box: RenderPageMeasureBox, severity: 'warning' | 'error', signal: AbortSignal,
): Promise<boolean> {
  await nextTick()
  if (!(await svgLoadGate.waitForLatest())) return false
  // Let the freshly mounted page apply its saved zoom and pan before revealing the measure.
  await new Promise<void>(resolve => requestAnimationFrame(() => resolve()))
  if (signal.aborted || mountedSvgFileId.value !== fileId || hasPendingMeasureEdit()) return false
  const svg = svgRoot()
  const content = svg?.querySelector<SVGGElement>('.publication-content')
  if (!svg || !content) return false
  const geometry = measureGeometry(box, svg)
  if (!geometry || geometry.width <= 0 || geometry.height <= 0) return false

  cancelMeasureEdit()
  clearDiagnosticMeasureHighlight()
  const key = measureKey(box)
  const bounds = diagnosticMeasureFrameBounds(content, key, geometry)
  const namespace = 'http://www.w3.org/2000/svg'
  const frame = document.createElementNS(namespace, 'g')
  frame.setAttribute('class', `measure-diagnostic-highlight ${severity}`)
  frame.setAttribute('data-diagnostic-measure-key', key)
  frame.setAttribute('aria-hidden', 'true')
  const fill = document.createElementNS(namespace, 'rect')
  fill.setAttribute('class', 'measure-diagnostic-fill')
  fill.setAttribute('x', String(bounds.x))
  fill.setAttribute('y', String(bounds.y))
  fill.setAttribute('width', String(bounds.width))
  fill.setAttribute('height', String(bounds.height))
  const accent = document.createElementNS(namespace, 'line')
  accent.setAttribute('class', 'measure-diagnostic-accent')
  accent.setAttribute('x1', String(bounds.x))
  accent.setAttribute('x2', String(bounds.x))
  accent.setAttribute('y1', String(bounds.y))
  accent.setAttribute('y2', String(bounds.y + bounds.height))
  frame.append(fill, accent)
  const paper = content.querySelector(':scope > .page-background')
  if (paper) paper.after(frame)
  else content.prepend(frame)
  diagnosticMeasureFrame = frame
  diagnosticMeasureTimer = setTimeout(clearDiagnosticMeasureHighlight, 3000)
  keepTargetVisible(frame, true)
  return true
}

function firstVisibleMeasure(): RenderPageMeasureBox | undefined {
  const svg = svgRoot()
  const viewport = containerRef.value?.getBoundingClientRect()
  if (!svg || !viewport || mountedSvgFileId.value !== props.svgFileId) return
  return props.measureBoxes.find((box) => {
    const bounds = findMeasureGroup(svg, measureKey(box))?.getBoundingClientRect()
    return bounds && bounds.left < viewport.right && bounds.right > viewport.left
      && bounds.top < viewport.bottom && bounds.bottom > viewport.top
  })
}

async function revealMeasure(fileId: string, box: RenderPageMeasureBox): Promise<void> {
  await nextTick()
  if (!(await svgLoadGate.waitForLatest()) || mountedSvgFileId.value !== fileId) return
  await new Promise<void>(resolve => requestAnimationFrame(() => resolve()))
  const svg = svgRoot()
  if (!svg || mountedSvgFileId.value !== fileId) return
  const group = findMeasureGroup(svg, measureKey(box))
  if (group) keepTargetVisible(group)
}

defineExpose({
  highlightSource, highlightDiagnosticMeasure, hasDiagnosticMeasureHighlight,
  flushMeasureEdit, hasPendingMeasureEdit, isMeasureEditorOpen, firstVisibleMeasure, revealMeasure,
})

function applyPlaybackHighlight(reveal: boolean): void {
  const svg = svgRoot()
  if (!svg) return
  svg.querySelectorAll('.playback-current, .playback-group-highlight').forEach((node) => {
    node.classList.remove('playback-current')
    if (node.classList.contains('playback-group-highlight')) node.remove()
  })
  const targets = playbackTargets(svg, props.playbackPosition).filter(
    (note) => !note.closest('g[data-measure-key][opacity="0"]'),
  )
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
  if (reveal && !hasDiagnosticMeasureHighlight()) keepTargetVisible(targets[0]!)
}
function keepTargetVisible(target: SVGGraphicsElement, keepVisiblePosition = false): void {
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
  if (keepVisiblePosition && left >= 0 && top >= 0 && right <= vw && bottom <= vh) return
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

watch([() => props.measureBoxes, () => props.editableMeasures, () => props.acceptedMeasureEdits], () => {
  if (!svgReady.value || mountedSvgFileId.value !== props.svgFileId) return
  renderAcceptedEdits()
  mountMeasureHotZones()
})

watch(measureEditor, () => {
  composingMeasure.value = false
  syncMeasureSelection()
}, { flush: 'post' })

// Observe the real dimensions, including multi-line drafts and validation messages.
watch([measurePopupRef, measureSizerRef], ([popup, sizer], _, onCleanup) => {
  if ((!popup && !sizer) || !containerRef.value) return
  const observer = new ResizeObserver(positionMeasureEditor)
  if (popup) observer.observe(popup)
  if (sizer) observer.observe(sizer)
  observer.observe(containerRef.value)
  onCleanup(() => observer.disconnect())
}, { flush: 'post' })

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
  clearDiagnosticMeasureHighlight()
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

.preview-viewport-paper {
  container-type: size;
  display: grid;
  place-items: center;
}

.preview-paper {
  width: min(100cqw, calc(100cqh * 210 / 297));
  aspect-ratio: 210 / 297;
  background: var(--score-preview-paper, #fff);
}

.preview-paper-error {
  position: absolute;
  inset-inline: 12px;
  top: 8px;
  z-index: 1;
  text-align: center;
  color: var(--danger, #ef4444);
  font-size: 12px;
}

.zp-inner {
  position: absolute;
  top: 0;
  left: 0;
  display: inline-block;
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

/* The visible glyphs are paths. Exclude their hidden text from legacy measure bounds. */
.svg-inline :deep(.publication-content text[opacity="0"][aria-hidden="true"]) {
  display: none;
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

.svg-inline :deep(.measure-diagnostic-highlight) {
  --measure-diagnostic-fill: var(--diagnostic-warning-fill);
  --measure-diagnostic-accent: var(--diagnostic-warning-accent);
  pointer-events: none;
  animation: measure-diagnostic-pulse 3s ease-out both;
}

.svg-inline :deep(.measure-diagnostic-highlight.error) {
  --measure-diagnostic-fill: var(--diagnostic-error-fill);
  --measure-diagnostic-accent: var(--diagnostic-error-accent);
}

.svg-inline :deep(.measure-diagnostic-fill) {
  fill: var(--measure-diagnostic-fill);
}

.svg-inline :deep(.measure-diagnostic-accent) {
  stroke: var(--measure-diagnostic-accent);
  stroke-width: 2;
  vector-effect: non-scaling-stroke;
}

@keyframes measure-diagnostic-pulse {
  0% { opacity: 0; }
  10%, 70% { opacity: 1; }
  100% { opacity: 0; }
}

@media (prefers-reduced-motion: reduce) {
  .svg-inline :deep(.measure-diagnostic-highlight) { animation: none; }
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

/* The visual frame hugs the staff. Keep the full SVG hit area for navigation. */
.measure-hover,
.measure-selection {
  position: absolute;
  z-index: 2;
  box-sizing: border-box;
  pointer-events: none;
  border: 1.25px solid #266de5;
  background: #2563eb1a;
}

.measure-hover {
  border-color: rgba(37, 99, 235, 0.45);
  background: rgba(37, 99, 235, 0.06);
}

.measure-popup {
  --measure-action-size: 24px;
  position: absolute;
  z-index: 6;
  display: grid;
  /* Two actions, two 3px gaps and a 2px separator. */
  grid-template-columns: minmax(0, 1fr) calc(2 * var(--measure-action-size) + 8px);
  grid-template-rows: minmax(var(--measure-action-size), auto);
  align-items: center;
  column-gap: 10px;
  box-sizing: border-box;
  width: max-content;
  min-width: min(206px, 100% - 16px);
  max-width: calc(100% - 16px);
  padding: 3px 3px 3px 10px;
  border: 1px solid var(--border);
  border-radius: 4px;
  background: light-dark(#fff, #222326);
  color: light-dark(#0b3a69, #e3efff);
  box-shadow: 0 2px 5px #0002, 0 5px 15px #0002;
  font: 14px/22px "Cascadia Mono", "Cascadia Code", Consolas, "Microsoft YaHei", monospace;
  font-variant-ligatures: none;
}

.measure-sizer {
  inset: 0 auto auto 0;
  visibility: hidden;
  pointer-events: none;
}

.measure-editor:focus-within {
  border-color: #3894e3;
}

.measure-field {
  position: relative;
  min-width: 0;
}

.measure-highlight,
.measure-editor-textarea {
  box-sizing: border-box;
  display: block;
  margin: 0;
  padding: 0 13px 0 0;
  border: 0;
  font: inherit;
  font-variant-ligatures: none;
  letter-spacing: inherit;
  white-space: pre;
  tab-size: 2;
  scrollbar-width: none;
}

.measure-highlight {
  min-height: 1lh;
  max-height: 6lh;
  overflow: hidden;
  pointer-events: none;
  user-select: none;
}

/* Leave a line for the caret after a trailing newline. */
.measure-highlight::after { content: '\200b'; }
.token-duration { color: light-dark(#8549a2, #d9a4ef); }
.token-octave { color: light-dark(#0667ba, #8fc9ff); }
.token-barline, .token-repeat { color: light-dark(#875a08, #e4bc76); }
.token-operator, .token-metadata, .token-dynamic, .token-ornament { color: light-dark(#007763, #82d6bd); }
.token-comment { color: var(--text-tertiary); }

.measure-editor-textarea {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  outline: none;
  background: transparent;
  color: transparent;
  caret-color: light-dark(#222, #f0f4fb);
  resize: none;
  overflow: auto;
  user-select: text;
}

.measure-editor-textarea::selection {
  color: transparent;
  background: #2079be66;
}

.is-composing .measure-highlight { visibility: hidden; }
.is-composing .measure-editor-textarea { color: inherit; }

.measure-editor-actions {
  display: flex;
  align-items: center;
  gap: 3px;
}

.measure-editor-actions::before {
  content: "";
  width: 1px;
  height: 16px;
  margin-right: 1px;
  background: #898f984f;
}

.measure-editor-action {
  display: grid;
  place-items: center;
  width: var(--measure-action-size);
  height: var(--measure-action-size);
  padding: 0;
  border: none;
  border-radius: 3px;
  background: transparent;
  color: var(--text-tertiary);
  cursor: pointer;
}

.measure-editor-action:hover {
  color: var(--text-primary);
  background: light-dark(#e9edf2, #383a3f);
}

.measure-editor-action.is-primary { background: #086bb9; color: white; }
.measure-editor-action.is-primary:hover { background: #117dcc; }
.measure-editor-action.is-primary:active { background: #065a9e; }
.measure-editor-action:focus-visible { outline: 1px solid currentColor; outline-offset: -2px; }
.measure-editor-action:disabled { background: #8882; color: var(--text-tertiary); cursor: default; }

.measure-editor.has-error {
  --measure-error: light-dark(#b92c13, #ffb39e);
  border-color: var(--measure-error);
}

.measure-draft-error {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  gap: 5px;
  padding: 4px 4px 2px 0;
  color: var(--measure-error);
  font: 12px/18px var(--font-family, sans-serif);
  overflow-wrap: anywhere;
  contain: inline-size;
  max-height: 6lh;
  overflow-y: auto;
}

@media (forced-colors: active) {
  .measure-highlight { visibility: hidden; }
  .measure-editor-textarea { color: CanvasText; }
  .measure-editor-textarea::selection { color: HighlightText; background: Highlight; }
  .measure-hover, .measure-selection { border-color: Highlight; }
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

:deep(.measure-hot-zone.has-local-edit:not(.is-selected):not(:hover)) {
  stroke: #d97706;
  stroke-dasharray: 4 3;
}
</style>
