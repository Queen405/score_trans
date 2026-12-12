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
      <div
        v-if="measureEditor"
        class="measure-editor"
        :style="measureEditorStyle"
        @mousedown.stop
        @click.stop
      >
        <textarea
          ref="measureTextareaRef"
          v-model="measureDraft"
          class="measure-editor-textarea"
          :rows="measureEditorRows"
          :style="{ height: `${10 + 18 * measureEditorRows}px` }"
          :aria-label="t('convert.panel.jianpuEdit')"
          spellcheck="false"
          :aria-busy="measureEditor.pendingDraft !== null"
          :readonly="measureEditor.pendingDraft !== null"
          @select="captureMeasureEditorState"
          @keyup="captureMeasureEditorState"
          @click="captureMeasureEditorState"
          @input="captureMeasureEditorState"
          @keydown.esc.prevent="cancelMeasureEdit"
          @keydown.ctrl.enter.prevent="confirmMeasureEdit"
          @keydown.meta.enter.prevent="confirmMeasureEdit"
        />
        <div
          v-if="measureDraftError"
          class="measure-draft-error"
          role="status"
        >
          {{ measureDraftError }}
        </div>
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
            @click="confirmMeasureEdit"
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
import { NIcon } from 'naive-ui'
import LayoutGuideOverlay from './LayoutGuideOverlay.vue'
import { computed, onMounted, onUnmounted, ref, watch, nextTick } from 'vue'
import { fetchCachedFileText } from '../utils/fileTextCache'
import { t } from '../i18n'
import { ImageOutline } from '@vicons/ionicons5'
import { useZoomPan } from '../composables/useZoomPan'
import { loadViewState, saveViewState, type ViewState } from '../composables/useViewPersistence'
import { useSettingsStore } from '../stores/settings'
import { parseOcrText } from '../utils/ocrText'
import { sanitizeSvg } from '../utils/svgSanitizer'
import { findMeasureGroup } from '../utils/publicationMeasureSvg'
import { type MeasureChange } from '../utils/measureEdits'
import type { LayoutPreviewGuides } from '../utils/layoutPreview'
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
import type { TextAttachmentUpdate } from '../models/workspace'
import { usePublicationText } from '../composables/usePublicationText'
import { useMeasureEditor } from '../composables/useMeasureEditor'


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
  layoutGuide: null,
  currentNoteIndex: -1,
  playbackGroupIndex: -1,
  playbackPosition: () => ({ tick: -1, onsetTick: -1, ppq: 480 }),
  measureBoxes: () => [],
  acceptedMeasureEdits: () => [],
  measurePageTexts: () => ({}),
  editableMeasures: false,
  previewMeasure: undefined,
})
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
const {
  selectedId, editingId, editingText, ocrBlocks, selectBlock, ocrBlockStyle,
  eventToImagePoint, addBlockAtCursor, startDrag, startResize, onDragMove, endDrag,
  startEditing, commitEditing, cancelEditing, removeBlock,
} = usePublicationText({ props, imgW, imgH, containerRef, zp, emit })

const settings = useSettingsStore()
const showOcrOverlay = ref(settings.showOcrOverlay && props.ocrOverlayAllowed)
let svgLoadGeneration = 0
const svgLoadGate = new LatestAsyncGate()
let svgLoadController: AbortController | null = null
let lastScorePointer: MouseEvent | null = null
const mountedSvgFileId = ref('')
const visibleLayoutGuide = computed(() => {
  const guide = props.layoutGuide
  if (!guide) return null
  if (mountedSvgFileId.value === props.svgFileId) return guide
  // Keep immediate margin guides on the retained paper; measured guides belong to the new SVG.
  return guide.margins ? { margins: guide.margins, footerProtectionY: null, headerGap: null } : null
})
const {
  measureTextareaRef, measureEditor, measureDraft, measureEditorRows, measureDraftError,
  undoAcceptedEdits, restoreMeasureDraft, renderAcceptedEdits, measureKey,
  clearMeasureHotZones, syncMeasureSelection, mountMeasureHotZones,
  captureMeasureEditorState, cancelMeasureEdit, flushMeasureEdit, confirmMeasureEdit,
  handleMeasureOutsideClick, measureEditorStyle, hasPendingMeasureEdit,
  isMeasureEditorOpen,
} = useMeasureEditor({ mountedSvgFileId, props, svgRoot, emit, svgHostRef, zp, containerRef })

let diagnosticMeasureFrame: SVGGElement | null = null
let diagnosticMeasureTimer: ReturnType<typeof setTimeout> | null = null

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
  const geometry = box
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
  clearDiagnosticMeasureHighlight()
  zp.unbind()
  window.removeEventListener('mousemove', onDragMove)
  window.removeEventListener('mouseup', endDrag)
  window.removeEventListener('keydown', onKeyDown)
  window.removeEventListener('keyup', onKeyUp)
  document.removeEventListener('click', handleMeasureOutsideClick, true)
})
</script>

<style scoped src="../styles/PublicationPreview.css"></style>
