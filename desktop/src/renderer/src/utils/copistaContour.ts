/** Copista 用互不重叠的水平矩形保存墨迹。相邻矩形共享的边只用于填充。 */
type Lines = Map<number, Set<number>>

function toggle(lines: Lines, axis: number, a: number, b: number) {
  const ends = lines.get(axis) ?? new Set<number>()
  for (const point of [a, b]) {
    if (!ends.delete(point)) ends.add(point)
  }
  lines.set(axis, ends)
}

function segments(lines: Lines, vertical: boolean): string {
  let path = ''
  for (const [axis, ends] of lines) {
    const points = [...ends].sort((a, b) => a - b)
    for (let i = 0; i < points.length; i += 2) {
      path += vertical
        ? 'M' + axis + ' ' + points[i] + 'V' + points[i + 1]
        : 'M' + points[i] + ' ' + axis + 'H' + points[i + 1]
    }
  }
  return path
}

export function inkContour(path: string): string {
  const horizontal: Lines = new Map()
  const vertical: Lines = new Map()
  const rect = /M(\d+) (\d+)h(\d+)v(\d+)h-\3Z/gy
  let offset = 0
  for (const match of path.matchAll(rect)) {
    const [x, y, width, height] = match.slice(1).map(Number)
    toggle(horizontal, y, x, x + width)
    toggle(horizontal, y + height, x, x + width)
    toggle(vertical, x, y, y + height)
    toggle(vertical, x + width, y, y + height)
    offset += match[0].length
  }
  if (offset !== path.length) return path
  return segments(horizontal, false) + segments(vertical, true)
}

export function overlayRuns(image: ImageData, left: number, top: number): string {
  const { width, height, data } = image
  let runs = ''
  for (let y = 0; y < height; y++) {
    let start = -1
    for (let x = 0; x <= width; x++) {
      const i = (y * width + x) * 4
      const green = x < width && data[i + 3] > 0 && data[i + 1] > data[i + 2] && data[i + 1] > data[i]
      if (green && start < 0) start = x
      if (!green && start >= 0) {
        const length = x - start
        runs += 'M' + (left + start) + ' ' + (top + y) + 'h' + length + 'v1h-' + length + 'Z'
        start = -1
      }
    }
  }
  return runs
}
