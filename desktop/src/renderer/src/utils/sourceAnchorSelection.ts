export interface SelectableSourceAnchor {
  start_utf16: number
  end_utf16: number
  valid?: boolean
}

export interface SourceAnchorRange {
  start: number
  end: number
}

export interface SourceNoteAnchor extends SelectableSourceAnchor {
  source_id: string
  role: string
}

/**
 * 已应用的补识别字形沿用来源 ID。先找本体，再找同一字形派生的记号。
 * g7 和 g70 不是同一个字形，不能按裸前缀匹配。
 */
export function appliedGlyphSourceId(
  anchors: readonly Pick<SourceNoteAnchor, 'source_id' | 'valid'>[],
  glyphId: string,
): string | undefined {
  if (!glyphId) return
  let derived: string | undefined
  for (const anchor of anchors) {
    if (anchor.valid === false) continue
    if (anchor.source_id === glyphId) return glyphId
    if (anchor.source_id.startsWith(glyphId + '__')) derived ??= anchor.source_id
  }
  return derived
}

export interface SourceHitBox {
  x: number
  y: number
  width: number
  height: number
}

export interface SourceHitCandidate<T> {
  value: T
  box: SourceHitBox
}

export interface SourceHitMatrix {
  a: number
  b: number
  c: number
  d: number
  e: number
  f: number
}

/** Map a box from a nested SVG group's coordinates into root coordinates. */
export function transformSourceHitBox(
  box: SourceHitBox,
  matrix: SourceHitMatrix,
): SourceHitBox {
  const points = [
    [box.x, box.y],
    [box.x + box.width, box.y],
    [box.x, box.y + box.height],
    [box.x + box.width, box.y + box.height],
  ].map(([x, y]) => ({
    x: matrix.a * x! + matrix.c * y! + matrix.e,
    y: matrix.b * x! + matrix.d * y! + matrix.f,
  }))
  const xs = points.map((point) => point.x)
  const ys = points.map((point) => point.y)
  const left = Math.min(...xs)
  const top = Math.min(...ys)
  return {
    x: left,
    y: top,
    width: Math.max(...xs) - left,
    height: Math.max(...ys) - top,
  }
}

/**
 * Pick the nearest note-shaped hit box at a point. Padding is applied to each
 * glyph independently so a tall chord does not turn into one large hit area.
 */
export function nearestSourceHitCandidate<T>(
  candidates: SourceHitCandidate<T>[],
  point: { x: number; y: number },
  padding: number,
): SourceHitCandidate<T> | null {
  if (!Number.isFinite(point.x) || !Number.isFinite(point.y)) return null
  const hitPadding = Math.max(0, padding)
  const ranked = candidates
    .map((candidate, index) => {
      const { box } = candidate
      const centerX = box.x + box.width / 2
      const centerY = box.y + box.height / 2
      return {
        candidate,
        index,
        distance: (point.x - centerX) ** 2 + (point.y - centerY) ** 2,
      }
    })
    .filter(({ candidate }) => {
      const { box } = candidate
      return point.x >= box.x - hitPadding
        && point.x <= box.x + box.width + hitPadding
        && point.y >= box.y - hitPadding
        && point.y <= box.y + box.height + hitPadding
    })
    .sort((left, right) => left.distance - right.distance || left.index - right.index)
  return ranked[0]?.candidate ?? null
}

/** Resolve a character position in the editor to its exact source anchor. */
export function sourceNoteAnchorAtOffset(
  anchors: SourceNoteAnchor[],
  offset: number,
): SourceNoteAnchor | null {
  if (!Number.isSafeInteger(offset) || offset < 0) return null
  const matches = anchors.filter((anchor) => (
    anchor.source_id.trim().length > 0
    && anchor.valid !== false
    && anchor.start_utf16 <= offset
    && offset < anchor.end_utf16
  ))
  return matches.find((anchor) => anchor.role === 'note') ?? matches[0] ?? null
}

/**
 * Expand a note hit target into adjacent horizontal whitespace without ever
 * crossing a token boundary. Shared space is split between its two notes.
 */
