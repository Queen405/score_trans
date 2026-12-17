import type { AiMeasureReviewResponse } from '../models/types'
import { decideLine, pendingMeasures, reviewItem, suggestions, type ReviewRun, type Suggestion } from './measureReview'

export interface ReviewTarget {
  key: string
  offsets: number[]
  originalOffsets: number[]
  taskId?: string
  running?: boolean
}

export interface ReviewDocument {
  text: string
  pending: ReviewTarget[]
  diff: ReviewRun
}

function bounds(text: string, at: number) {
  const start = Math.max(text.lastIndexOf('|', at - 1), text.lastIndexOf('\n', at - 1)) + 1
  const end = text.slice(at).search(/[|\n]/)
  return { start, end: end < 0 ? text.length : at + end }
}

// Each note stays in its original bar. Positions are UTF-16, including non-BMP lyrics.
function shiftTargets(doc: ReviewDocument, start: number, delta: number) {
  for (const target of doc.pending) {
    target.offsets = target.offsets.map(at => at > start ? at + delta : at)
  }
}

function validRange(text: string, start: number, end: number, value: string) {
  return start >= 0 && end >= start && end <= text.length && !/[|\r\n]/.test(value + text.slice(start, end))
}

export function editUnlocked(doc: ReviewDocument, start: number, end: number, value: string): boolean {
  const { text } = doc
  if (!validRange(text, start, end, value)) return false
  const bar = bounds(text, start)
  const body = text.slice(bar.start, start) + value + text.slice(end, bar.end)
  if (!body.trim() || /^\s*(?:@|\/\/)/.test(body) || /^\s*(?:@|\/\/)/.test(text.slice(bar.start, bar.end))) return false
  const locked = [...doc.pending.flatMap(target => target.offsets), ...doc.diff.items.map(item => item.start)]
  if (locked.some(at => at >= bar.start && at <= bar.end)) return false
  const delta = value.length - (end - start)
  shiftTargets(doc, start, delta)
  for (const item of doc.diff.items) if (item.start > start) item.start += delta
  doc.text = text.slice(0, start) + value + text.slice(end)
  return true
}

export function receiveReview(doc: ReviewDocument, target: ReviewTarget, rows: AiMeasureReviewResponse[]) {
  const items = [...doc.diff.items]
  for (const row of rows) {
    const n = target.originalOffsets.findIndex(at => at >= row.start && at < row.start + row.original_text.length)
    if (n < 0 || (row.status === 'clean' && row.original_text !== row.result)) return false
    const start = row.start + target.offsets[n] - target.originalOffsets[n]
    if (start < 0 || !doc.text.startsWith(row.original_text, start)) return false
    if (row.original_text === row.result) continue
    const item = reviewItem({ ...row, start })
    if (item.changes.length) items.push(item)
  }
  if (!suggestions({ items }, doc.text)) return false
  doc.diff = { items }
  doc.pending = doc.pending.filter(item => item.key !== target.key)
  return true
}

export function resolveReview(doc: ReviewDocument, line: Suggestion[], accept: boolean) {
  const next = decideLine(doc.diff, doc.text, line, accept)
  if (accept) {
    for (const { offset, change } of [...line].reverse()) {
      shiftTargets(doc, offset, change.after.length - change.before.length)
    }
  }
  doc.diff = { items: pendingMeasures(doc.diff).map(reviewItem) }
  doc.text = next
}
