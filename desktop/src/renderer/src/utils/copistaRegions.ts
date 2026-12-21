import type { SourceMap, SourceElement } from '../composables/useSourceMarkers'
import type { SourceMeasureBox } from './reviewImages'

type Bounds = NonNullable<SourceElement['bounds']>
type Staff = { system: number; part: string; x: number; y: number }

function median(values: number[]) {
  return values.sort((a, b) => a - b)[Math.floor(values.length / 2)]!
}

function locateRow(staves: Staff[], part: string, notes: Bounds[]) {
  const y = median(notes.map(b => b.y + b.height / 2))
  const matching = staves.filter(s => s.part === part)
  const nearest = matching.sort((a, b) => Math.abs(a.y - y) - Math.abs(b.y - y))[0]
  return matching.filter(s => s.system === nearest?.system)
}

function limits(row: Staff[], lines: Bounds[], notes: Bounds[], unit: number) {
  const centers = notes.map(b => b.x + b.width / 2)
  const first = Math.min(...centers)
  const last = Math.max(...centers)
  const candidates = lines.filter(b => b.height >= unit * 3 && row.some(s =>
    s.y >= b.y && s.y <= b.y + b.height))
  const before = candidates.filter(b => b.x + b.width / 2 < first)
  const after = candidates.filter(b => b.x + b.width / 2 > last)
  const left = before.length ? Math.max(...before.map(b => b.x)) : Math.min(...row.map(s => s.x)) - unit / 2
  const right = Math.min(...after.map(b => b.x + b.width))
  return { left, right }
}

function fitRow(box: SourceMeasureBox, row: Staff[], marks: Bounds[], unit: number) {
  const top = Math.min(...row.map(s => s.y))
  const bottom = Math.max(...row.map(s => s.y))
  let y = top - 3.5 * unit
  let end = Math.max(bottom + 3.5 * unit, box.y + box.height)
  for (const b of marks) {
    const x = b.x + b.width / 2
    const mid = b.y + b.height / 2
    if (x < box.x || x > box.x + box.width || mid < top - 5 * unit || mid > bottom + 5 * unit) continue
    y = Math.min(y, b.y - unit * 0.6)
    end = Math.max(end, b.y + b.height + unit * 0.6)
  }
  box.y = Math.floor(Math.min(y, box.y))
  box.height = Math.ceil(end) - box.y
}

// Copista stores staff origins in thousandths of the page, detections in image pixels.
export function fitCopistaBoxes(map: SourceMap, boxes: SourceMeasureBox[]) {
  const sheet = map.sheets[0]
  if (!sheet || !map.positions?.length) return boxes
  const staves = map.positions.map(([system, part, x, y]) =>
    ({ system, part, x: x * sheet.width / 1000, y: y * sheet.height / 1000 }))
  const inspections = sheet.inspections ?? []
  const lines = inspections.flatMap(e => e.shape?.startsWith('barLine') && e.bounds ? [e.bounds] : [])
  if (!lines.length) return boxes
  const unit = median(lines.map(b => b.height)) / 4
  const marks = inspections.flatMap(e => e.bounds && !e.shape?.startsWith('barLine') ? [e.bounds] : [])
  const elements = new Map(sheet.elements.map(e => [e.source_id, e]))
  for (const box of boxes) {
    const notes = box.sourceIds.flatMap(id => {
      const e = elements.get(id)
      return e?.bounds && /HEAD|REST|WHOLE_NOTE/.test(e.shape ?? '') ? [e.bounds] : []
    })
    if (!notes.length) continue
    const row = locateRow(staves, box.partId, notes)
    if (!row.length) continue
    const { left, right: detected } = limits(row, lines, notes, unit)
    const right = Number.isFinite(detected) ? detected : box.x + box.width
    if (right <= left) continue
    box.x = Math.max(0, Math.floor(left))
    box.width = Math.min(sheet.width, Math.ceil(right)) - box.x
    fitRow(box, row, marks, unit)
  }
  return boxes
}
