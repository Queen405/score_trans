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

/** 把鼠标位置统一换到谱面坐标。放大命中范围只方便点选，定位对象仍以原音符的来源 ID 为准。 */
export function usePublicationLinks({ svgRoot, zp, eventToImagePoint, props, emit, editingId, selectedId, removeBlock }: PublicationLinksOptions) {
  const sourceLinkHover = ref(false)
  const noteGlyphBBoxCache = new WeakMap<SVGGraphicsElement, SourceHitBox>()
  let lastScorePointer: MouseEvent | null = null

  function noteSourceId(target: SVGGraphicsElement | null): string | null {
    if (!target?.classList.contains('source-anchor')) return null
    const noteIds = (target.getAttribute('data-source-role-note') ?? '')
      .split(/\s+/)
      .filter(Boolean)
    const restIds = (target.getAttribute('data-source-role-rest') ?? '')
      .split(/\s+/)
      .filter(Boolean)
    return noteIds[0] ?? restIds[0] ?? null
  }

  interface ScoreSourceHit {
    target: SVGGraphicsElement
    noteGlyph: SVGGraphicsElement | null
    box: SourceHitBox
  }

  function scoreTargetAtPoint(event: MouseEvent): ScoreSourceHit | null {
    const svg = svgRoot()
    const point = eventToImagePoint(event)
    if (!svg || !point) return null

    // Use each digit's own visible ink box. Resolve this before trusting the DOM
    // event target: invisible accessibility text can overlap another chord tone.
    const padding = 5 / Math.max(0.01, zp.scale.value)
    const candidates = Array.from(
      svg.querySelectorAll<SVGGraphicsElement>('.source-anchor [data-source-role="note"]'),
    ).flatMap((noteGlyph) => {
      const target = noteGlyph.closest<SVGGraphicsElement>('.source-anchor')
      const box = targetBBox(noteGlyph, svg)
      return target && noteSourceId(target) && box
        ? [{ value: { target, noteGlyph, box }, box }]
        : []
    })
    const hit = nearestSourceHitCandidate(candidates, point, padding)?.value
    if (hit) return hit

    // Duration lines, octave dots, and accidentals retain their owning event as
    // a fallback even when they lie outside the digit's padded hit box.
    // Measure hot zones sit above the score, so the raw event target can be a
    // zone rather than a note; look through the stack for the real anchor.
    const eventTarget = event.target as { closest?: (selector: string) => SVGGraphicsElement | null }
    let direct = eventTarget.closest?.('.source-anchor') ?? null
    if (!direct) {
      const stack = document.elementsFromPoint(event.clientX, event.clientY)
      for (const element of stack) {
        const anchor = element.closest<SVGGraphicsElement>('.source-anchor') ?? null
        if (anchor && noteSourceId(anchor)) {
          direct = anchor
          break
        }
      }
    }
    if (direct && noteSourceId(direct)) {
      const directCandidates = Array.from(
        direct.querySelectorAll<SVGGraphicsElement>('[data-source-role="note"]'),
      ).flatMap((noteGlyph) => {
        const box = targetBBox(noteGlyph, svg)
        return box ? [{ value: { target: direct, noteGlyph, box }, box }] : []
      })
      return nearestSourceHitCandidate(
        directCandidates,
        point,
        Number.POSITIVE_INFINITY,
      )?.value ?? null
    }
    return null
  }

  function handleScoreClick(event: MouseEvent): void {
    if (!props.sourceInteractionsEnabled) return
    if (!(event.ctrlKey || event.metaKey)) return
    event.preventDefault()
    event.stopPropagation()
    const hit = scoreTargetAtPoint(event)
    updateSourceLinkHover(event)
    // The destination staff flashes after navigation; flashing the clicked
    // Jianpu glyph here made both sides pulse at the same time.

    // A chord has several note glyphs inside one event anchor. Prefer the
    // actually clicked pitch, but retain the event anchor's source-page scope.
    const noteGlyph = hit?.noteGlyph ?? null
    const glyphSourceId = (noteGlyph?.getAttribute('data-source-ids') ?? '')
      .split(/\s+/)
      .find(Boolean)
    const scopedGroupId = noteSourceId(hit?.target ?? null)
    emit('locate-source', scopedPublicationNoteSourceId(glyphSourceId, scopedGroupId))
  }

  function updateSourceLinkHover(event: MouseEvent, forceEnabled = false): void {
    if (!props.sourceInteractionsEnabled) {
      clearSourceLinkHover()
      return
    }
    const enabled = forceEnabled || event.ctrlKey || event.metaKey
    const hit = enabled ? scoreTargetAtPoint(event) : null
    sourceLinkHover.value = hit !== null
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
    if (target.getAttribute('data-source-role') === 'note') {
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
    clearSourceLinkHover()
  }

  return {
    sourceLinkHover, resetScorePointer, handleScoreClick, handleScoreMouseMove,
    clearSourceLinkHover, onKeyUp, onKeyDown, sourceIdsOf, rootCoordinateBBox, targetBBox,
  }
}
