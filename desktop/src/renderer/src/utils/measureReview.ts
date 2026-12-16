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
  const hit = targets.find(offset => offset >= start && offset < start + line.length)
  if (hit === undefined) return [{ text: line, active: false }]
  const at = hit - start
  const left = line.lastIndexOf('|', at) + 1
  const right = line.indexOf('|', at)
  const body = line.slice(left, right < 0 ? undefined : right)
  const content = body.replace(/^[:\s]+|[:\s]+$/g, '')
  if (!content) return [{ text: line, active: false }]
  const from = left + body.indexOf(content)
  return [
    { text: line.slice(0, from), active: false },
    { text: content, active: true },
    { text: line.slice(from + content.length), active: false },
  ].filter(segment => segment.text)
}
