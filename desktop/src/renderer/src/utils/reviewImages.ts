import type { MeasureRegion } from '../models/types'
import type { SourceElement } from '../composables/useSourceMarkers'
import type { SourceNoteAnchor } from './sourceAnchorSelection'

export interface SourceMeasureBox {
  key: string
  partId: string
  measureNumber: string
  sourceIds: string[]
  x: number
  y: number
  width: number
  height: number
}

// Use note centres to identify the physical stack. Slurs may be linked to another system.
function regionVotes(elements: SourceElement[], regions: MeasureRegion[]) {
  const votes = new Map<string, Map<MeasureRegion, number>>()
  for (const { bounds, measure, shape } of elements) {
    if (!bounds || !measure || !regions.length) continue
    const x = bounds.x + bounds.width / 2
    const y = bounds.y + bounds.height / 2
    const region = regions.find(r => x >= r.x && x < r.x + r.width && y >= r.y && y < r.y + r.height)
    if (!region) continue
    const key = `${measure.part_id}:${measure.number}`
    const counts = votes.get(key) ?? new Map<MeasureRegion, number>()
    const weight = /HEAD|REST/.test(shape ?? '') ? 10 : 1
    counts.set(region, (counts.get(region) ?? 0) + weight)
    votes.set(key, counts)
  }
  return votes
}

function groupMeasures(elements: SourceElement[]) {
  const grouped = new Map<string, SourceMeasureBox>()
  for (const element of elements) {
    const measure = element.measure
    const bounds = element.bounds
    const number = measure?.number
    if (!measure || !bounds || !number) continue
    const key = `${measure.part_id}:${number}`
    const current = grouped.get(key)
    if (!current) {
      grouped.set(key, {
        key,
        partId: measure.part_id,
        measureNumber: number,
        sourceIds: [element.source_id],
        x: bounds.x,
        y: bounds.y,
        width: bounds.width,
        height: bounds.height,
      })
      continue
    }
    current.sourceIds.push(element.source_id)
    const right = Math.max(current.x + current.width, bounds.x + bounds.width)
    const bottom = Math.max(current.y + current.height, bounds.y + bounds.height)
    current.x = Math.min(current.x, bounds.x)
    current.y = Math.min(current.y, bounds.y)
    current.width = right - current.x
    current.height = bottom - current.y
  }
  return grouped
}

export function measureBoxes(elements: SourceElement[], regions: MeasureRegion[] = []): SourceMeasureBox[] {
  const votes = regionVotes(elements, regions)
  const grouped = groupMeasures(elements)
  for (const box of grouped.values()) {
    const choices = votes.get(box.key)
    const candidates = [...(choices?.keys() ?? [])]
    const region = candidates.find(r => r.part_id === box.partId && r.number === box.measureNumber)
      ?? candidates.sort((a, b) => (choices?.get(b) ?? 0) - (choices?.get(a) ?? 0))[0]
    if (region) {
      const { x, y, width, height } = region
      Object.assign(box, { x, y, width, height })
    } else {
      box.x -= 8
      box.y -= 18
      box.width += 16
      box.height += 26
    }
  }
  return [...grouped.values()].sort((a, b) => a.measureNumber.localeCompare(b.measureNumber, 'en', { numeric: true }))
}

export function noteOffsets(box: SourceMeasureBox, anchors: SourceNoteAnchor[], page: number): number[] {
  const ids = new Set(box.sourceIds.map(id => `p${page}|${id}`))
  return anchors.filter(a => a.valid !== false && (a.role === 'note' || a.role === 'rest') && ids.has(a.source_id))
    .map(a => a.start_utf16)
}

async function decode(url: string): Promise<HTMLImageElement> {
  const image = new Image()
  image.src = url
  await image.decode()
  return image
}

interface Sheet { width: number; height: number; elements: SourceElement[] }
type Bounds = NonNullable<SourceElement['bounds']>

export function reviewCrop(box: SourceMeasureBox, sheet: Sheet, notes: Bounds[]) {
  const heights = notes.map(n => n.height).sort((a, b) => a - b)
  const unit = heights[Math.floor(heights.length / 2)] ?? 14
  const x = Math.max(0, box.x - unit * 0.4)
  const y = Math.max(0, box.y - unit * 4)
  const width = Math.min(sheet.width, box.x + box.width + unit * 0.4) - x
  const height = Math.min(sheet.height, box.y + box.height + unit * 4) - y
  if (width <= 0 || height <= 0) throw new Error('Invalid image')
  const heads = notes.map(n => ({
    x: n.x + n.width / 2 - x, y: n.y + n.height / 2 - y, height: n.height,
  })).filter(h => h.x >= 0 && h.x < width && h.y >= 0 && h.y < height)
  return { x, y, width, height, heads }
}

export async function prepareCrops(sheet: Sheet, source: string) {
  const scan = await decode(source)
  const elements = new Map(sheet.elements.map(e => [e.source_id, e]))
  return (box: SourceMeasureBox) => {
    const notes = box.sourceIds.flatMap(id => {
      const e = elements.get(id)
      return e?.bounds && e.bounds.height > 0 && /HEAD|WHOLE_NOTE/.test(e.shape ?? '') ? [e.bounds] : []
    })
    return cropMeasure(reviewCrop(box, sheet, notes), sheet, scan)
  }
}

function cropMeasure(rect: ReturnType<typeof reviewCrop>, sheet: Sheet, scan: HTMLImageElement) {
  const { x, y, width, height } = rect
  const sx = scan.naturalWidth / sheet.width
  const sy = scan.naturalHeight / sheet.height
  const canvas = document.createElement('canvas')
  canvas.width = Math.ceil(width * sx)
  canvas.height = Math.ceil(height * sy)
  const ctx = canvas.getContext('2d')
  if (!ctx || !canvas.width || !canvas.height) throw new Error('Invalid image')
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(scan, x * sx, y * sy, width * sx, height * sy, 0, 0, canvas.width, canvas.height)
  const heads = rect.heads.map(h => ({
    x: h.x * canvas.width / width, y: h.y * canvas.height / height, height: h.height * canvas.height / height,
  }))
  return { original_png: canvas.toDataURL('image/png'), heads }
}

export type ReviewCapture = { boxes: SourceMeasureBox[]; crops: () => ReturnType<typeof prepareCrops> }
