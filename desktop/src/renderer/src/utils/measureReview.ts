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
  const target = result.match(/\s+|\S+/g) ?? []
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

interface DisplayRow {
  kind: 'plain' | 'original' | 'proposed'
  lineIndex: number
  start: number
  text: string
  actions: Suggestion[]
}

function replacementLines(source: string, start: number, entries: Suggestion[]): string[] {
  let proposed = source
  for (const { offset, change } of [...entries].reverse()) {
    const at = offset - start
    proposed = proposed.slice(0, at) + change.after + proposed.slice(at + change.before.length)
  }
  return proposed.split('\n')
}

// A change can consume line breaks or insert several lines. Apply it once to its full source span.
export function reviewDisplayRows(text: string, entries: Suggestion[], grouped: boolean): DisplayRow[] {
  const lines = text.split('\n')
  const result: DisplayRow[] = []
  let start = 0
  let next = 0
  let lineIndex = 0
  while (lineIndex < lines.length) {
    const blockStart = start
    const first = next
    let end = start
    do {
      const line = lines[lineIndex]!
      const stop = start + line.length
      while (next < entries.length && entries[next]!.offset <= stop) {
        const entry = entries[next++]!
        end = Math.max(end, entry.offset + entry.change.before.length)
      }
      result.push({ kind: next > first ? 'original' : 'plain', lineIndex, start, text: line, actions: [] })
      start = stop + 1
      lineIndex++
    } while (lineIndex < lines.length && end >= start)
    if (next === first) continue
    const block = entries.slice(first, next)
    const proposed = replacementLines(text.slice(blockStart, start - 1), blockStart, block)
    for (const line of proposed) {
      result.push({ kind: 'proposed', lineIndex: -1, start: blockStart, text: line, actions: [] })
    }
  }
  return groupReviewRows(result, entries, grouped)
}

function groupReviewRows(rows: DisplayRow[], entries: Suggestion[], grouped: boolean): DisplayRow[] {
  const output: DisplayRow[] = []
  let next = 0
  for (let i = 0; i < rows.length;) {
    if (rows[i]!.kind === 'plain') {
      output.push(rows[i++]!)
      continue
    }
    const start = i
    while (i < rows.length && rows[i]!.kind !== 'plain') i++
    const block = rows.slice(start, i)
    const proposed = block.filter(row => row.kind === 'proposed')
    const first = next
    while (next < entries.length && entries[next]!.offset < (rows[i]?.start ?? Infinity)) next++
    proposed[grouped ? proposed.length - 1 : 0]!.actions = entries.slice(first, next)
    if (grouped) output.push(...block.filter(row => row.kind === 'original'), ...proposed)
    else output.push(...block)
  }
  return output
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
    if (result !== original) pending.push({ status: 'suggestion', start: item.start + shift, original_text: original, result })
    shift += original.length - item.original.length
  }
  return pending
}
