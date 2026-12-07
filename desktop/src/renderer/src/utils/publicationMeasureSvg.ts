export function findMeasureGroup(svg: SVGSVGElement, key: string): SVGGElement | undefined {
  const groups = svg.querySelectorAll<SVGGElement>('.publication-content > g[data-measure-key]')
  return Array.from(groups).find((group) => group.getAttribute('data-measure-key') === key)
}

export function isLocalMeasureUpdate(
  before: SVGSVGElement,
  after: SVGSVGElement,
  key: string,
): boolean {
  // Compare the canonical SVGs rather than the mounted SVG, which also
  // contains playback highlights, hover overlays and clickable regions.
  const leftContent = before.querySelector('.publication-content')
  const rightContent = after.querySelector('.publication-content')
  if (!leftContent || !rightContent || !findMeasureGroup(after, key)) return false
  if (leftContent.children.length !== rightContent.children.length) return false

  const shell = (svg: SVGSVGElement): Node => {
    const clone = svg.cloneNode(false) as SVGSVGElement
    clone.removeAttribute('data-layout-drawing')
    for (const child of Array.from(svg.children)) {
      clone.append(child.cloneNode(!child.classList.contains('publication-content')))
    }
    return clone
  }
  if (!shell(before).isEqualNode(shell(after))) return false

  return Array.from(leftContent.children).every((child, index) => {
    const next = rightContent.children[index]!
    return child.getAttribute('data-measure-key') === key
      ? next.getAttribute('data-measure-key') === key
      : child.isEqualNode(next)
  })
}
