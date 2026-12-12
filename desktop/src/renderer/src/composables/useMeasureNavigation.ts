import { nextTick } from 'vue'
import { useZoomPan } from './useZoomPan'
import { findMeasureGroup } from '../utils/publicationMeasureSvg'
import type { RenderPageMeasureBox } from '../models/types'
import { LatestAsyncGate } from '../utils/latestAsyncGate'
import { type SourceHitBox } from '../utils/sourceAnchorSelection'
import { useMeasureEditor } from './useMeasureEditor'
import type { Ref } from 'vue'

interface MeasureNavigationOptions {
  svgRoot: () => SVGSVGElement | null
  zp: ReturnType<typeof useZoomPan>
  rootCoordinateBBox: (target: SVGGraphicsElement, space: SVGGraphicsElement) => SourceHitBox | null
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
  svgRoot, zp, rootCoordinateBBox, svgLoadGate, mountedSvgFileId, hasPendingMeasureEdit,
  cancelMeasureEdit, measureKey, keepTargetVisible, containerRef, props,
}: MeasureNavigationOptions) {
  let diagnosticMeasureFrame: SVGGElement | null = null
  let diagnosticMeasureTimer: ReturnType<typeof setTimeout> | null = null

  function clearDiagnosticMeasureHighlight(): void {
    if (diagnosticMeasureTimer !== null) clearTimeout(diagnosticMeasureTimer)
    diagnosticMeasureTimer = null
    diagnosticMeasureFrame?.remove()
    diagnosticMeasureFrame = null
  }

  function hasDiagnosticMeasureHighlight(): boolean {
    return diagnosticMeasureFrame !== null
  }

  function diagnosticMeasureFrameBounds(content: SVGGElement, key: string, slot: SourceHitBox) {
    const groups = content.querySelectorAll<SVGGElement>(
      `:scope > g[data-measure-key="${key}"], :scope > g[data-preview-measure-key="${key}"]`,
    )
    const ink = Array.from(groups)
      .filter(group => group.getAttribute('opacity') !== '0')
      .flatMap(group => Array.from(group.querySelectorAll<SVGGraphicsElement>(
        '[data-note-token], .duration-line, .extension-line',
      )))
      .map(node => rootCoordinateBBox(node, content))
      .filter((bounds): bounds is SourceHitBox => !!bounds && bounds.height >= 0)
    const scale = Math.abs(content.getScreenCTM()?.a ?? 0) || zp.scale.value
    const unit = 1 / scale
    const insetX = Math.min(2 * unit, slot.width / 4)
    // The editable slot extends above the score ink for hit testing. Keep the
    // flash around the notes and rhythm marks so it stays on the affected voice.
    const top = Math.max(slot.y, Math.min(...ink.map(bounds => bounds.y)) - 3 * unit)
    const bottom = Math.min(slot.y + slot.height, Math.max(...ink.map(bounds => bounds.y + bounds.height)) + 3 * unit)
    const y = top < bottom ? top : slot.y
    const height = top < bottom ? bottom - top : slot.height
    return { x: slot.x + insetX, y, width: slot.width - 2 * insetX, height }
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
    const geometry = box
    if (!geometry || geometry.width <= 0 || geometry.height <= 0) return false

    cancelMeasureEdit()
    clearDiagnosticMeasureHighlight()
    const key = measureKey(box)
    const bounds = diagnosticMeasureFrameBounds(content, key, geometry)
    const namespace = 'http://www.w3.org/2000/svg'
    const frame = document.createElementNS(namespace, 'g')
    frame.setAttribute('class', `measure-diagnostic-highlight ${severity}`)
    frame.setAttribute('data-diagnostic-measure-key', key)
    frame.setAttribute('aria-hidden', 'true')
    const fill = document.createElementNS(namespace, 'rect')
    fill.setAttribute('class', 'measure-diagnostic-fill')
    fill.setAttribute('x', String(bounds.x))
    fill.setAttribute('y', String(bounds.y))
    fill.setAttribute('width', String(bounds.width))
    fill.setAttribute('height', String(bounds.height))
    const accent = document.createElementNS(namespace, 'line')
    accent.setAttribute('class', 'measure-diagnostic-accent')
    accent.setAttribute('x1', String(bounds.x))
    accent.setAttribute('x2', String(bounds.x))
    accent.setAttribute('y1', String(bounds.y))
    accent.setAttribute('y2', String(bounds.y + bounds.height))
    frame.append(fill, accent)
    const paper = content.querySelector(':scope > .page-background')
    if (paper) paper.after(frame)
    else content.prepend(frame)
    diagnosticMeasureFrame = frame
    diagnosticMeasureTimer = setTimeout(clearDiagnosticMeasureHighlight, 3000)
    keepTargetVisible(frame, true)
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
