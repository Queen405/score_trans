<template>
  <div
    ref="rootRef"
    class="live-preview"
  >
    <div
      v-if="svg"
      ref="hostRef"
      class="live-svg"
    />
    <div
      v-else
      class="live-status"
    >
      {{ loading ? t('components.liveJianpuPreview.rendering') : t('components.liveJianpuPreview.inputHint') }}
    </div>
    <div
      v-if="loading && svg"
      class="live-loading"
      role="status"
    >
      {{ t('components.liveJianpuPreview.rendering') }}
    </div>
    <div
      v-if="error"
      class="live-error"
      role="status"
    >
      <span v-if="svg">{{ t('components.liveJianpuPreview.showLastPreview') }} </span>{{ error }}
    </div>
    <div
      v-else-if="warnings?.length"
      class="live-warning"
      role="status"
    >
      <div
        v-for="warning in warnings"
        :key="warning.id"
      >
        {{ present(warning.message) }}
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from "vue"
import type { SyntaxDiagnostic } from '../models/types'
import { sanitizeSvg } from "../utils/svgSanitizer"
import { t, present } from '../i18n'

const props = defineProps<{ svg: string; loading?: boolean; error?: string; warnings?: SyntaxDiagnostic[] }>()
const rootRef = ref<HTMLDivElement | null>(null)
const hostRef = ref<HTMLDivElement | null>(null)
let resizeObserver: ResizeObserver | undefined

const CONTENT_PADDING = 12
const LIVE_PREVIEW_SCALE = 1.2

interface ContentBox {
  x: number
  y: number
  width: number
  height: number
}

function contentBBox(svg: SVGSVGElement): ContentBox | null {
  const content = svg.querySelector<SVGGElement>(".publication-content")
  if (!content) return null
  const svgRect = svg.getBoundingClientRect()
  const rect = content.getBoundingClientRect()
  if (svgRect.width <= 0 || svgRect.height <= 0 || rect.width <= 0 || rect.height <= 0) {
    return null
  }
  const viewBox = svg.viewBox.baseVal
  if (viewBox.width <= 0 || viewBox.height <= 0) return null
  const kx = viewBox.width / svgRect.width
  const ky = viewBox.height / svgRect.height
  return {
    x: (rect.left - svgRect.left) * kx,
    y: (rect.top - svgRect.top) * ky,
    width: rect.width * kx,
    height: rect.height * ky,
  }
}

function fitSvg(): void {
  const root = rootRef.value
  const svg = hostRef.value?.querySelector("svg")
  if (!root || !root.clientWidth || !root.clientHeight || !svg || svg.hasAttribute("data-live-fit")) return
  for (const chrome of Array.from(
    svg.querySelectorAll(".page-background, .page-number, text[opacity='0']"),
  )) {
    chrome.remove()
  }
  const bbox = contentBBox(svg)
  if (!bbox) return
  const width = bbox.width + CONTENT_PADDING * 2
  const height = bbox.height + CONTENT_PADDING * 2
  svg.setAttribute(
    "viewBox",
    `${bbox.x - CONTENT_PADDING} ${bbox.y - CONTENT_PADDING} ${width} ${height}`,
  )
  svg.setAttribute("width", `${width * LIVE_PREVIEW_SCALE}`)
  svg.setAttribute("height", `${height * LIVE_PREVIEW_SCALE}`)
  svg.setAttribute("data-live-fit", "")
}

// 清洗后的节点直接挂载，避免将 SVG 序列化再交给 HTML 解析器。
watch([hostRef, () => props.svg], ([host, source]) => {
  if (!host || !source) return
  host.replaceChildren(sanitizeSvg(source))
  fitSvg()
}, { flush: 'post' })
onMounted(() => {
  if (!rootRef.value) return
  // 工作台隐藏时无法测量 SVG，重新显示后由尺寸变化触发适配。
  resizeObserver = new ResizeObserver(fitSvg)
  resizeObserver.observe(rootRef.value)
})
onUnmounted(() => resizeObserver?.disconnect())
</script>
<style scoped>
.live-preview {
  position: relative;
  height: 100%;
  overflow: hidden;
  background: var(--panel-bg, #fff);
}

.theme-dark .live-preview {
  background: var(--bg-base);
}

.live-svg {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

.live-svg:deep(svg) {
  display: block;
  flex: none;
}

.theme-dark .live-svg {
  background: var(--score-preview-paper);
}

.live-svg:deep(svg[data-live-fit]) {
  max-width: 100%;
  max-height: 100%;
}

.live-status {
  height: 100%;
  display: grid;
  place-items: center;
  color: var(--text-tertiary);
}

.live-loading {
  position: absolute;
  top: 6px;
  right: 10px;
  color: var(--text-tertiary);
  font-size: 12px;
}

.live-error, .live-warning {
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  padding: 6px 10px;
  background: rgba(180, 40, 40, .12);
  color: #c0392b;
  font-size: 12px;
}
.live-warning {
  background: rgba(170, 110, 0, .12);
  color: #946000;
}
</style>
