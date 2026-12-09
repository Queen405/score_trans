function findMeasureGroup(svg: SVGSVGElement, key: string): SVGGElement | undefined {
  const groups = svg.querySelectorAll<SVGGElement>('.publication-content > g[data-measure-key]')
  return Array.from(groups).find((group) => group.getAttribute('data-measure-key') === key)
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
