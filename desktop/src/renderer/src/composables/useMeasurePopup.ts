import { computed, ref, shallowRef, watch, type Ref } from 'vue'
import { measureEditorLayout, measureEditorTokens } from '../utils/measureEditor'
import type { SourceHitBox } from '../utils/sourceAnchorSelection'
import type { RenderPageMeasureBox } from '../models/types'
import { useSettingsStore } from '../stores/settings'
import type { usePublicationLinks } from './usePublicationLinks'
import type { useZoomPan } from './useZoomPan'

interface PopupOptions {
  rootCoordinateBBox: ReturnType<typeof usePublicationLinks>['rootCoordinateBBox']
  targetBBox: ReturnType<typeof usePublicationLinks>['targetBBox']
  svgRoot: () => SVGSVGElement | null
  measureKey: (box: RenderPageMeasureBox) => string
  measureEditor: Ref<{ box: RenderPageMeasureBox } | null>
  measureDraft: Ref<string>
  measureDraftError: Ref<string>
  measureTextareaRef: Ref<HTMLTextAreaElement | undefined>
  props: { measureBoxes: RenderPageMeasureBox[] }
  containerRef: Ref<HTMLElement | undefined>
  zp: ReturnType<typeof useZoomPan>
}

interface MeasureInk {
  key: string
  label: boolean
  bounds: SourceHitBox
}

function collectMeasureInk(
  svg: SVGSVGElement,
  rootCoordinateBBox: PopupOptions['rootCoordinateBBox'],
  targetBBox: PopupOptions['targetBBox'],
): MeasureInk[] {
  const ink: MeasureInk[] = []
  const groups = svg.querySelectorAll<SVGGElement>(
    '.publication-content > :is(g[data-measure-key], .measure-inline-preview):not([opacity="0"])',
  )
  for (const group of groups) {
    const preview = group.getAttribute('data-preview-measure-key')
    const key = preview ?? group.getAttribute('data-measure-key')
    if (!key) continue
    for (const node of Array.from(group.children)) {
      if (!(node instanceof SVGGraphicsElement) || node.getAttribute('opacity') === '0') continue
      // Inline previews are fitted to the original slot, so their stored page boxes no longer apply.
      const bounds = preview ? rootCoordinateBBox(node, svg) : targetBBox(node, svg)
      if (bounds && bounds.height > 0) ink.push({ key, label: node.classList.contains('measure-no'), bounds })
    }
  }
  return ink
}

/** 从同一组墨迹测量悬浮框、选中框和编辑浮条。页面缩放只改变投影，重绘时才丢弃缓存。 */
export function useMeasurePopup({
  svgRoot, rootCoordinateBBox, targetBBox, measureKey, measureEditor, measureDraft,
  measureDraftError, measureTextareaRef, props, containerRef, zp,
}: PopupOptions) {
  const settings = useSettingsStore()
  const measurePopupRef = ref<HTMLElement>()
  const measureSelectionRef = ref<HTMLElement>()
  const measureHoverRef = ref<HTMLElement>()
  const measureSizerRef = ref<HTMLElement>()
  const diagnostic = shallowRef<{
    box: RenderPageMeasureBox
    severity: 'warning' | 'error'
    anchor: SVGRectElement
    sequence: number
  } | null>(null)
  const diagnosticFrame = ref<HTMLElement>()
  const diagnosticSizer = ref<HTMLElement>()
  const hoverKey = ref('')
  const measureHighlightRef = ref<HTMLElement>()
  const composingMeasure = ref(false)
  const hoveredMeasure = computed(() => {
    const key = hoverKey.value
    if (!key || (measureEditor.value && measureKey(measureEditor.value.box) === key)) return
    if (diagnostic.value && measureKey(diagnostic.value.box) === key) return
    return props.measureBoxes.find(box => measureKey(box) === key)
  })
  const measureTokens = computed(() => settings.jianpuSyntaxHighlight
    ? measureEditorTokens(measureDraft.value)
    : [{ type: 'plain', text: measureDraft.value }])

  function syncMeasureScroll(): void {
    const textarea = measureTextareaRef.value
    const highlight = measureHighlightRef.value
    if (!textarea || !highlight) return
    highlight.scrollTop = textarea.scrollTop
    highlight.scrollLeft = textarea.scrollLeft
  }

  // Cache page coordinates until the drawing changes. Moving across measures
  // should not require a new SVG layout for every glyph on the page.
  let pageInk: MeasureInk[] | undefined

  function positionMeasureFrame(box: RenderPageMeasureBox, frame: HTMLElement, popup: HTMLElement): void {
    const container = containerRef.value
    const svg = svgRoot()
    if (!container || !svg) return
    const key = measureKey(box)
    const zone = svg.querySelector(`.measure-hot-zone[data-measure-key="${key}"], [data-diagnostic-anchor="${key}"]`)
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
    pageInk ??= collectMeasureInk(svg, rootCoordinateBBox, targetBBox)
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
    if (diagnostic.value && diagnosticFrame.value && diagnosticSizer.value) {
      positionMeasureFrame(diagnostic.value.box, diagnosticFrame.value, diagnosticSizer.value)
    }
    if (hoveredMeasure.value && measureHoverRef.value && measureSizerRef.value) {
      positionMeasureFrame(hoveredMeasure.value, measureHoverRef.value, measureSizerRef.value)
    }
  }

  watch([zp.scale, zp.tx, zp.ty, measureDraft, measureDraftError, hoveredMeasure, diagnostic], positionMeasureEditor, { flush: 'post' })
  // Observe the real dimensions, including multi-line drafts and validation messages.
  watch([measurePopupRef, measureSizerRef, diagnosticSizer], (elements, _, onCleanup) => {
    if (!elements.some(Boolean) || !containerRef.value) return
    const observer = new ResizeObserver(positionMeasureEditor)
    for (const element of elements) if (element) observer.observe(element)
    observer.observe(containerRef.value)
    onCleanup(() => observer.disconnect())
  }, { flush: 'post' })

  function invalidateInk() {
    pageInk = undefined
  }

  return {
    diagnostic, diagnosticFrame, diagnosticSizer,
    measurePopupRef, measureSelectionRef, measureHoverRef, measureSizerRef,
    measureHighlightRef, composingMeasure, hoveredMeasure, measureTokens,
    syncMeasureScroll, hoverKey, positionMeasureEditor, invalidateInk,
  }
}
