<template>
  <div class="original-preview">
    <div
      ref="containerRef"
      class="preview-viewport"
    >
      <div class="zp-inner">
        <iframe
          v-if="fileUrl && isPdf"
          :src="pdfFitUrl"
          :title="fileName"
          class="scan-iframe"
        />
        <img
          v-else-if="fileUrl && isImage"
          :src="displayFileUrl"
          :alt="fileName"
          :width="imgW"
          :height="imgH"
          class="scan-img"
          :class="{ dimmed: showOverlay && canShowOverlay }"
          @load="onImgLoad"
        >
        <img
          v-if="overlayImgUrl && showOverlay && canShowOverlay && (liveOverlay || !correctedOverlayEntities.length)"
          :src="overlayImgUrl"
          class="svg-overlay-img"
          alt=""
          draggable="false"
        >
        <svg
          v-else-if="overlayImgUrl && showOverlay && canShowOverlay && sourceSheet && correctedOverlayEntities.length"
          class="svg-overlay-img"
          :viewBox="`0 0 ${sourceSheet.width} ${sourceSheet.height}`"
          :width="imgW || sourceSheet.width"
          :height="imgH || sourceSheet.height"
          aria-hidden="true"
        >
          <defs>
            <mask
              :id="overlayMaskId"
              maskUnits="userSpaceOnUse"
              x="0"
              y="0"
              :width="sourceSheet.width"
              :height="sourceSheet.height"
              maskContentUnits="userSpaceOnUse"
              mask-type="luminance"
            >
              <rect
                :width="sourceSheet.width"
                :height="sourceSheet.height"
                fill="white"
              />
              <path
                v-for="item in correctedOverlayEntities"
                :key="`mask-${item.key}`"
                :d="item.hitPath"
                fill="black"
              />
            </mask>
          </defs>
          <image
            x="0"
            y="0"
            :width="sourceSheet.width"
            :height="sourceSheet.height"
            :href="overlayImgUrl"
            :mask="`url(#${overlayMaskId})`"
          />
          <svg
            v-for="item in correctedOverlayEntities"
            :key="`corrected-${item.key}`"
            :x="item.x"
            :y="item.y"
            :width="item.width"
            :height="item.height"
            viewBox="0 0 32 24"
            aria-hidden="true"
          >
            <RecognitionSymbol
              :shape="item.shape"
              :background="false"
              fit
              :style="{ width: '100%', height: '100%', color: 'var(--success)', opacity: 1 }"
            />
          </svg>
        </svg>
        <svg
          v-if="sourceSheet && (showOverlay || editable || !!selectedSourceId || !!focusedSourceId)"
          class="source-hit-layer"
          :class="{ editing: editable }"
          :viewBox="`0 0 ${sourceSheet.width} ${sourceSheet.height}`"
          :width="imgW || sourceSheet.width"
          :height="imgH || sourceSheet.height"
          :aria-label="t('components.originalPreview.clickableElementLabel')"
        >
          <path
            v-for="element in disabledElements"
            :key="`disabled-${element.source_id}`"
            :d="element.hit_path"
            class="source-hit source-hit--disabled"
            @click.stop="notifyUnmapped"
          />
          <template
            v-for="(layer, index) in hitLayers"
            :key="index"
          >
            <path
              v-if="layer.mask"
              :d="layer.mask"
              fill="transparent"
              pointer-events="fill"
              aria-hidden="true"
            />
            <g
              v-for="element in layer.marks"
              :key="element.source_id"
            >
              <path
                :d="recovered.get(element.source_id) ?? element.hit_path"
                class="source-hit"
                :style="copista ? { strokeWidth: markerStroke(element.shape) } : undefined"
                :class="{
                  'source-hit--inspection': element.inspection,
                  selected: element.source_id === selectedSourceId,
                  'source-hit--deleted': editable && isElementDeleted(element.source_id),
                }"
                :data-source-id="element.source_id"
                tabindex="0"
                @click.stop="handleSourceClick(element.source_id, $event)"
                @contextmenu.stop.prevent="openMarkerEditor(element.source_id, $event)"
                @keydown.enter.prevent="selectSource(element.source_id, $event)"
              >
                <title v-if="editable && isElementDeleted(element.source_id)">
                  {{ t('convert.marker.restore') }}
                </title>
              </path>
              <path
                :d="paths.get(element.source_id) ?? element.hit_path"
                :stroke-linecap="copista ? 'round' : undefined"
                class="source-hit-outline"
                aria-hidden="true"
              />
            </g>
          </template>
        </svg>
        <svg
          v-if="visibleSuspiciousGlyphs.length && isImage"
          class="source-hit-layer glyph-source-hit-layer"
          :class="{ editing: editable }"
          :viewBox="`0 0 ${entitySheetWidth} ${entitySheetHeight}`"
          :width="imgW || entitySheetWidth"
          :height="imgH || entitySheetHeight"
        >
          <g
            v-for="glyph in visibleSuspiciousGlyphs"
            :key="glyph.glyph_id"
          >
            <path
              :d="glyph.hit_path"
              class="source-hit source-hit--glyph"
              :class="{
                selected: glyph.glyph_id === selectedGlyphId,
                'source-hit--deleted': editable && isElementDeleted(glyph.glyph_id),
              }"
              :data-glyph-id="glyph.glyph_id"
              tabindex="0"
              @click.stop="handleGlyphClick(glyph.glyph_id, $event)"
              @contextmenu.stop.prevent="selectGlyph(glyph.glyph_id, $event, true)"
              @keydown.enter.prevent="selectGlyph(glyph.glyph_id, $event, true)"
            >
              <title v-if="!editable">
                {{ t('convert.marker.locateGlyph') }}
              </title>
              <title v-else-if="isElementDeleted(glyph.glyph_id)">
                {{ t('convert.marker.restore') }}
              </title>
              <title v-else>
                {{ t('convert.marker.delete') }}
              </title>
            </path>
            <path
              :d="glyph.hit_path"
              class="source-hit-outline"
              aria-hidden="true"
            />
          </g>
        </svg>
        <svg
          v-if="showOverlay && canShowOverlay && deletedMarkElements.length > 0"
          class="deleted-mark-layer"
          :viewBox="`0 0 ${sourceSheet?.width ?? 0} ${sourceSheet?.height ?? 0}`"
          :width="imgW || sourceSheet?.width"
          :height="imgH || sourceSheet?.height"
          aria-hidden="true"
        >
          <path
            v-for="element in deletedMarkElements"
            :key="`deleted-mark-${element.source_id}`"
            :d="element.hit_path"
            class="deleted-mark"
            :class="{ 'deleted-mark--restore': isPendingRestore(element.source_id) }"
          />
        </svg>
      </div>
      <div
        v-if="editable && editorVisible"
        class="marker-editor-anchor"
        :style="editorPosition"
        @click.stop
      >
        <slot
          name="marker-editor"
          :close="closeMarkerEditor"
        />
      </div>
    </div>
    <div
      v-if="!fileUrl"
      class="empty-overlay"
    >
      <n-icon
        size="32"
        :depth="3"
      >
        <ImageOutline />
      </n-icon>
      <span>{{ t('components.originalPreview.uploadHint') }}</span>
    </div>
    <div
      v-if="fileUrl"
      class="zoom-bar"
    >
      <span class="zoom-label">{{ zp.displayPercent }}</span>
      <button
        class="zoom-btn"
        :title="t('components.originalPreview.fitWindowTitle')"
        @click="zp.reset()"
      >
        {{ t('components.originalPreview.fit') }}
      </button>
      <button
        v-if="canShowOverlay"
        class="zoom-btn"
        :class="{ active: showOverlay }"
        :title="t('components.originalPreview.toggleOverlayTitle')"
        @click="showOverlay = !showOverlay"
      >
        {{ t('components.originalPreview.overlay') }}
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch, nextTick, useId } from 'vue'
import { t } from '../i18n'
import { ImageOutline } from '@vicons/ionicons5'
import { NIcon } from 'naive-ui'
import { useZoomPan } from '../composables/useZoomPan'
import RecognitionSymbol from './RecognitionSymbol.vue'
import { type SourceMarkerProps, useSourceMarkers } from '../composables/useSourceMarkers'
import { useSourceFocus } from '../composables/preview/useSourceFocus'
import { usePdfPreview } from '../composables/preview/usePdfPreview'
import { useCopistaContours } from '../composables/preview/useCopistaContours'
import { useSourceOverlay } from '../composables/preview/useSourceOverlay'
import { useSourceImage } from '../composables/preview/useSourceImage'

