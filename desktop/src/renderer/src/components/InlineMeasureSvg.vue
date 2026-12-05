<template>
  <div
    ref="rootRef"
    class="inline-measure-svg"
    v-html="safeSvg"
  />
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { sanitizeSvg } from '../utils/svgSanitizer'

const props = withDefaults(defineProps<{
  svg: string
  terminal?: boolean
}>(), {
  terminal: false,
})
const rootRef = ref<HTMLDivElement | null>(null)
const safeSvg = computed(() => {
  if (!props.svg) return ''
  try {
    const svg = sanitizeSvg(props.svg)
    normalizeBarline(svg)
    return svg.outerHTML
  } catch {
    return ''
  }
})

function normalizeBarline(svg: SVGSVGElement): void {
  // A one-measure score always ends with a final barline. Interior measures
  // need the single barline used inside a real system instead.
  if (props.terminal) return
  const lines = Array.from(
    svg.querySelectorAll<SVGGraphicsElement>('line.terminal-barline'),
  )
  if (!lines.length) return
  const boundary = lines.reduce((right, line) => (
    Number(line.getAttribute('x1')) > Number(right.getAttribute('x1'))
      ? line
      : right
  ))
  for (const line of lines) {
    if (line === boundary) continue
    line.remove()
  }
  boundary.setAttribute('class', 'measure')
  boundary.setAttribute('stroke-width', '1.5')
}

function readNoteBaseline(content: SVGGElement): number | null {
  const note = content.querySelector<SVGGElement>('g.note[transform]')
  const match = /translate\(\s*[-\d.]+[\s,]+([-\d.]+)\s*\)/.exec(
    note?.getAttribute('transform') ?? '',
  )
  if (!match) return null
  const value = Number(match[1])
  return Number.isFinite(value) ? value : null
}

function fitSvg(): void {
  const host = rootRef.value
  const svg = host?.querySelector('svg')
  if (!host || !svg) return
  for (const node of Array.from(
    svg.querySelectorAll('.page-background, .page-number, .measure-no, text[opacity="0"]'),
  )) {
    node.remove()
  }
  const content = svg.querySelector<SVGGElement>('.publication-content')
  if (!content) return
  const box = content.getBBox()
  if (box.width <= 0 || box.height <= 0) return
  // Each measure is rendered as its own one-measure system. Crop around the
  // note baseline instead of the ink box so octave dots and lyrics do not
  // shift the notes up or down relative to neighbouring measures.
  const baseline = readNoteBaseline(content)
  const padding = 3
  const top = baseline === null ? box.y : Math.min(box.y, baseline - 40)
  const bottom = baseline === null
    ? box.y + box.height
    : Math.max(box.y + box.height, baseline + 26)
  svg.setAttribute(
    'viewBox',
    `${box.x - padding} ${top - padding} ${box.width + padding * 2} ${bottom - top + padding * 2}`,
  )
  svg.setAttribute('width', `${box.width + padding * 2}`)
  svg.setAttribute('height', `${bottom - top + padding * 2}`)
  svg.setAttribute('data-inline-fit', '')
}

watch([() => props.svg, () => props.terminal], () => {
  void nextTick(fitSvg)
})
let observer: ResizeObserver | null = null
onMounted(() => {
  void nextTick(fitSvg)
  // The editor is mounted while its tab may still be hidden; getBBox returns
  // zero there. Re-fit once the host gets a layout box.
  if (typeof ResizeObserver !== 'undefined' && rootRef.value) {
    observer = new ResizeObserver(() => {
      fitSvg()
    })
    observer.observe(rootRef.value)
  }
})
onUnmounted(() => {
  observer?.disconnect()
  observer = null
})
</script>

<style scoped>
.inline-measure-svg {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 42px;
}

.inline-measure-svg :deep(svg) {
  display: block;
  width: auto;
  height: auto;
  max-width: 100%;
  max-height: 160px;
  overflow: visible;
}
</style>
