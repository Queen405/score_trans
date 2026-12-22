import { computed } from 'vue'
import type { SyntaxDiagnostic } from '../../models/types'
import { chordBlockLineIndexes, lyricBlockLineIndexes, tokenizeJianpuLine, type JianpuSyntaxToken } from '../../utils/jianpuSyntax'
import type { useEditorViewport } from './useEditorViewport'
import type { useEditorLinks } from './useEditorLinks'

export interface HighlightToken extends JianpuSyntaxToken {
  syntaxError?: boolean
  syntaxWarning?: boolean
  activeDiagnostic?: boolean
  sourceNoteLinkHover?: boolean
}

interface HighlightProps {
  modelValue: string
  syntaxHighlight: boolean
  syntaxDiagnostics: SyntaxDiagnostic[]
  activeDiagnosticId: string | null
}

type HoverAnchor = ReturnType<typeof useEditorLinks>['ctrlHoverAnchor']

// 使用整块缓冲，逐像素滚动时只移动图层，跨块后再分词。
const BUFFER = 12

export function useEditorHighlight(
  props: HighlightProps,
  ctrlHoverAnchor: HoverAnchor,
  viewport: ReturnType<typeof useEditorViewport>,
) {
  const { scrollTop, scrollLeft, editorMetrics, viewportHeight } = viewport
  const lineHeight = computed(() => editorMetrics.value.lineHeight)
  const first = computed(() => Math.max(0, Math.floor(scrollTop.value / lineHeight.value / BUFFER) - 1) * BUFFER)
  const offsets = computed(() => {
    const text = props.modelValue
    const starts = [0]
    for (let i = text.indexOf('\n'); i !== -1; i = text.indexOf('\n', i + 1)) starts.push(i + 1)
    return starts
  })
  const lyrics = computed(() => lyricBlockLineIndexes(props.modelValue))
  const chords = computed(() => chordBlockLineIndexes(props.modelValue))
  const highlightedLines = computed<HighlightToken[][]>(() => {
    if (!viewportHeight.value) return []
    const size = Math.ceil(viewportHeight.value / lineHeight.value) + 3 * BUFFER
    const text = props.modelValue
    return offsets.value.slice(first.value, first.value + size).map((start, index) => {
      const line = first.value + index
      const next = offsets.value[line + 1]
      const content = text.slice(start, next === undefined ? text.length : next - 1)
      if (lyrics.value.has(line)) return [{ text: content, type: 'lyrics' }]
      return highlightLine(content, start, props, ctrlHoverAnchor, chords.value.has(line))
    })
  })
  const highlightScrollStyle = computed(() => ({
    transform: `translate(${-scrollLeft.value}px, ${first.value * lineHeight.value - scrollTop.value}px)`,
  }))
  return { highlightedLines, highlightScrollStyle }
}

/** 按原文 UTF-16 偏移切分诊断和原谱悬停区间。 */
function highlightLine(line: string, lineStart: number, props: HighlightProps, ctrlHoverAnchor: HoverAnchor, isChordLine = false): HighlightToken[] {
  const lineEnd = lineStart + line.length
  const ranges = props.syntaxDiagnostics
    .filter((diagnostic) => diagnostic.end > lineStart && diagnostic.start < lineEnd)
    .map((diagnostic) => ({
      start: Math.max(lineStart, diagnostic.start) - lineStart,
      end: Math.min(lineEnd, diagnostic.end) - lineStart,
      active: diagnostic.id === props.activeDiagnosticId,
      severity: diagnostic.severity ?? 'error',
    }))
    .filter((range) => range.end > range.start)
    .sort((a, b) => a.start - b.start)

  const hoverRange = ctrlHoverAnchor.value
    && ctrlHoverAnchor.value.start_utf16 < lineEnd
    && ctrlHoverAnchor.value.end_utf16 > lineStart
    ? {
        start: Math.max(lineStart, ctrlHoverAnchor.value.start_utf16) - lineStart,
        end: Math.min(lineEnd, ctrlHoverAnchor.value.end_utf16) - lineStart,
      }
    : null
  if (isChordLine && !ranges.length && !hoverRange) {
    return [{ text: line, type: props.syntaxHighlight ? 'chords' : 'plain' }]
  }
  if (!ranges.length && !hoverRange) {
    const tokens = tokenizeJianpuLine(line) as HighlightToken[]
    if (props.syntaxHighlight) return tokens
    return tokens.map((token) => ({ ...token, type: 'plain' }))
  }
  return splitTokens(line, props.syntaxHighlight, ranges, hoverRange, isChordLine)
}

interface Range { start: number; end: number }

function boundariesFor(start: number, end: number, ranges: Range[]) {
  const cuts = new Set([start, end])
  for (const range of ranges) {
    if (range.start < end && range.end > start) {
      cuts.add(Math.max(start, range.start))
      cuts.add(Math.min(end, range.end))
    }
  }
  return [...cuts].sort((a, b) => a - b)
}

function splitTokens(
  line: string,
  syntaxHighlight: boolean,
  ranges: (Range & { severity: string; active: boolean })[],
  hoverRange: Range | null,
  isChordLine = false,
): HighlightToken[] {
  const spans = hoverRange ? [...ranges, hoverRange] : ranges
  const result: HighlightToken[] = []
  let cursor = 0
  for (const token of tokenizeJianpuLine(line)) {
    const tokenStart = cursor
    const tokenEnd = cursor + token.text.length
    cursor = tokenEnd
    const sortedBoundaries = boundariesFor(tokenStart, tokenEnd, spans)
    for (let i = 0; i < sortedBoundaries.length - 1; i += 1) {
      const start = sortedBoundaries[i]
      const end = sortedBoundaries[i + 1]
      const matching = ranges.find((range) => range.start < end && range.end > start)
      const sourceNoteLinkHover = !!hoverRange
        && hoverRange.start < end
        && hoverRange.end > start
      result.push({
        text: token.text.slice(start - tokenStart, end - tokenStart),
        type: isChordLine ? (syntaxHighlight ? 'chords' : 'plain') : (syntaxHighlight ? token.type : 'plain'),
        syntaxError: matching?.severity === 'error',
        syntaxWarning: matching?.severity === 'warning',
        activeDiagnostic: matching?.active,
        sourceNoteLinkHover,
      })
    }
  }
  return result
}
