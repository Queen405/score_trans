<template>
  <svg
    v-if="usesNotehead && fit"
    class="recognition-symbol recognition-symbol--fit"
    :viewBox="glyphViewBox"
    aria-hidden="true"
  >
    <g
      ref="paintedGlyph"
      :transform="glyphCenterTransform"
    >
      <NoteheadSymbol
        :shape="shape"
        :background="background"
        fit
      />
    </g>
  </svg>
  <svg
    v-else-if="glyph || !usesNotehead"
    class="recognition-symbol"
    :class="{ 'recognition-symbol--fit': fit }"
    :viewBox="glyphViewBox"
    :preserve-aspect-ratio="normalize && isTallRest ? 'none' : 'xMidYMid meet'"
    :data-rest-size="restSize"
    aria-hidden="true"
  >
    <g
      ref="paintedGlyph"
      :transform="glyphCenterTransform"
    >
      <text
        ref="glyphText"
        x="24"
        y="27"
        text-anchor="middle"
      >{{ glyph || symbol }}</text>
    </g>
  </svg>
  <NoteheadSymbol
    v-else
    :shape="shape"
    :background="background"
  />
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { smuflCharacter, symbolText } from '../utils/recognitionGlyph'
import NoteheadSymbol from './NoteheadSymbol.vue'

type GlyphText = {
  textContent: string | null
  getBBox: () => { x: number; y: number; width: number; height: number }
}

const props = withDefaults(defineProps<{
  shape: string
  background?: boolean
  /** Fill the supplied SVG bounds when used as an image replacement. */
  fit?: boolean
  /** Center the painted font glyph, rather than its baseline, inside the SVG. */
  center?: boolean
  /** Scale each painted glyph independently to fill the available bounds. */
  normalize?: boolean
}>(), {
  background: true,
  fit: false,
  center: false,
  normalize: false,
})

const paintedGlyph = ref<GlyphText | null>(null)
const glyphText = ref<GlyphText | null>(null)
const glyphCenterTransform = ref('')

const usesNotehead = computed(() => /NOTEHEAD|WHOLE_NOTE/.test(props.shape))
const isTallRest = computed(() => /^(?:QUARTER_REST|EIGHTH_REST|SIXTEENTH_REST|THIRTY_SECOND_REST|SIXTY_FOURTH_REST|ONE_(?:16|32|64|128)TH_REST)$/.test(props.shape))
const isEnlargedRest = computed(() => /^(?:QUARTER_REST|EIGHTH_REST|SIXTEENTH_REST|ONE_16TH_REST)$/.test(props.shape))
const restSize = computed(() => {
  if (!props.normalize) return undefined
  if (isEnlargedRest.value) return 'large'
  if (isTallRest.value) return 'regular'
  return undefined
})
const baseViewBox = computed(() => (usesNotehead.value && props.fit ? '0 0 32 24' : '0 0 48 36'))
const glyphViewBox = ref(baseViewBox.value)

function paintedBounds(glyph: GlyphText): { x: number; y: number; width: number; height: number } {
  const fallback = glyph.getBBox()
  const text = glyphText.value
  if (!text?.textContent) return fallback
  const context = document.createElement('canvas').getContext('2d')
  if (!context) return fallback
  const style = window.getComputedStyle(text as unknown as HTMLElement)
  context.font = `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`
  context.textAlign = 'center'
  const metrics = context.measureText(text.textContent)
  const width = metrics.actualBoundingBoxLeft + metrics.actualBoundingBoxRight
  const height = metrics.actualBoundingBoxAscent + metrics.actualBoundingBoxDescent
  if (!width || !height) return fallback
  return {
    x: 24 - metrics.actualBoundingBoxLeft,
    y: 27 - metrics.actualBoundingBoxAscent,
    width,
    height,
  }
}

function scheduleGlyphLayout(): void {
  void nextTick(() => {
    const glyph = paintedGlyph.value
    if ((!props.center && !props.normalize) || !glyph) {
      glyphCenterTransform.value = ''
      glyphViewBox.value = baseViewBox.value
      return
    }
    if (props.normalize && usesNotehead.value && props.fit) {
      glyphCenterTransform.value = ''
      glyphViewBox.value = '3 2 26 20'
      return
    }
    const bounds = paintedBounds(glyph)
    if (!bounds.width || !bounds.height) return
    if (props.normalize) {
      const padding = Math.max(0.2, Math.max(bounds.width, bounds.height) * 0.03)
      glyphCenterTransform.value = ''
      glyphViewBox.value = [
        bounds.x - padding,
        bounds.y - padding,
        bounds.width + padding * 2,
        bounds.height + padding * 2,
      ].join(' ')
      return
    }
    glyphViewBox.value = baseViewBox.value
    const centerX = usesNotehead.value && props.fit ? 16 : 24
    const centerY = usesNotehead.value && props.fit ? 12 : 18
    const dx = centerX - (bounds.x + bounds.width / 2)
    const dy = centerY - (bounds.y + bounds.height / 2)
    glyphCenterTransform.value = `translate(${dx.toFixed(3)} ${dy.toFixed(3)})`
  })
}

watch(() => [props.shape, props.center, props.normalize, props.fit], scheduleGlyphLayout)

onMounted(() => {
  scheduleGlyphLayout()
  // Re-measure once Bravura is available; fallback fonts have different bounds.
  void document.fonts.ready.then(scheduleGlyphLayout)
})
const glyph = computed(() => smuflCharacter(props.shape))
const symbol = computed(() => symbolText(props.shape))
</script>

<style scoped>
@font-face {
  font-family: 'ScoreTransBravura';
  src: url('../assets/Bravura.otf') format('opentype');
  font-style: normal;
  font-weight: normal;
  font-display: block;
}

.recognition-symbol {
  width: 42px;
  height: 32px;
  color: currentColor;
}

text {
  fill: currentColor;
  font-family: 'ScoreTransBravura', 'Bravura', 'Segoe UI Symbol', 'Noto Music', serif;
  font-size: 27px;
  font-weight: normal;
}

.recognition-symbol--fit text {
  font-size: 38px;
}
</style>
