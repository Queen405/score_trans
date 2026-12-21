import type { RenderPageMeasureBox, SyntaxDiagnostic } from '../models/types'
import { parseJianpuPageSections } from './jianpuPageSections'

type SourceRange = { start: number; end: number }

export function diagnosticMeasureSource(text: string, sourcePageCount: number) {
  // The validator omits a leading BOM. Render requests normalize line endings and omit page markers.
  const original = text.replace(/^\uFEFF+/, '')
  const normalize = (value: string) => value.replace(/\r\n?/g, '\n')
  const normalized = normalize(original)
  const lineStarts = [0]
  for (let index = normalized.indexOf('\n'); index >= 0; index = normalized.indexOf('\n', index + 1)) {
    lineStarts.push(index + 1)
  }
  const sections = new Map(parseJianpuPageSections(normalized).map((section, order) => {
    const sourcePageIndex = section.pageIndex < sourcePageCount ? section.pageIndex : order
    const marker = section.markerLineIndex
    const bodyStart = lineStarts[marker + 1] ?? normalized.length
    const prefixLength = order === 0 && marker > 0 ? (lineStarts[marker] ?? 0) : 0
    return [sourcePageIndex, { bodyStart, prefixLength, length: section.body.length }]
  }))
  return {
    offset: (value: number) => normalize(original.slice(0, value)).length,
    range: (box: RenderPageMeasureBox): SourceRange | null => {
      if (box.source_page_index == null || box.source_start == null || box.source_end == null) return null
      const section = sections.get(box.source_page_index)
      const start = box.source_start
      const end = box.source_end
      if (!section || start < 0 || start >= end || end > section.length) return null
      const { bodyStart, prefixLength } = section
      if (end <= prefixLength) return { start, end }
      if (start < prefixLength) return null
      return { start: bodyStart + start - prefixLength, end: bodyStart + end - prefixLength }
    },
  }
}

export function diagnosticMeasure<T extends RenderPageMeasureBox>(
  diagnostic: Pick<SyntaxDiagnostic, 'measure' | 'start' | 'end'>,
  boxes: readonly T[],
  sourceRange: (box: T) => SourceRange | null,
): T | null {
  if (!diagnostic.measure || diagnostic.start < 0 || diagnostic.end < diagnostic.start) return null

  const candidates = boxes.flatMap((box) => {
    const range = sourceRange(box)
    if (!range) return []
    const containsStart = range.start <= diagnostic.start && diagnostic.start < range.end
    const overlap = Math.min(range.end, diagnostic.end) - Math.max(range.start, diagnostic.start)
    return containsStart || overlap > 0 ? [{ box, containsStart, overlap }] : []
  })
  candidates.sort((a, b) => Number(b.containsStart) - Number(a.containsStart) || b.overlap - a.overlap)
  const [first, second] = candidates
  if (!first || (second && first.containsStart === second.containsStart && first.overlap === second.overlap)) return null
  return first.box
}
