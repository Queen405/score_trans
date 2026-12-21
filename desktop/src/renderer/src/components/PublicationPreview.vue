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
      @mousedown.middle="resetScorePointer"
      @mousemove="handleScoreMouseMove"
      @mouseup.middle="handleScoreMouseMove"
      @mouseleave="resetScorePointer"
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
      <template v-if="diagnostic">
        <div
          :key="diagnostic.sequence"
          ref="diagnosticFrame"
          :class="['measure-diagnostic-highlight', diagnostic.severity]"
          :data-diagnostic-measure-key="measureKey(diagnostic.box)"
          aria-hidden="true"
        />
        <div
          ref="diagnosticSizer"
          class="measure-popup measure-sizer"
          aria-hidden="true"
        >
          <pre class="measure-highlight">{{ measureOriginalText(diagnostic.box) }}</pre>
        </div>
      </template>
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
import { NIcon } from 'naive-ui'
import LayoutGuideOverlay from './LayoutGuideOverlay.vue'
import { computed, onMounted, onUnmounted, ref, watch, nextTick } from 'vue'
import { fetchCachedFileText } from '../composables/previewText'
import { t } from '../i18n'
import { AlertCircleOutline, CheckmarkOutline, CloseOutline, ImageOutline } from '@vicons/ionicons5'
import { useZoomPan } from '../composables/useZoomPan'
import { loadViewState, saveViewState, type ViewState } from '../composables/useViewPersistence'
import { useSettingsStore } from '../stores/settings'
import { parseOcrText } from '../utils/ocrText'
import { sanitizeSvg } from '../utils/svgSanitizer'
import { type MeasureChange } from '../utils/measureEdits'
import type { LayoutPreviewGuides } from '../utils/layoutPreview'
import type { PublicationMeasureEdit, RenderPageMeasureBox } from '../models/types'
import type { BatchMeasurePreviewResponse } from '../models/contracts'
import { LatestAsyncGate } from '../utils/latestAsyncGate'
import type { TextAttachmentUpdate } from '../models/workspace'
import { usePublicationText } from '../composables/usePublicationText'
import { useMeasureEditor } from '../composables/useMeasureEditor'
import { usePublicationLinks } from '../composables/usePublicationLinks'
import { useMeasureNavigation } from '../composables/useMeasureNavigation'
import { usePublicationFocus } from '../composables/preview/usePublicationFocus'
import { usePublicationPlayback } from '../composables/preview/usePublicationPlayback'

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
const mountedSvgFileId = ref('')
const visibleLayoutGuide = computed(() => {
  const guide = props.layoutGuide
  if (!guide) return null
  if (mountedSvgFileId.value === props.svgFileId) return guide
  // Keep immediate margin guides on the retained paper; measured guides belong to the new SVG.
  return guide.margins ? { margins: guide.margins, footerProtectionY: null, headerGap: null } : null
})
const {
  sourceLinkHover, resetScorePointer, handleScoreClick, handleScoreMouseMove,
  clearSourceLinkHover, onKeyUp, onKeyDown, sourceIdsOf, rootCoordinateBBox, targetBBox,
} = usePublicationLinks({ svgRoot, zp, eventToImagePoint, props, emit, editingId, selectedId, removeBlock })
const {
  diagnostic, diagnosticFrame, diagnosticSizer,
  measurePopupRef, measureSelectionRef, measureHoverRef, measureSizerRef,
  measureHighlightRef, composingMeasure, hoveredMeasure, measureTokens,
  syncMeasureScroll, handleMeasureKey, measureOriginalText,
  measureTextareaRef, measureEditor, measureDraft, measureDraftError,
  undoAcceptedEdits, restoreMeasureDraft, renderAcceptedEdits, measureKey,
  clearMeasureHotZones, syncMeasureSelection, mountMeasureHotZones,
  captureMeasureEditorState, cancelMeasureEdit, flushMeasureEdit, confirmMeasureEdit,
  handleMeasureOutsideClick, hasPendingMeasureEdit,
  isMeasureEditorOpen,
} = useMeasureEditor({ rootCoordinateBBox, targetBBox, mountedSvgFileId, props, svgRoot, emit, svgHostRef, zp, containerRef })
const { highlightSource, keepTargetVisible } = usePublicationFocus({ svgRoot, svgLoadGate, sourceIdsOf, containerRef, targetBBox, zp })

const {
  clearDiagnosticMeasureHighlight, hasDiagnosticMeasureHighlight,
  highlightDiagnosticMeasure, firstVisibleMeasure, revealMeasure,
} = useMeasureNavigation({
  svgRoot, diagnostic, svgLoadGate, mountedSvgFileId, hasPendingMeasureEdit,
  cancelMeasureEdit, measureKey, keepTargetVisible, containerRef, props,
})
const { clearPlaybackHighlight, applyPlaybackHighlight } = usePublicationPlayback({ svgRoot, props, targetBBox, hasDiagnosticMeasureHighlight, keepTargetVisible })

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
  resetScorePointer()
  clearMeasureHotZones()
  measureEditor.value = null
  measureDraft.value = ''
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
    if (generation !== svgLoadGeneration) return
    svgHostRef.value?.replaceChildren(safeSvg)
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

defineExpose({
  highlightSource, highlightDiagnosticMeasure, hasDiagnosticMeasureHighlight,
  flushMeasureEdit, hasPendingMeasureEdit, isMeasureEditorOpen, firstVisibleMeasure, revealMeasure,
})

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
  if (measureEditor.value) clearDiagnosticMeasureHighlight()
  composingMeasure.value = false
  syncMeasureSelection()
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

<style scoped src="../styles/PreviewViewport.css"></style>
<style scoped src="../styles/PublicationPreview.css"></style>
