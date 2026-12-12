import { computed } from 'vue'
import type { SyntaxDiagnostic } from '../../models/types'
import { lyricBlockLineIndexes, tokenizeJianpuLine, type JianpuSyntaxToken } from '../../utils/jianpuSyntax'
import type { useEditorLinks } from './useEditorLinks'

export interface HighlightToken extends JianpuSyntaxToken {
  syntaxError?: boolean
  syntaxWarning?: boolean
  activeDiagnostic?: boolean
  sourceNoteLinkHover?: boolean
}

/** 在行内按诊断和原谱悬停区间切分语法词元，保留原始文本和 UTF-16 偏移。 */
export function useEditorHighlight(
  props: { modelValue: string; syntaxHighlight: boolean; syntaxDiagnostics: SyntaxDiagnostic[]; activeDiagnosticId: string | null },
  ctrlHoverAnchor: ReturnType<typeof useEditorLinks>['ctrlHoverAnchor'],
) {
  const lineOffsets = computed(() => {
    const offsets: number[] = []
    let offset = 0
    for (const line of props.modelValue.split('\n')) {
      offsets.push(offset)
      offset += line.length + 1
    }
    return offsets
  })
  const highlightedLines = computed(() => {
    const lyricLines = lyricBlockLineIndexes(props.modelValue)
    return props.modelValue.split('\n').map((line, lineIndex) => {
      const lineStart = lineOffsets.value[lineIndex] ?? 0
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

      if (lyricLines.has(lineIndex)) {
        return [{ text: line, type: 'lyrics' as const }]
      }
      const hoverRange = ctrlHoverAnchor.value
        && ctrlHoverAnchor.value.start_utf16 < lineEnd
        && ctrlHoverAnchor.value.end_utf16 > lineStart
        ? {
            start: Math.max(lineStart, ctrlHoverAnchor.value.start_utf16) - lineStart,
            end: Math.min(lineEnd, ctrlHoverAnchor.value.end_utf16) - lineStart,
          }
        : null
      if (!ranges.length && !hoverRange) {
        const tokens = tokenizeJianpuLine(line) as HighlightToken[]
        if (props.syntaxHighlight) return tokens
        return tokens.map((token) => ({ ...token, type: 'plain' }))
      }
      const result: HighlightToken[] = []
      let cursor = 0
      for (const token of tokenizeJianpuLine(line)) {
        const tokenStart = cursor
        const tokenEnd = cursor + token.text.length
        cursor = tokenEnd
        const boundaries = new Set<number>([tokenStart, tokenEnd])
        for (const range of ranges) {
          if (range.start < tokenEnd && range.end > tokenStart) {
            boundaries.add(Math.max(tokenStart, range.start))
            boundaries.add(Math.min(tokenEnd, range.end))
          }
        }
        if (hoverRange && hoverRange.start < tokenEnd && hoverRange.end > tokenStart) {
          boundaries.add(Math.max(tokenStart, hoverRange.start))
          boundaries.add(Math.min(tokenEnd, hoverRange.end))
        }
        const sortedBoundaries = [...boundaries].sort((a, b) => a - b)
        for (let i = 0; i < sortedBoundaries.length - 1; i += 1) {
          const start = sortedBoundaries[i]
          const end = sortedBoundaries[i + 1]
          const matching = ranges.find((range) => range.start < end && range.end > start)
          const sourceNoteLinkHover = !!hoverRange
            && hoverRange.start < end
            && hoverRange.end > start
          result.push({
            text: token.text.slice(start - tokenStart, end - tokenStart),
            type: props.syntaxHighlight ? token.type : 'plain',
            syntaxError: matching?.severity === 'error',
            syntaxWarning: matching?.severity === 'warning',
            activeDiagnostic: matching?.active,
            sourceNoteLinkHover,
          })
        }
      }
      return result
    })
  })

  return {
    highlightedLines
  }
}
