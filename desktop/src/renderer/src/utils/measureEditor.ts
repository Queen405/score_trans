import { tokenizeJianpuLine } from './jianpuSyntax'

interface Span {
  type: string
  text: string
}

// Keep the original whitespace and offsets so the native caret overlays the colored text.
export function measureEditorTokens(draft: string): Span[] {
  const spans: Span[] = []
  for (const line of draft.split(/(\n)/)) {
    for (const token of tokenizeJianpuLine(line)) {
      if (!['note', 'chord', 'tuplet', 'rest'].includes(token.type)) {
        spans.push(token)
        continue
      }
      const parts = token.text.split(/((?<![a-z])(?:[whs]|q(?![sf])|d+)|[',]+|[~+[\]()$])/)
      for (const text of parts) {
        if (!text) continue
        const type = /^[whqsd]+$/.test(text) ? 'duration'
          : /^[',]+$/.test(text) ? 'octave'
            : /^[~+[\]()$]$/.test(text) ? 'operator' : 'note'
        spans.push({ text, type })
      }
    }
  }
  return spans
}
