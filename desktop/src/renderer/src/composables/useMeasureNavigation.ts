import { nextTick } from 'vue'
import { findMeasureGroup, setMeasureZoneGeometry } from '../utils/publicationMeasureSvg'
import type { RenderPageMeasureBox } from '../models/types'
import { LatestAsyncGate } from '../utils/latestAsyncGate'
import { useMeasureEditor } from './useMeasureEditor'
import type { Ref } from 'vue'

interface MeasureNavigationOptions {
  svgRoot: () => SVGSVGElement | null
  diagnostic: ReturnType<typeof useMeasureEditor>['diagnostic']
  svgLoadGate: LatestAsyncGate
  mountedSvgFileId: Ref<string>
  hasPendingMeasureEdit: () => boolean
  cancelMeasureEdit: () => void
  measureKey: ReturnType<typeof useMeasureEditor>['measureKey']
  keepTargetVisible: (target: SVGGraphicsElement, keepVisiblePosition?: boolean) => void
  containerRef: Ref<HTMLElement | undefined>
  props: { svgFileId: string; measureBoxes: RenderPageMeasureBox[] }
}

/** 诊断定位等待最新 SVG 装载和缩放恢复。中途换页或用户存在未确认的编辑时，放弃本次定位。 */
export function useMeasureNavigation({
  svgRoot, diagnostic, svgLoadGate, mountedSvgFileId, hasPendingMeasureEdit,
  cancelMeasureEdit, measureKey, keepTargetVisible, containerRef, props,
}: MeasureNavigationOptions) {
  let sequence = 0
  let diagnosticMeasureTimer: ReturnType<typeof setTimeout> | null = null

  function clearDiagnosticMeasureHighlight(): void {
    if (diagnosticMeasureTimer !== null) clearTimeout(diagnosticMeasureTimer)
    diagnosticMeasureTimer = null
    diagnostic.value?.anchor.remove()
    diagnostic.value = null
  }

  function hasDiagnosticMeasureHighlight(): boolean {
    return diagnostic.value !== null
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
    if (box.width <= 0 || box.height <= 0) return false

    cancelMeasureEdit()
    clearDiagnosticMeasureHighlight()
    // 诊断可能落在没有编辑热区的错误小节，保留独立的非交互定位锚点。
    const anchor = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
    anchor.setAttribute('fill', 'none')
    anchor.setAttribute('pointer-events', 'none')
    anchor.setAttribute('aria-hidden', 'true')
    anchor.setAttribute('data-diagnostic-anchor', measureKey(box))
    setMeasureZoneGeometry(anchor, box)
    content.appendChild(anchor)
    diagnostic.value = { box, severity, anchor, sequence: ++sequence }
    diagnosticMeasureTimer = setTimeout(clearDiagnosticMeasureHighlight, 3000)
    keepTargetVisible(anchor, true)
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

  return {
    clearDiagnosticMeasureHighlight, hasDiagnosticMeasureHighlight,
    highlightDiagnosticMeasure, firstVisibleMeasure, revealMeasure,
  }
}
