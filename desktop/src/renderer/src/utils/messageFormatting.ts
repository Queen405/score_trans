import DOMPurify from 'dompurify'
import { marked } from 'marked'

export interface AssistantContentBlock {
  kind: 'markdown' | 'think'
  content: string
}

DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A') {
    node.setAttribute('target', '_blank')
    node.setAttribute('rel', 'noreferrer noopener')
  }
})

export function renderAssistantMarkdown(source: string): string {
  if (!source.trim()) return ''
  const rendered = marked.parse(source, { async: false, breaks: true })
  return DOMPurify.sanitize(rendered, {
    USE_PROFILES: { html: true },
    FORBID_TAGS: ['img'],
    ALLOWED_URI_REGEXP: /^(?:https?:|mailto:)/i,
  })
}

/** Split provider reasoning without treating fenced examples as think blocks. */
export function splitAssistantContent(source: string): AssistantContentBlock[] {
  const blocks: AssistantContentBlock[] = []
  let cursor = 0
  let partStart = 0
  let kind: AssistantContentBlock['kind'] = 'markdown'
  let inFence = false

  function push(end: number): void {
    const content = source.slice(partStart, end)
    if (content) blocks.push({ kind, content })
  }

  while (cursor < source.length) {
    if (kind === 'markdown' && (cursor === 0 || source[cursor - 1] === '\n')
      && source.startsWith('```', cursor)) {
      inFence = !inFence
      cursor += 3
      continue
    }
    if (!inFence && source.startsWith('<think>', cursor) && kind === 'markdown') {
      push(cursor)
      cursor += 7
      partStart = cursor
      kind = 'think'
      continue
    }
    if (source.startsWith('</think>', cursor) && kind === 'think') {
      push(cursor)
      cursor += 8
      partStart = cursor
      kind = 'markdown'
      continue
    }
    cursor += 1
  }
  push(source.length)
  return blocks
}
