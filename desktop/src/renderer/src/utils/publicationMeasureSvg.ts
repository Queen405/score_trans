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

/** 自动模式的多个声线可能共用一个热区，按可见数字与点击位置的距离定位。 */
export function clickedVoice(svg: SVGSVGElement, key: string, y: number): number | undefined {
  const overlay = svg.querySelector(`.measure-inline-preview[data-preview-measure-key="${key}"]`)
  const group = overlay ?? findMeasureGroup(svg, key)
  if (!group) return
  const distances = new Map<number, number>()
  for (const note of group.querySelectorAll('[data-voice] > .note')) {
    const voice = Number(note.parentElement?.getAttribute('data-voice'))
    if (!Number.isInteger(voice) || voice < 1) continue
    const rect = note.getBoundingClientRect()
    const distance = Math.abs(y - rect.top - rect.height / 2)
    distances.set(voice, Math.min(distance, distances.get(voice) ?? Infinity))
  }
  if (distances.size > 1) return [...distances].sort((a, b) => a[1] - b[1])[0]![0] - 1
  return undefined
}
