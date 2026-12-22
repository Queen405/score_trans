import { isKeyOrTime, splitInlineComment } from './jianpuPageSections'
import { ENDING_TOKEN_PATTERN, MULTI_REST_BAR_SOURCE, TUPLET_TOKEN_SOURCE, multiRestMeasureCount } from './jianpuSyntax'

/**
 * 小节线切词：与后端 `_read_new_syntax` 的核心正则同构（`jianpu_text.py`）。
 * 刻意不含 `\s+` 分支——`jianpuSyntax.ts` 的 TOKEN_PATTERN 为高亮保留了空白 token，
 * 复用它会把每个空格当成小节内容。
 */
const MEASURE_TOKEN_PATTERN = new RegExp(/\{[^}]*\}/.source + '|' + TUPLET_TOKEN_SOURCE + '|' + MULTI_REST_BAR_SOURCE + '|' + /\|\||\|:|:\||\||&|[^\s|&]+/.source, 'g')
const REPEAT_TOKEN_PATTERN = /^\*(\d+)$/
const MEASURE_LABEL_TOKEN_PATTERN = /^(\d+)([.:：])$/
const LEADING_MEASURE_LABEL_PATTERN = /^\s*(\d+)([.:：])(?=\s|$)/
const METADATA_LINE_PATTERN = /^(?:title|instrument|key|time)\s*=/i
const TEMPO_TOKEN_PATTERN = /^tempo\s*=\s*[^\s|]+$/i

function isMeasureLabelToken(token: string): boolean {
  const match = MEASURE_LABEL_TOKEN_PATTERN.exec(token)
  if (!match) return false
  return match[2] !== '.' || Number(match[1]) > 7
}

/** 与后端 `_strip_leading_measure_label` 对齐：剥离 AI 输出的行首小节号（`272:`、`10.`）。 */
function stripLeadingMeasureLabel(line: string): string {
  const match = LEADING_MEASURE_LABEL_PATTERN.exec(line)
  if (!match) return line
  if (match[2] === '.' && Number(match[1]) <= 7) return line
  return line.slice(match[0].length)
}

function isMeasureDeclaration(text: string): boolean {
  return isKeyOrTime(text) || TEMPO_TOKEN_PATTERN.test(text)
}

export interface MeasureWalkLine {
  firstMeasure: number | null
  lastMeasure: number | null
}

export interface MeasureSpan {
  first: number
  last: number
}

/** 每个分谱独立计数。声部切换时丢弃本声部的反复、空小节和未闭合小节状态。 */
export function createPartCounter(
  pageStart: number,
  lines: MeasureWalkLine[],
  lyricSpans: MeasureSpan[] | null,
) {
  let nextNumber = pageStart
  let previous: { start: number; line: number } | null = null
  let contentLine = -1
  let repeat = 1
  let skipEmpty = false
  let afterRepeatStart = false
  let backwardRepeat = false

  function record(line: number, count: number, physicalMeasures = 1): void {
    const start = nextNumber
    nextNumber += count
    const target = lines[line]
    if (target) {
      target.firstMeasure ??= start
      target.lastMeasure = nextNumber - 1
    }
    previous = { start, line }
    if (!lyricSpans) return
    if (physicalMeasures === 1) {
      lyricSpans.push({ first: start, last: nextNumber - 1 })
    } else {
      for (let i = 0; i < physicalMeasures; i++) {
        lyricSpans.push({ first: start + i, last: start + i })
      }
    }
  }

  /** 后置反复更新上一个小节的终点，连续出现时以最后一次为准。 */
  function applyRepeat(count: number): void {
    if (contentLine >= 0 || !previous || afterRepeatStart) {
      repeat = count
      return
    }
    nextNumber = previous.start + count
    backwardRepeat = true
    const line = lines[previous.line]
    if (line && line.lastMeasure !== null) line.lastMeasure = Math.max(line.lastMeasure, nextNumber - 1)
    const span = lyricSpans?.at(-1)
    if (span) span.last = Math.max(span.last, nextNumber - 1)
  }

  function bar(line: number, token: string): void {
    if (contentLine >= 0) record(line, repeat)
    else if (backwardRepeat) backwardRepeat = false
    else if (!skipEmpty && token !== '|:' && token !== ':|') record(line, 1)
    contentLine = -1
    repeat = 1
    afterRepeatStart = token === '|:'
    skipEmpty = token === ':|'
  }

  function visit(token: string, line: number): void {
    // 反复结束后紧接的小节线不计数。跳房子记号维持这个状态。
    if (ENDING_TOKEN_PATTERN.test(token)) return
    if (token === '|' || token === '||' || token === '|:' || token === ':|') {
      bar(line, token)
      return
    }
    skipEmpty = false
    if (isMeasureLabelToken(token) || isMeasureDeclaration(token)) return
    const multiRest = multiRestMeasureCount(token)
    if (multiRest) {
      record(line, multiRest, multiRest)
      contentLine = -1
      repeat = 1
      afterRepeatStart = backwardRepeat = false
      return
    }
    const match = REPEAT_TOKEN_PATTERN.exec(token)
    if (match) {
      applyRepeat(Math.max(1, Number(match[1])))
      return
    }
    contentLine = line
    backwardRepeat = false
  }

  function readLine(line: string, index: number): void {
    const code = stripLeadingMeasureLabel(splitInlineComment(line))
    const trimmed = code.trim()
    if (isMeasureDeclaration(trimmed)) {
      skipEmpty = false
      return
    }
    if (!trimmed || trimmed.startsWith('/L:') || trimmed.startsWith('/C:') || trimmed.startsWith('L:') || METADATA_LINE_PATTERN.test(trimmed)) return
    for (const match of code.matchAll(MEASURE_TOKEN_PATTERN)) visit(match[0], index)
  }

  function finish(): number {
    if (contentLine >= 0) record(contentLine, repeat)
    return nextNumber - pageStart
  }

  return { readLine, finish }
}