export function sourceNoteAnchorNearOffset(
  anchors: SourceNoteAnchor[],
  text: string,
  offset: number,
  horizontalBias = 0.5,
): SourceNoteAnchor | null {
  const exact = sourceNoteAnchorAtOffset(anchors, offset)
  if (exact || !Number.isSafeInteger(offset) || offset < 0 || offset >= text.length) {
    return exact
  }
  const character = text[offset]
  if (character !== ' ' && character !== '\t') return null

  const previous = sourceNoteAnchorAtOffset(anchors, offset - 1)
  const next = sourceNoteAnchorAtOffset(anchors, offset + 1)
  if (previous && next) {
    if (previous.source_id === next.source_id) return previous
    return horizontalBias <= 0.5 ? previous : next
  }
  return previous ?? next
}

/** Preserve the source-page prefix carried by the parent rendered note event. */
export function scopedPublicationNoteSourceId(
  glyphSourceId: string | null | undefined,
  groupSourceId: string | null,
): string | null {
  const prefix = groupSourceId?.match(/^p\d+\|/)?.[0] ?? ''
  if (glyphSourceId && prefix && !/^p\d+\|/.test(glyphSourceId)) {
    return `${prefix}${glyphSourceId}`
  }
  return glyphSourceId || groupSourceId
}

export interface EditorSourceAnchorPage {
  pageIndex: number
  bodyOffset: number
  anchors: SourceNoteAnchor[]
}

/** Rebase each source page's local anchors into the combined editor text. */
export function pageScopedEditorAnchors(
  pages: EditorSourceAnchorPage[],
): SourceNoteAnchor[] {
  return pages.flatMap(({ pageIndex, bodyOffset, anchors }) => anchors.map((anchor) => ({
    ...anchor,
    source_id: `p${pageIndex}|${anchor.source_id.replace(/^p\d+\|/, '')}`,
    start_utf16: anchor.start_utf16 + bodyOffset,
    end_utf16: anchor.end_utf16 + bodyOffset,
  })))
}

/** Convert a monospace editor row/column into a JavaScript (UTF-16) offset. */
export function textOffsetAtLineColumn(
  text: string,
  lineIndex: number,
  column: number,
): number | null {
  if (!Number.isSafeInteger(lineIndex) || lineIndex < 0
    || !Number.isSafeInteger(column) || column < 0) return null

  let offset = 0
  const lines = text.split('\n')
  if (lineIndex >= lines.length) return null
  for (let index = 0; index < lineIndex; index += 1) {
    offset += lines[index]!.length + 1
  }
  const line = lines[lineIndex]!.replace(/\r$/, '')
  return offset + Math.min(column, line.length)
}

const PART_MARKER_PATTERN = /^\s*\/\/\s*@part\s+\d+\s+name="(?:\\.|[^"\\])*"(?:[ \t]+group[ \t]*=[ \t]*\d+)?\s*$/gm

export function sourceAnchorRange(
  anchors: SelectableSourceAnchor[],
  partText = '',
): SourceAnchorRange | null {
  const valid = anchors
    .filter((anchor) => anchor.valid !== false)
    .sort((left, right) => left.start_utf16 - right.start_utf16)
  if (!valid.length) return null

  const groups = groupAnchorsByPart(valid, partText)
  const selected = groups.reduce((best, group) => (
    group.length > best.length ? group : best
  ), groups[0]!)

  return {
    start: Math.min(...selected.map((anchor) => anchor.start_utf16)),
    end: Math.max(...selected.map((anchor) => anchor.end_utf16)),
  }
}

function groupAnchorsByPart(
  anchors: SelectableSourceAnchor[],
  text: string,
): SelectableSourceAnchor[][] {
  const starts = partBodyStarts(text)
  if (!starts.length) return [anchors]

  const groups = new Map<number, SelectableSourceAnchor[]>()
  for (const anchor of anchors) {
    const partStart = starts.findLast((start) => start <= anchor.start_utf16) ?? -1
    const group = groups.get(partStart) ?? []
    group.push(anchor)
    groups.set(partStart, group)
  }
  return [...groups.values()]
}

function partBodyStarts(text: string): number[] {
  const starts: number[] = []
  PART_MARKER_PATTERN.lastIndex = 0
  for (const match of text.matchAll(PART_MARKER_PATTERN)) {
    let start = (match.index ?? 0) + match[0].length
    if (text.slice(start, start + 2) === '\r\n') start += 2
    else if (text[start] === '\n' || text[start] === '\r') start += 1
    starts.push(start)
  }
  return starts
}
