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
          v-else-if="overlayImgUrl && canShowOverlay && sourceSheet && correctedOverlayEntities.length"
          v-show="showOverlay"
          ref="correctedSvg"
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
            @pointermove="hoverThroughMark"
            @pointerleave="passiveMeasure = null"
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
              @pointermove="hoverThroughMark"
              @pointerleave="passiveMeasure = null"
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
                @contextmenu.stop.prevent="selectSource(element.source_id, $event)"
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
          v-if="!editable && isImage && sourceSheet && sourceMeasureBoxes.length"
          class="measure-review-hit-layer"
          :viewBox="`0 0 ${sourceSheet.width} ${sourceSheet.height}`"
          :width="imgW || sourceSheet.width"
          :height="imgH || sourceSheet.height"
          :aria-label="t('convert.review.hint')"
        >
          <defs>
            <linearGradient
              :id="gradientId"
              spreadMethod="repeat"
              x2="100%"
              y2="20%"
            >
              <stop
                v-for="(color, i) in rainbow"
                :key="i"
                :offset="i / (rainbow.length - 1)"
                :stop-color="color"
              />
              <animateTransform
                attributeName="gradientTransform"
                type="translate"
                from="0 0"
                to="1 .2"
                dur="1.6s"
                repeatCount="indefinite"
              />
            </linearGradient>
          </defs>
          <rect
            v-for="box in sourceMeasureBoxes"
            :key="`review-${box.key}`"
            :x="box.x"
            :y="box.y"
            :width="box.width"
            :height="box.height"
            class="measure-review-hit"
            :class="{
              selected: selectedMeasureKeys?.includes(box.key),
              'hover-through': passiveMeasure === box.key,
              queued: queuedMeasureKeys?.has(box.key),
              reviewing: reviewingMeasureKeys?.has(box.key),
            }"
            :style="reviewingMeasureKeys?.has(box.key) ? { stroke: `url(#${gradientId})` } : {}"
            :data-measure-key="box.key"
            tabindex="0"
            @click.stop="selectMeasure(box.key, $event)"
            @keydown.enter.prevent="selectMeasure(box.key, $event)"
          >
            <title>{{ box.key }} · {{ t('convert.review.hint') }}</title>
          </rect>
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
import { computed, ref, useId } from 'vue'
import { useMeasureHover, useMarkerEditor, type MarkerEvents } from '../composables/preview/useMarkerEditor'
import { cropMeasure } from '../utils/reviewImages'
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
const emit = defineEmits<MarkerEvents>()

const containerRef = ref<HTMLElement>()
const zp = useZoomPan(containerRef, { recenterOnResize: true })
const { imgW, imgH, fileUrl, showOverlay, pdfFitUrl, isPdf, isImage } = useSourceImage({ props, zp })

const { pdfPreviewUrl, hasPdfSource } = usePdfPreview({ props, imgW, zp })

const {
  sourceSheet, deletedMarkElements, visibleSuspiciousGlyphs,
  hitLayers, copista, isElementDeleted, isPendingRestore, disabledElements,
  entitySheetWidth, entitySheetHeight, correctedOverlayEntities, sourceMeasureBoxes,
} = useSourceMarkers({ props })

const {
  editorVisible, editorPosition, selectSource, handleSourceClick,
  closeMarkerEditor, selectGlyph, handleGlyphClick, selectMeasure,
} = useMarkerEditor(props, containerRef, sourceMeasureBoxes, emit)
const { focusedSourceId, locateSource, notifyUnmapped } = useSourceFocus({ props, containerRef, imgW, zp })

const overlayMaskId = `candidate-overlay-mask-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
const { overlayImgUrl, overlayBlob, canShowOverlay } = useSourceOverlay({ props, isImage })

const { recovered, paths } = useCopistaContours(
  computed(() => copista.value ? sourceSheet.value : null),
  computed(() => props.liveOverlay ? '' : overlayImgUrl.value),
)
const displayFileUrl = computed(() => pdfPreviewUrl.value || fileUrl.value)

function markerStroke(shape?: string | null): number {
  // 仅为小点保留少量容差，缩小时按原图比例收窄。
  if (shape === 'AUGMENTATION_DOT' || shape === 'STACCATO') {
    return Math.min(3, 3 * zp.scale.value * imgW.value / (sourceSheet.value?.width || 1))
  }
  return 0
}

const correctedSvg = ref<SVGSVGElement | null>(null)
const { passiveMeasure, hoverThroughMark } = useMeasureHover(props, containerRef, sourceSheet, showOverlay)

const gradientId = useId()
const rainbow = ['#ff436c', '#ff9900', '#e6cf00', '#00c986', '#00acf6', '#8455ff', '#ff436c']

function prepareReview(key: string) {
  const box = sourceMeasureBoxes.value.find(item => item.key === key)
  if (!box || !sourceSheet.value || !fileUrl.value || !overlayImgUrl.value) return
  const sheet = sourceSheet.value
  return { box, crop: () => cropMeasure(box, sheet, {
    source: fileUrl.value, overlay: overlayImgUrl.value, blob: overlayBlob.value, corrected: correctedSvg.value,
  }) }
}

defineExpose({ locateSource, prepareReview })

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

</script>

<style scoped src="../styles/PreviewViewport.css"></style>
<style scoped src="../styles/OriginalPreview.css"></style>
