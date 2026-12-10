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

export function legacyMeasureGeometry(svg: SVGSVGElement, key: string) {
  const group = findMeasureGroup(svg, key)
  if (!group) return undefined
  const { x, y, width, height } = group.getBBox()

  // Slurs and ties can reach into the previous measure. Use the layout span
  // recorded on the note anchors to keep the editable area in its own measure.
  const anchor = group.querySelector(':scope > [data-note-token][data-content-start][data-content-end]')
  const start = Number(anchor?.getAttribute('data-content-start'))
  const end = Number(anchor?.getAttribute('data-content-end'))
  if (!Number.isFinite(start) || !Number.isFinite(end) || start >= end) {
    return { x, y, width, height }
  }
  return { x: start, y, width: end - start, height }
}
