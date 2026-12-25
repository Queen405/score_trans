export type JianpuSyntaxTokenType =
  | 'plain'
  | 'comment'
  | 'metadata'
  | 'note'
  | 'rest'
  | 'chord'
  | 'tuplet'
  | 'barline'
  | 'repeat'
  | 'ending'
  | 'dynamic'
  | 'ornament'
  | 'lyrics'
  | 'chords'

export interface JianpuSyntaxToken {
  text: string
  type: JianpuSyntaxTokenType
}

const LYRIC_SLASH_PATTERN = /\d+\/\d+\$|(?<!\/)\/(?!\/)/g

// 分数时值和 // 注释内的斜杠不会结束歌词块。
export function findLyricBlockRange(text: string, from = 0): { start: number; end: number } {
  const opener = /^[ \t]*\/L:/gm
  opener.lastIndex = from
  const block = opener.exec(text)
  if (!block) return { start: -1, end: -1 }
  const start = opener.lastIndex - 3
  const bodyStart = start + 3
  for (const match of text.slice(bodyStart).matchAll(LYRIC_SLASH_PATTERN)) {
    if (match[0] === '/') return { start, end: bodyStart + match.index }
  }
  return { start, end: -1 }
}

function* lyricBlockRanges(text: string) {
  let from = 0
  while (from < text.length) {
    const { start, end } = findLyricBlockRange(text, from)
    if (start < 0) return
    from = end < start ? text.length : end + 1
    yield { start, limit: from }
  }
}

export function lyricBlockLineIndexes(text: string): Set<number> {
  const result = new Set<number>()
  let previousEnd = 0
  let line = 0
  for (const { start, limit } of lyricBlockRanges(text)) {
    line += text.slice(previousEnd, start).split('\n').length - 1
    const lastLine = line + text.slice(start, limit).split('\n').length - 1
    for (; line <= lastLine; line += 1) result.add(line)
    line = lastLine
    previousEnd = limit
  }
  return result
}

export function maskJianpuLyricBlocks(text: string): string {
  const segments: string[] = []
  let previousEnd = 0
  for (const { start, limit } of lyricBlockRanges(text)) {
    segments.push(text.slice(previousEnd, start), text.slice(start, limit).replace(/[^\r\n]/g, ' '))
    previousEnd = limit
  }
  segments.push(text.slice(previousEnd))
  return segments.join('')
}

// 与后端 chords.py 一致：转位斜杠 C/G 不是独立结束符 /。
export function findChordBlockRange(text: string, from = 0): { start: number; end: number } {
  const opener = /^[ \t]*\/C:/gm
  opener.lastIndex = from
  const block = opener.exec(text)
  if (!block) return { start: -1, end: -1 }
  const start = opener.lastIndex - 3
  let i = start + 3
  while (i < text.length) {
    const ch = text[i]
    if (ch === '{' || ch === '$') {
      const close = ch === '{' ? '}' : '$'
      const next = text.indexOf(close, i + 1)
      if (next !== -1 && !text.slice(i + 1, next).includes(ch) && !text.slice(i, next).includes('\n')) {
        i = next + 1
        continue
      }
    } else if (ch === '/') {
      const beforeOk = i === 0 || /[ \t\r\n]/.test(text[i - 1])
      const afterOk = i + 1 === text.length || /[ \t\r\n]/.test(text[i + 1])
      if (beforeOk && afterOk) return { start, end: i }
    }
    i += 1
  }
  return { start, end: -1 }
}

function* chordBlockRanges(text: string) {
  let from = 0
  while (from < text.length) {
    const { start, end } = findChordBlockRange(text, from)
    if (start < 0) return
    from = end < start ? text.length : end + 1
    yield { start, limit: from }
  }
}

export function chordBlockLineIndexes(text: string): Set<number> {
  const result = new Set<number>()
  let previousEnd = 0
  let line = 0
  for (const { start, limit } of chordBlockRanges(text)) {
    line += text.slice(previousEnd, start).split('\n').length - 1
    const lastLine = line + text.slice(start, limit).split('\n').length - 1
    for (; line <= lastLine; line += 1) result.add(line)
    line = lastLine
    previousEnd = limit
  }
  return result
}

export function maskJianpuChordBlocks(text: string): string {
  const segments: string[] = []
  let previousEnd = 0
  for (const { start, limit } of chordBlockRanges(text)) {
    segments.push(text.slice(previousEnd, start), text.slice(start, limit).replace(/[^\r\n]/g, ' '))
    previousEnd = limit
  }
  segments.push(text.slice(previousEnd))
  return segments.join('')
}

export const TUPLET_TOKEN_SOURCE = /\(?(?:([whqs]|d{1,5}|\d+\/\d+))?\$([^$;]*)\$\)?/.source
export const TUPLET_TOKEN = new RegExp('^' + TUPLET_TOKEN_SOURCE + '$')
export const MULTI_REST_BAR_SOURCE = /\|\*\d+(?=$|[\s|&])/.source
const MULTI_REST_BAR = new RegExp('^' + MULTI_REST_BAR_SOURCE + '$')

export function multiRestMeasureCount(token: string): number {
  if (!MULTI_REST_BAR.test(token) || token.length > 6) return 0
  const count = Number(token.slice(2))
  return count >= 2 && count <= 1000 ? count : 0
}

