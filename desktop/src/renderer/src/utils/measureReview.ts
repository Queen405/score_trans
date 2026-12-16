import type { AiMeasureReviewResponse } from '../models/types'
import { sequenceEdits } from './textDiff'

interface ReviewChange { start: number; before: string; after: string; accepted: boolean }
interface ReviewItem { original: string; start: number; result: string; changes: ReviewChange[] }
export interface ReviewRun { items: ReviewItem[] }

export interface Suggestion {
  item: ReviewItem
  change: ReviewChange
  offset: number
}

export function orderMeasures(keys: string[]): string[] {
  return [...new Set(keys)].sort((a, b) => (
    a.slice(a.lastIndexOf(':') + 1).localeCompare(b.slice(b.lastIndexOf(':') + 1), 'en', { numeric: true })
  ))
}

export function reviewItem(response: AiMeasureReviewResponse): ReviewItem {
  const { original_text: original, result, start } = response
  const base = original.match(/\s+|\S+/g) ?? []
  const target = result === '没问题' ? base : result.match(/\s+|\S+/g) ?? []
  const edits = sequenceEdits(base, target, 256) ?? [{ start: 0, end: base.length, replacement: target }]
  const changes = edits.map(edit => ({
    start: base.slice(0, edit.start).join('').length,
    before: base.slice(edit.start, edit.end).join(''),
    after: edit.replacement.join(''),
    accepted: false,
  }))
  return { original, start, result, changes }
}

function reconstruct(item: ReviewItem, all: boolean): string {
  let text = item.original
  for (const c of [...item.changes].reverse()) {
    if (all || c.accepted) text = text.slice(0, c.start) + c.after + text.slice(c.start + c.before.length)
  }
  return text
}

// All stored coordinates refer to the immutable document at the start of the run.
export function suggestions(run: ReviewRun, text: string): Suggestion[] | null {
  const pending: Suggestion[] = []
  let shift = 0
  let end = 0
  for (const item of [...run.items].sort((a, b) => a.start - b.start)) {
    const current = reconstruct(item, false)
    if (item.start < end || !text.startsWith(current, item.start + shift)) return null
    end = item.start + item.original.length
    for (const change of item.changes) {
      if (change.accepted) shift += change.after.length - change.before.length
      else pending.push({ item, change, offset: item.start + change.start + shift })
    }
  }
  return pending
}

export function decide(run: ReviewRun, text: string, entry: Suggestion, accept: boolean): string {
  const { change, item, offset } = entry
  if (!suggestions(run, text)?.some(s => s.change === change && s.offset === offset)) {
    throw new Error('Stale review')
  }
  if (accept) {
    change.accepted = true
    return text.slice(0, offset) + change.after + text.slice(offset + change.before.length)
  }
  item.changes = item.changes.filter(c => c !== change)
  item.result = reconstruct(item, true)
  if (!item.changes.length) run.items = run.items.filter(i => i !== item)
  return text
}

export function reviewLines(text: string, entries: Suggestion[]) {
  let offset = 0
  let index = 0
  return text.split('\n').map(original => {
    const start = offset
    offset += original.length + 1
    const changes: Suggestion[] = []
    while (index < entries.length && entries[index]!.offset < offset) changes.push(entries[index++]!)
    let proposed = original
    for (const entry of [...changes].reverse()) {
      const at = entry.offset - start
      proposed = proposed.slice(0, at) + entry.change.after + proposed.slice(at + entry.change.before.length)
    }
    return { original, proposed, changes, start }
  })
}

export function decideLine(run: ReviewRun, text: string, entries: Suggestion[], accept: boolean) {
  const pending = suggestions(run, text)
  if (!pending || entries.some(e => !pending.some(p => p.change === e.change && p.offset === e.offset))) {
    throw new Error('Stale review')
  }
  // Apply from the right so length changes cannot invalidate earlier offsets.
  for (const entry of [...entries].reverse()) text = decide(run, text, entry, accept)
  return text
}

// Offsets are UTF-16 positions in the live editor. Keep the original barlines outside the frame.
export function reviewSegments(line: string, start: number, targets: number[]) {
  const hits = targets.filter(offset => offset >= start && offset < start + line.length)
    .map(offset => offset - start).sort((a, b) => a - b)
  const segments: { text: string; active: boolean }[] = []
  let cursor = 0
  for (const at of hits) {
    if (at < cursor) continue
    const left = line.lastIndexOf('|', at) + 1
    const right = line.indexOf('|', at)
    const body = line.slice(left, right < 0 ? undefined : right)
    const content = body.replace(/^[:\s]+|[:\s]+$/g, '')
    const from = left + body.indexOf(content)
    if (!content || from < cursor) continue
    if (from > cursor) segments.push({ text: line.slice(cursor, from), active: false })
    segments.push({ text: content, active: true })
    cursor = from + content.length
  }
  if (cursor < line.length || !segments.length) segments.push({ text: line.slice(cursor), active: false })
  return segments
}

// Accepting a line can shift later measures. Persist only unresolved bodies at their new positions.
export function pendingMeasures(run: ReviewRun): AiMeasureReviewResponse[] {
  const pending: AiMeasureReviewResponse[] = []
  let shift = 0
  for (const item of [...run.items].sort((a, b) => a.start - b.start)) {
    const original = reconstruct(item, false)
    const result = reconstruct(item, true)
    if (result !== original) pending.push({ start: item.start + shift, original_text: original, result })
    shift += original.length - item.original.length
  }
  return pending
}
