export function findMeasureGroup(svg: SVGSVGElement, key: string): SVGGElement | undefined {
  const groups = svg.querySelectorAll<SVGGElement>('.publication-content > g[data-measure-key]')
  return Array.from(groups).find((group) => group.getAttribute('data-measure-key') === key)
}
