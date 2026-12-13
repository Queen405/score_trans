import type { RenderPageMeasureBox } from '../models/types'

export function setMeasureZoneGeometry(rect: SVGGraphicsElement, geometry: RenderPageMeasureBox): void {
  for (const [name, value] of Object.entries({
    x: geometry.x - 2, y: geometry.y - 2, width: geometry.width + 4, height: geometry.height + 4,
  })) {
    if (rect.getAttribute(name) !== String(value)) rect.setAttribute(name, String(value))
  }
}

export function findMeasureGroup(svg: SVGSVGElement, key: string): SVGGElement | undefined {
  const groups = svg.querySelectorAll<SVGGElement>('.publication-content > g[data-measure-key]')
  return Array.from(groups).find((group) => group.getAttribute('data-measure-key') === key)
}

export function measureNoteBaseline(groups: readonly SVGGElement[], coordinateSpace: SVGGElement): number | undefined {
  const matrix = coordinateSpace.getScreenCTM()
  if (!matrix) return undefined
  const toLocal = matrix.inverse()
  let baseline = Infinity
  for (const group of groups) {
    const events = group.querySelectorAll(':scope > g[data-note-token]')
    for (const event of events) {
      let eventBaseline = -Infinity
      for (const note of event.querySelectorAll<SVGGElement>(':scope > g.note')) {
        const noteMatrix = note.getScreenCTM()
        if (!noteMatrix) continue
        eventBaseline = Math.max(eventBaseline, toLocal.multiply(noteMatrix).f)
      }
      // The lowest chord digit sits on the event baseline. The uppermost
      // event baseline in this part belongs to its primary voice.
      if (Number.isFinite(eventBaseline)) baseline = Math.min(baseline, eventBaseline)
    }
  }
  return Number.isFinite(baseline) ? baseline : undefined
}