const props = defineProps<SourceMarkerProps>()
const emit = defineEmits<{
  selectSource: [sourceId: string]
  toggleDelete: [sourceId: string]
  selectGlyph: [glyphId: string, openEditor: boolean]
}>()

const containerRef = ref<HTMLElement>()
const zp = useZoomPan(containerRef, { recenterOnResize: true })
const { imgW, imgH, fileUrl, showOverlay, pdfFitUrl, isPdf, isImage } = useSourceImage({ props, zp })

const { pdfPreviewUrl, hasPdfSource } = usePdfPreview({ props, imgW, zp })

const {
  sourceSheet, deletedMarkElements, visibleSuspiciousGlyphs,
  hitLayers, copista, isElementDeleted, isPendingRestore, disabledElements,
  entitySheetWidth, entitySheetHeight, correctedOverlayEntities,
} = useSourceMarkers({ props })

const editorVisible = ref(false)
const { focusedSourceId, locateSource, notifyUnmapped } = useSourceFocus({ props, containerRef, imgW, zp })

const editorPosition = ref<Record<string, string>>({ left: '8px', top: '8px' })
let markerPositionObserver: InstanceType<typeof window.MutationObserver> | null = null
let markerResizeObserver: ResizeObserver | null = null
const overlayMaskId = `candidate-overlay-mask-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
const { overlayImgUrl, canShowOverlay } = useSourceOverlay({ props, isImage })

const { recovered, paths } = useCopistaContours(
  computed(() => copista.value ? sourceSheet.value : null),
  computed(() => props.liveOverlay ? '' : overlayImgUrl.value),
)
const displayFileUrl = computed(() => pdfPreviewUrl.value || fileUrl.value)

type MarkerTarget = { getBoundingClientRect: () => { left: number; right: number; top: number; bottom: number } }

function updateEditorPosition(target: MarkerTarget | null = null): void {
  if (!props.editable || !editorVisible.value) return
  const viewport = containerRef.value
  const inner = viewport?.querySelector<HTMLElement>('.zp-inner')
  const activeTarget = target ?? (props.selectedSourceId
    ? inner?.querySelector(`[data-source-id="${window.CSS.escape(props.selectedSourceId)}"]`)
    : props.selectedGlyphId
      ? inner?.querySelector(`[data-glyph-id="${window.CSS.escape(props.selectedGlyphId)}"]`)
      : null)
  if (!viewport || !activeTarget) return

  const viewportRect = viewport.getBoundingClientRect()
  const targetRect = activeTarget.getBoundingClientRect()
  const gap = 10
  const panelWidth = Math.min(318, Math.max(220, viewport.clientWidth - 16))
  const panelHeight = Math.min(470, Math.max(180, viewport.clientHeight - 16))
  const markerCenterX = (targetRect.left + targetRect.right) / 2 - viewportRect.left
  const markerCenterY = (targetRect.top + targetRect.bottom) / 2 - viewportRect.top
  const left = markerCenterX + panelWidth + gap <= viewport.clientWidth - 8
    ? markerCenterX + gap
    : markerCenterX - panelWidth - gap >= 8
      ? markerCenterX - panelWidth - gap
      : Math.max(8, Math.min(viewport.clientWidth - panelWidth - 8, markerCenterX - panelWidth / 2))
  const top = Math.max(8, Math.min(viewport.clientHeight - panelHeight - 8, markerCenterY - 40))
  editorPosition.value = { left: `${left}px`, top: `${top}px` }
}

function markerStroke(shape?: string | null): number {
  // 仅为小点保留少量容差，缩小时按原图比例收窄。
  if (shape === 'AUGMENTATION_DOT' || shape === 'STACCATO') {
    return Math.min(3, 3 * zp.scale.value * imgW.value / (sourceSheet.value?.width || 1))
  }
  return 0
}

function selectSource(sourceId: string, event: Event): void {
  if (props.busy) return
  if (props.editable) {
    editorVisible.value = true
    updateEditorPosition(event.currentTarget as unknown as MarkerTarget)
    requestAnimationFrame(() => updateEditorPosition())
  }
  emit('selectSource', sourceId)
}

function handleSourceClick(sourceId: string, event: Event): void {
  if (props.busy) return
  if (props.editable) {
    editorVisible.value = false
    const entity = props.entities?.find((item) => item.source_id === sourceId)
    if (entity?.tag === 'inspection') return
    if (entity) {
      // 左键只切换删除状态，避免蓝色选框盖住红色的待删除轮廓。
      emit('toggleDelete', sourceId)
    }
    return
  }
  selectSource(sourceId, event)
}

function openMarkerEditor(sourceId: string, event: MouseEvent): void {
  if (props.busy) return
  if (!props.editable) {
    selectSource(sourceId, event)
    return
  }
  editorVisible.value = true
  updateEditorPosition(event.currentTarget as unknown as MarkerTarget)
  emit('selectSource', sourceId)
  requestAnimationFrame(() => updateEditorPosition())
}

function closeMarkerEditor(): void {
  editorVisible.value = false
}

function selectGlyph(glyphId: string, event: Event, openEditor: boolean): void {
  if (props.busy) return
  editorVisible.value = openEditor
  if (openEditor) {
    updateEditorPosition(event.currentTarget as unknown as MarkerTarget)
    requestAnimationFrame(() => updateEditorPosition())
  }
  emit('selectGlyph', glyphId, openEditor)
}

function handleGlyphClick(glyphId: string, event: MouseEvent): void {
  if (props.busy) return
  if (props.editable) {
    editorVisible.value = false
    emit('toggleDelete', glyphId)
    return
  }
  // 普通预览模式下，已插入的 glyph 仍可定位到简谱对应位置。
  selectGlyph(glyphId, event, false)
}

defineExpose({ locateSource })

watch(() => props.editable, (editable) => {
  if (!editable) editorVisible.value = false
})

watch(() => [props.selectedSourceId, props.selectedGlyphId] as const, async () => {
  await nextTick()
  updateEditorPosition()
})

function onImgLoad(e: Event) {
  const img = e.target as HTMLImageElement
  const isEnhancedPdf = hasPdfSource.value
    && !!pdfPreviewUrl.value
    && (img.currentSrc || img.src) === pdfPreviewUrl.value
  if (!isEnhancedPdf && img.naturalWidth > 0 && img.naturalHeight > 0) {
    // 高清 PDF 只替换位图源；逻辑尺寸始终保持 OMR 坐标系，避免叠加层漂移。
    imgW.value = img.naturalWidth
    imgH.value = img.naturalHeight
    requestAnimationFrame(() => zp.fitToView())
  }
}

onMounted(() => {
  const inner = containerRef.value?.querySelector<HTMLElement>('.zp-inner')
  if (inner) {
    markerPositionObserver = new window.MutationObserver(() => updateEditorPosition())
    markerPositionObserver.observe(inner, { attributes: true, attributeFilter: ['style'] })
  }
  if (containerRef.value) {
    markerResizeObserver = new ResizeObserver(() => updateEditorPosition())
    markerResizeObserver.observe(containerRef.value)
  }
})
onUnmounted(() => {
  markerPositionObserver?.disconnect()
  markerResizeObserver?.disconnect()

})
</script>

<style scoped src="../styles/PreviewViewport.css"></style>
<style scoped src="../styles/OriginalPreview.css"></style>