const TOKEN_PATTERN = new RegExp(/\s+|\{[^}]*\}/.source + '|' + TUPLET_TOKEN_SOURCE + '|' + MULTI_REST_BAR_SOURCE + '|' + /\|\||\|:|:\||\||&|[^\s|&]+/.source, 'g')
const DURATION_PREFIX_PATTERN = /^(?:[whqs]|d+)/
const MICROTONAL_PREFIX_PATTERN = /^(?:qs|qf)/
const PITCH_PATTERN = /^(?:(?:tqf|tqs|qf|qs|bb|x|n|♮|#|b)?[1-7][',]*|[1-7][',]*[#b])$/
export const ENDING_TOKEN_PATTERN = /^\{(?:[1-9]\d*(?:\s*[,，]\s*[1-9]\d*)*\.?|~?\.)\}$/

export function tokenizeJianpuLine(line: string): JianpuSyntaxToken[] {
  if (!line) return []
  if (/^[ \t]*\/\/[ \t]*@(?:part|page)[ \t]+\d+\b/.test(line)) {
    return [{ text: line, type: 'metadata' }]
  }

  const commentStart = line.indexOf('//')
  const code = commentStart >= 0 ? line.slice(0, commentStart) : line
  const comment = commentStart >= 0 ? line.slice(commentStart) : ''

  const codeTokens = tokenizeCodePart(code)
  if (comment) {
    codeTokens.push({ text: comment, type: 'comment' })
  }
  return codeTokens
}

function tokenizeCodePart(code: string): JianpuSyntaxToken[] {
  if (!code) return []

  const leadingWhitespace = code.match(/^\s*/)?.[0] ?? ''
  const trimmedStart = code.slice(leadingWhitespace.length)
  const trimmed = code.trim()

  if (!trimmed) {
    return [{ text: code, type: 'plain' }]
  }

  if (/^\/C:/.test(trimmedStart)) {
    return [
      ...(leadingWhitespace ? [{ text: leadingWhitespace, type: 'plain' as const }] : []),
      { text: trimmedStart, type: 'chords' },
    ]
  }

  if (/^\/L:/.test(trimmedStart)) {
    return [
      ...(leadingWhitespace ? [{ text: leadingWhitespace, type: 'plain' as const }] : []),
      { text: trimmedStart, type: 'lyrics' },
    ]
  }

  if (isMetadataLine(trimmed)) {
    return [
      ...(leadingWhitespace ? [{ text: leadingWhitespace, type: 'plain' as const }] : []),
      { text: trimmedStart, type: 'metadata' },
    ]
  }

  return Array.from(code.matchAll(TOKEN_PATTERN), (match) => {
    const text = match[0]
    return { text, type: classifyToken(text) }
  })
}

function classifyToken(token: string): JianpuSyntaxTokenType {
  if (!token.trim()) return 'plain'
  if (/^tempo\s*=\s*[^\s|]+$/.test(token)) return 'metadata'
  if (token === '|' || token === '||' || token === '|:' || token === ':|' || multiRestMeasureCount(token)) return 'barline'
  // 声线分隔符（复调小节内 & 分隔多条并行旋律线），按分隔符样式高亮
  if (token === '&') return 'barline'
  if (/^\*\d+$/.test(token)) return 'repeat'
  // 跳房子记号必须在 stripEventDecorations 之前判断（它会剥掉尾部的点）
  if (ENDING_TOKEN_PATTERN.test(token)) return 'ending'
  const label = /^(\d+)([.:：])$/.exec(token)
  if (label && (label[2] !== '.' || Number(label[1]) > 7)) return 'metadata'
  if (token.startsWith('\\')) return 'dynamic'
  if (token.startsWith('^') || token.startsWith('(^')) return 'ornament'
  if (TUPLET_TOKEN.test(token)) return 'tuplet'
  if (token === '0' || token === '-') return 'rest'

  const work = stripEventDecorations(token)
  if (isChordToken(work)) return 'chord'
  if (work === '0' || work === '-') return 'rest'
  if (PITCH_PATTERN.test(work)) return 'note'
  return 'plain'
}

function isMetadataLine(trimmed: string): boolean {
  if (/^title\s*=/.test(trimmed)) return true
  if (/^tempo\s*=\s*[^\s|]+$/.test(trimmed)) return true
  if (/^1\s*=/.test(trimmed)) return true
  if (/^(key|time)\s*=/i.test(trimmed)) return true
  return /^\d+\/\d+$/.test(trimmed)
}

function isChordToken(token: string): boolean {
  if (!token.startsWith('[') || !token.endsWith(']')) return false
  return token
    .slice(1, -1)
    .split('+')
    .some((part) => PITCH_PATTERN.test(stripEventDecorations(part.trim())))
}

function stripEventDecorations(token: string): string {
  let work = token.trim()
  while (work.startsWith('(')) work = work.slice(1)
  while (work.endsWith(')')) work = work.slice(0, -1)
  if (work.startsWith('~')) work = work.slice(1)
  if (work.endsWith('~')) work = work.slice(0, -1)
  const durationPrefix = work.match(DURATION_PREFIX_PATTERN)?.[0]
  if (durationPrefix && !MICROTONAL_PREFIX_PATTERN.test(work)) {
    work = work.slice(durationPrefix.length)
  }
  while (work.endsWith('-')) work = work.slice(0, -1)
  while (work.endsWith('.')) work = work.slice(0, -1)
  return work
}
