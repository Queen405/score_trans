import { ref } from 'vue'
import { useZoomPan } from './useZoomPan'
import {
  nearestSourceHitCandidate,
  scopedPublicationNoteSourceId,
  transformSourceHitBox,
  type SourceHitBox,
} from '../utils/sourceAnchorSelection'
import type { Ref } from 'vue'

interface PublicationLinksOptions {
  svgRoot: () => SVGSVGElement | null
  zp: ReturnType<typeof useZoomPan>
  eventToImagePoint: (event: MouseEvent) => { x: number; y: number } | null
  props: { sourceInteractionsEnabled: boolean; editableOcr: boolean }
  emit: (event: 'locate-source', id: string | null) => void
  editingId: Ref<string>
  selectedId: Ref<string>
  removeBlock: (id: string) => void
}

/** 把鼠标位置统一换到谱面坐标。放大命中范围只方便点选，定位对象以所点图形的来源 ID 为准。 */
export function usePublicationLinks({ svgRoot, zp, eventToImagePoint, props, emit, editingId, selectedId, removeBlock }: PublicationLinksOptions) {
  const sourceLinkHover = ref(false)
  const noteGlyphBBoxCache = new WeakMap<SVGGraphicsElement, SourceHitBox>()
  let lastScorePointer: MouseEvent | null = null

  function noteSourceId(target: SVGGraphicsElement | null): string | null {
    if (!target?.classList.contains('source-anchor')) return null
    const note = target.getAttribute('data-source-role-note')?.match(/\S+/)
    const rest = target.getAttribute('data-source-role-rest')?.match(/\S+/)
    return note?.[0] ?? rest?.[0] ?? null
  }

  interface ScoreSourceHit {
    id: string | null
    box: SourceHitBox
  }

  function glyphHit(glyph: SVGGraphicsElement, svg: SVGSVGElement): ScoreSourceHit | null {
    const target = glyph.closest<SVGGraphicsElement>('.source-anchor')
    const parentId = noteSourceId(target)
    const source = sourceIdsOf(glyph)[0]
    const box = targetBBox(glyph, svg)
    if (!box) return null
    // A mark may inherit the page prefix, never the note's identity.
    const scope = parentId ?? target?.getAttribute('data-source-id') ?? null
    const id = source ? scopedPublicationNoteSourceId(source, scope) : null
    return { id, box }
  }

  function spanHit(stack: Element[], svg: SVGSVGElement): ScoreSourceHit | null {
    for (const element of stack) {
      if (!svg.contains(element) || element.matches('text[opacity="0"]')) continue
      const span = element.closest<SVGGraphicsElement>(
        '[data-source-role="tie"],[data-source-role="slur"],[data-source-role="wedge"],' +
        '[data-source-role="octave-shift"],[data-source-role="slide"],[data-source-role="trill"]',
      )
      if (span) return glyphHit(span, svg)
    }
    return null
  }

  function scoreTargetAtPoint(event: MouseEvent): ScoreSourceHit | null {
    const svg = svgRoot()
    const point = eventToImagePoint(event)
    if (!svg || !point) return null
    const padding = 5 / Math.max(0.01, zp.scale.value)
    const selector = [
      '.source-anchor [data-source-role="note"]', '.performance-mark',
      '.dynamic', '.accidental', '.rhythm-dot', '.octave-dot', '.note',
      '[data-source-role="rest"]', '[data-source-role="tuplet"]',
    ].join(',')
    const candidates = Array.from(svg.querySelectorAll<SVGGraphicsElement>(selector))
      .flatMap((glyph) => {
        const hit = glyphHit(glyph, svg)
        return hit ? [{ value: hit, box: hit.box }] : []
      })
    // Long arcs have large empty bounding boxes. Only their ink is a target.
    const stack = document.elementsFromPoint(event.clientX, event.clientY)
    const span = spanHit(stack, svg)
    if (span) return span
    const exact = nearestSourceHitCandidate(candidates, point, 0)
    if (exact) return exact.value
    const duration = stack.find((el) => svg.contains(el) && el.matches('.extension-line,.duration-line'))
    const owner = duration?.closest('.source-anchor')
    if (owner) {
      const glyph = owner.querySelector<SVGGraphicsElement>('[data-source-role="note"]')
      if (glyph) return glyphHit(glyph, svg)
    }
    // Thin strokes can fall between integer mouse coordinates at fractional zoom.
    for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]] as const) {
      const nearby = spanHit(document.elementsFromPoint(event.clientX + dx, event.clientY + dy), svg)
      if (nearby) return nearby
    }
    return nearestSourceHitCandidate(candidates, point, padding)?.value ?? null
  }

  function handleScoreClick(event: MouseEvent): void {
    if (!props.sourceInteractionsEnabled || event.button !== 0) return
    if (!(event.ctrlKey || event.metaKey)) return
    event.preventDefault()
    event.stopPropagation()
    const hit = scoreTargetAtPoint(event)
    updateSourceLinkHover(event, true, hit)
    emit('locate-source', hit?.id ?? null)
  }

  function updateSourceLinkHover(event: MouseEvent, forceEnabled = false, resolved?: ScoreSourceHit | null): void {
    if (!props.sourceInteractionsEnabled) {
      clearSourceLinkHover()
      return
    }
    const enabled = forceEnabled || event.ctrlKey || event.metaKey
    const hit = resolved === undefined && enabled ? scoreTargetAtPoint(event) : resolved
    sourceLinkHover.value = Boolean(hit?.id)
    const svg = svgRoot()
    svg?.querySelectorAll('.source-link-hover-overlay').forEach((node) => node.remove())
    if (!sourceLinkHover.value || !svg || !hit) return
    const box = hit.box
    const pad = 1.5
    const frame = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
    frame.setAttribute('class', 'source-link-hover-overlay')
    frame.setAttribute('x', String(box.x - pad))
    frame.setAttribute('y', String(box.y - pad))
    frame.setAttribute('width', String(box.width + pad * 2))
    frame.setAttribute('height', String(box.height + pad * 2))
    svg.appendChild(frame)
  }

  function handleScoreMouseMove(event: MouseEvent): void {
    if (event.buttons & 4) {
      return resetScorePointer()
    }
    lastScorePointer = event
    updateSourceLinkHover(event)
  }

  function clearSourceLinkHover(): void {
    sourceLinkHover.value = false
    svgRoot()?.querySelectorAll('.source-link-hover-overlay').forEach((node) => node.remove())
  }

  function onKeyUp(event: KeyboardEvent): void {
    if (event.key === 'Control' || event.key === 'Meta') clearSourceLinkHover()
  }

  function onKeyDown(event: KeyboardEvent): void {
    if ((event.ctrlKey || event.metaKey) && lastScorePointer) {
      updateSourceLinkHover(lastScorePointer, true)
    }
    if (!props.editableOcr || editingId.value || !selectedId.value) return
    if (event.key !== 'Delete' && event.key !== 'Backspace') return
    event.preventDefault()
    removeBlock(selectedId.value)
  }

  function sourceIdsOf(element: SVGGraphicsElement): string[] {
    return (element.getAttribute('data-source-ids') ?? '').split(/\s+/).filter(Boolean)
  }

  function rootCoordinateBBox(
    target: SVGGraphicsElement,
    coordinateSpace: SVGGraphicsElement,
  ): SourceHitBox | null {
    try {
      return coordinateBBox(target.getBBox(), target, coordinateSpace)
    } catch {
      return null
    }
  }

  function coordinateBBox(
    box: SourceHitBox,
    coordinateElement: SVGGraphicsElement | SVGSVGElement,
    coordinateSpace: SVGGraphicsElement,
  ): SourceHitBox | null {
    try {
      const targetMatrix = coordinateElement.getScreenCTM()
      const spaceMatrix = coordinateSpace.getScreenCTM()
      if (!targetMatrix || !spaceMatrix) return null
      return transformSourceHitBox(box, spaceMatrix.inverse().multiply(targetMatrix))
    } catch {
      return null
    }
  }

  function targetBBox(
    target: SVGGraphicsElement,
    svg: SVGSVGElement,
  ): { x: number; y: number; width: number; height: number } | null {
    if (target.matches('.note,.dynamic,.accidental')) {
      const cached = noteGlyphBBoxCache.get(target)
      if (cached) return cached
      // The SVG serializer already scales data-bbox into page coordinates. Use
      // the visible glyph paths themselves so nested page/glyph transforms and
      // font-metric rounding cannot move the hit area to another staff.
      const boxes = Array.from(target.querySelectorAll<SVGGraphicsElement>('path'))
        .map((path) => rootCoordinateBBox(path, svg))
        .filter((box): box is SourceHitBox => box !== null)
      if (boxes.length) {
        const left = Math.min(...boxes.map((box) => box.x))
        const top = Math.min(...boxes.map((box) => box.y))
        const right = Math.max(...boxes.map((box) => box.x + box.width))
        const bottom = Math.max(...boxes.map((box) => box.y + box.height))
        const box = { x: left, y: top, width: right - left, height: bottom - top }
        noteGlyphBBoxCache.set(target, box)
        return box
      }
    }
    if (target.matches('.performance-mark,.rhythm-dot,.octave-dot')) return rootCoordinateBBox(target, svg)
    const raw = target.getAttribute('data-bbox')
    if (raw) {
      const parts = raw.split(/\s+/).map(Number)
      if (parts.length === 4 && parts.every((value) => Number.isFinite(value))) {
        const box = { x: parts[0]!, y: parts[1]!, width: parts[2]!, height: parts[3]! }
        return box
      }
    }
    return rootCoordinateBBox(target, svg)
  }
  function resetScorePointer(): void {
    lastScorePointer = null
    if (sourceLinkHover.value) clearSourceLinkHover()
  }

  return {
    sourceLinkHover, resetScorePointer, handleScoreClick, handleScoreMouseMove,
    clearSourceLinkHover, onKeyUp, onKeyDown, sourceIdsOf, rootCoordinateBBox, targetBBox,
  }
}
