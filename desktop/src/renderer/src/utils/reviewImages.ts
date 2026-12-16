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

// A decoded SVG image cannot load its nested blob URL. Embed the overlay before rasterizing.
async function decodeOverlay(url: string, blob?: Blob, corrected?: SVGSVGElement | null) {
  if (!corrected) return decode(url)
  const copy = corrected.cloneNode(true) as SVGSVGElement
  if (!blob) throw new Error('Missing overlay')
  const embedded = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
  copy.querySelector('image')?.setAttribute('href', embedded)
  copy.style.display = 'block'
  copy.style.setProperty('--success', getComputedStyle(corrected).getPropertyValue('--success'))
  const xml = new XMLSerializer().serializeToString(copy)
  const local = URL.createObjectURL(new Blob([xml], { type: 'image/svg+xml' }))
  try {
    return await decode(local)
  } finally {
    URL.revokeObjectURL(local)
  }
}

export async function prepareCrops(
  sheet: { width: number; height: number },
  { source, overlay, blob, corrected }: {
    source: string; overlay: string; blob?: Blob; corrected?: SVGSVGElement | null
  },
) {
  const [scan, marks] = await Promise.all([decode(source), decodeOverlay(overlay, blob, corrected)])
  return (box: SourceMeasureBox) => cropMeasure(box, sheet, scan, marks)
}

function cropMeasure(box: SourceMeasureBox, sheet: { width: number; height: number }, scan: HTMLImageElement, marks: HTMLImageElement) {
  const x = Math.max(0, box.x)
  const y = Math.max(0, box.y)
  const width = Math.min(sheet.width, box.x + box.width) - x
  const height = Math.min(sheet.height, box.y + box.height) - y
  const canvas = document.createElement('canvas')
  canvas.width = Math.ceil(width * scan.naturalWidth / sheet.width)
  canvas.height = Math.ceil(height * scan.naturalHeight / sheet.height)
  const ctx = canvas.getContext('2d')
  if (!ctx || !canvas.width || !canvas.height) throw new Error('Invalid image')
  function draw(image: HTMLImageElement): void {
    const sx = image.naturalWidth / sheet.width
    const sy = image.naturalHeight / sheet.height
    ctx!.drawImage(image, x * sx, y * sy, width * sx, height * sy, 0, 0, canvas.width, canvas.height)
  }
  draw(scan)
  const original_png = canvas.toDataURL('image/png')
  ctx.fillStyle = 'rgba(255,255,255,.6)'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  draw(marks)
  return { original_png, overlay_png: canvas.toDataURL('image/png') }
}

export type ReviewCapture = { boxes: SourceMeasureBox[]; crops: () => ReturnType<typeof prepareCrops> }
