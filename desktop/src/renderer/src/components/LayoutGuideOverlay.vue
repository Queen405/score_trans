<template>
  <svg
    class="layout-guide-overlay"
    :width="width"
    :height="height"
    :viewBox="`0 0 ${width} ${height}`"
    :style="{ '--guide-label-size': `${12 * screenUnit}px`, '--guide-label-halo': `${3 * screenUnit}px` }"
    aria-hidden="true"
  >
    <line
      v-if="footerProtectionY !== null"
      class="footer-protection-line"
      x1="0"
      :x2="width"
      :y1="Math.min(footerProtectionY, height)"
      :y2="Math.min(footerProtectionY, height)"
    />
    <line
      v-for="line in marginLines"
      :key="line.side"
      class="margin-line"
      :class="{ active: line.side === margins?.active }"
      :data-edge="line.side"
      :x1="line.x1"
      :x2="line.x2"
      :y1="line.y1"
      :y2="line.y2"
    />
    <text
      v-if="marginLabel"
      class="guide-label"
      :x="marginLabel.x"
      :y="marginLabel.y"
      :text-anchor="marginLabel.anchor"
    >{{ marginLabel.text }}</text>
    <g
      v-if="headerGap"
      class="header-gap"
    >
      <path
        :d="`M ${rulerX - capHalfWidth} ${headerGap.headerBottomY} h ${2 * capHalfWidth}
             M ${rulerX} ${headerGap.headerBottomY} V ${headerGap.firstSystemTopY}
             M ${rulerX - capHalfWidth} ${headerGap.firstSystemTopY} h ${2 * capHalfWidth}`"
      />
      <text
        class="guide-label"
        :x="rulerX + 8 * screenUnit"
        :y="Math.max(8 * screenUnit, (headerGap.headerBottomY + headerGap.firstSystemTopY) / 2)"
        dominant-baseline="middle"
      >{{ headerGap.millimetres }} mm</text>
    </g>
  </svg>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { t } from '../i18n'
import { layoutMarginLines, type LayoutPreviewGuides } from '../utils/layoutPreview'

const props = defineProps<LayoutPreviewGuides & { width: number; height: number; scale: number }>()

const marginLabels = {
  top: 'settings.appearance.marginTop',
  bottom: 'settings.appearance.marginBottom',
  left: 'settings.appearance.marginLeft',
  right: 'settings.appearance.marginRight',
} as const

const marginLines = computed(() => props.margins
  ? layoutMarginLines(props.margins.values, props.width, props.height)
  : [])
const screenUnit = computed(() => 1 / props.scale)
const marginLabel = computed(() => {
  const line = marginLines.value.find(line => line.side === props.margins?.active)
  if (!line) return null
  const text = `${t(marginLabels[line.side])} · ${line.millimetres} mm`
  const unit = screenUnit.value
  const sideLabelY = (marginLines.value.find(line => line.side === 'top')?.y1 ?? 0) + 17 * unit
  switch (line.side) {
    case 'top': {
      const y = line.y1 >= 17 * unit ? line.y1 - 5 * unit : line.y1 + 17 * unit
      return { text, x: props.width / 2, y, anchor: 'middle' }
    }
    case 'bottom': {
      const y = props.height - line.y1 >= 19 * unit ? line.y1 + 16 * unit : line.y1 - 7 * unit
      return { text, x: props.width / 2, y, anchor: 'middle' }
    }
    case 'left': return { text, x: line.x1 + 7 * unit, y: sideLabelY, anchor: 'start' }
    case 'right': return { text, x: line.x1 - 7 * unit, y: sideLabelY, anchor: 'end' }
    default: return null
  }
})
const capHalfWidth = computed(() => 4 * screenUnit.value)
const rulerX = computed(() => Math.max(8 * screenUnit.value, (props.headerGap?.leftMargin ?? 0) * props.width / 420))
</script>

<style scoped>
.layout-guide-overlay {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.margin-line {
  stroke: var(--text-tertiary, #94a3b8);
  stroke-dasharray: 5 5;
  vector-effect: non-scaling-stroke;
}

.margin-line:not(.active) {
  opacity: 0.65;
}

line.active,
.footer-protection-line,
.header-gap path {
  fill: none;
  stroke: var(--accent, #4c6ef5);
  stroke-width: 1.5;
  stroke-dasharray: none;
  vector-effect: non-scaling-stroke;
}

.guide-label {
  fill: var(--accent, #4c6ef5);
  stroke: #fff;
  stroke-width: var(--guide-label-halo);
  stroke-linejoin: round;
  paint-order: stroke;
  font-size: var(--guide-label-size);
  font-weight: 600;
}
</style>
