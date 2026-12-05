<template>
  <div
    ref="rootRef"
    class="inline-measure-svg"
    v-html="safeSvg"
  />
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { sanitizeSvg } from '../utils/svgSanitizer'

const props = defineProps<{ svg: string }>()
const rootRef = ref<HTMLDivElement | null>(null)
const safeSvg = computed(() => {
  if (!props.svg) return ''
  try {
    return sanitizeSvg(props.svg).outerHTML
  } catch {
    return ''
  }
})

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
  const padding = 3
  svg.setAttribute(
    'viewBox',
    `${box.x - padding} ${box.y - padding} ${box.width + padding * 2} ${box.height + padding * 2}`,
  )
  svg.setAttribute('width', `${box.width + padding * 2}`)
  svg.setAttribute('height', `${box.height + padding * 2}`)
  svg.setAttribute('data-inline-fit', '')
}

watch(() => props.svg, () => {
  void nextTick(fitSvg)
})
onMounted(() => {
  void nextTick(fitSvg)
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
