export interface JianpuPageSource {
  inputFileName?: string
  jianpuText?: string
}

export interface JianpuPageSection {
  pageIndex: number
  inputFileName: string
  body: string
  markerLine: string
  markerLineIndex: number
}

interface JianpuPageMarker {
  pageNumber: number
  inputFileName: string
}

const PAGE_MARKER_PATTERN = /^\s*\/\/\s*@page\s+(\d+)(?:\s+name=("(?:\\.|[^"\\])*"))?\s*$/
const PAGE_MARKER_PREFIX_PATTERN = /^\s*\/\/\s*@page\b/
export const PART_MARKER_PATTERN = /^\s*\/\/\s*@part\s+\d+\s+name="(?:\\.|[^"\\])*"\s*$/

export function normalizeLineEndings(text: string): string {
  return text.replace(/\r\n?/g, '\n')
}

function parseMarkerName(rawName: string | undefined): string {
  if (!rawName) return ''
  const value = rawName.trim()
  if (!value.startsWith('"')) return value
  try {
    const parsed = JSON.parse(value)
    return typeof parsed === 'string' ? parsed : value
  } catch {
    return value.slice(1, value.endsWith('"') ? -1 : undefined)
  }
}

export function parseJianpuPageMarker(line: string): JianpuPageMarker | null {
  const match = line.match(PAGE_MARKER_PATTERN)
  if (!match) {
    if (PAGE_MARKER_PREFIX_PATTERN.test(line)) {
      throw new Error(`无效的分页标记：${line.trim()}`)
    }
    return null
  }
  const pageNumber = Number(match[1])
  if (!Number.isInteger(pageNumber) || pageNumber < 1) {
    throw new Error(`无效的分页序号：${match[1]}`)
  }
  return {
    pageNumber,
    inputFileName: parseMarkerName(match[2]),
  }
}

export function tryParseJianpuPageMarker(line: string): JianpuPageMarker | null {
  try {
    return parseJianpuPageMarker(line)
  } catch {
    return null
  }
}

export function isJianpuPageMarker(line: string): boolean {
  return tryParseJianpuPageMarker(line) !== null
}

export function formatJianpuPageMarker(
  pageNumber: number,
  inputFileName = '',
): string {
  const name = inputFileName ? ` name=${JSON.stringify(inputFileName)}` : ''
  return `// @page ${pageNumber}${name}`
}

export function hasJianpuPageMarkers(text: string): boolean {
  return normalizeLineEndings(text).split('\n').some((line) => parseJianpuPageMarker(line) !== null)
}

export function hasLiveJianpuPageMarkers(text: string): boolean {
  return normalizeLineEndings(text).split('\n').some(isJianpuPageMarker)
}

export function parseJianpuPageSections(text: string): JianpuPageSection[] {
  const normalized = normalizeLineEndings(text)
  const lines = normalized.split('\n')
  const markers = lines.flatMap((line, lineIndex) => {
    const marker = parseJianpuPageMarker(line)
    return marker ? [{ marker, line, lineIndex }] : []
  })

  if (!markers.length) {
    return [{
      pageIndex: 0,
      inputFileName: '',
      body: normalized,
      markerLine: '',
      markerLineIndex: -1,
    }]
  }

  return markers.map(({ marker, line, lineIndex }, index) => {
    const nextLineIndex = markers[index + 1]?.lineIndex ?? lines.length
    let body = lines.slice(lineIndex + 1, nextLineIndex).join('\n')
    if (index === 0 && lineIndex > 0) {
      const prefix = lines.slice(0, lineIndex).join('\n')
      body = body ? `${prefix}\n${body}` : prefix
    }
    return {
      pageIndex: marker.pageNumber - 1,
      inputFileName: marker.inputFileName,
      body,
      markerLine: line,
      markerLineIndex: lineIndex,
    }
  })
}

/** Return a page body's UTF-16 start offset in the original text. */
export function jianpuPageSectionBodyOffset(
  text: string,
  sections: JianpuPageSection[],
  sectionOrder: number,
): number {
  const section = sections[sectionOrder]
  if (!section || section.markerLineIndex < 0) return 0
  // The first section owns any prefix before the first page marker.
  if (sectionOrder === 0 && section.markerLineIndex > 0) return 0
  let offset = 0
  let line = 0
  while (line < section.markerLineIndex && offset < text.length) {
    if (text[offset] === '\r') {
      offset += text[offset + 1] === '\n' ? 2 : 1
      line += 1
    } else if (text[offset] === '\n') {
      offset += 1
      line += 1
    } else {
      offset += 1
    }
  }
  while (offset < text.length && text[offset] !== '\r' && text[offset] !== '\n') {
    offset += 1
  }
  if (text[offset] === '\r') return offset + (text[offset + 1] === '\n' ? 2 : 1)
  if (text[offset] === '\n') return offset + 1
  return offset
}

export function serializeJianpuPageSections(sections: JianpuPageSection[]): string {
  return sections
    .map((section, order) => {
      const pageNumber = section.pageIndex >= 0 ? section.pageIndex + 1 : order + 1
      const marker = formatJianpuPageMarker(pageNumber, section.inputFileName)
      return section.body ? `${marker}\n${normalizeLineEndings(section.body)}` : marker
    })
    .join('\n')
}

export function composeJianpuPageText(pages: JianpuPageSource[]): string {
  return serializeJianpuPageSections(pages.map((page, pageIndex) => ({
    pageIndex,
    inputFileName: page.inputFileName ?? '',
    body: normalizeLineEndings(page.jianpuText ?? ''),
    markerLine: '',
    markerLineIndex: -1,
  })))
}

export function splitInlineComment(line: string): string {
  const commentStart = line.indexOf('//')
  return commentStart < 0 ? line : line.slice(0, commentStart)
}

const KEY_TOKEN_PATTERN = /^1\s*=\s*[A-G](?:#|b)?$/
const TIME_TOKEN_PATTERN = /^\d+\/\d+$/

export function isKeyOrTime(text: string): boolean {
  return KEY_TOKEN_PATTERN.test(text) || TIME_TOKEN_PATTERN.test(text)
}

const INITIAL_TEMPO_PATTERN = /^tempo\s*=\s*\d+(?:\s|$)/i
const HEADER_LINE_PATTERN = /^(?:title|instrument|key|time)\s*=/i

export function ensureRecognizedTempoHeader(text: string): string {
  const normalized = normalizeLineEndings(text)
  const lines = normalized.split('\n')
  for (const rawLine of lines) {
    const trimmed = splitInlineComment(rawLine).trim()
    if (
      !trimmed
      || trimmed.startsWith('//')
      || trimmed.startsWith('/L:')
      || trimmed.startsWith('L:')
      || trimmed.startsWith('@text ')
      || HEADER_LINE_PATTERN.test(trimmed)
      || isKeyOrTime(trimmed)
    ) continue
    if (INITIAL_TEMPO_PATTERN.test(trimmed)) return normalized
    break
  }
  const firstPartIndex = lines.findIndex((line) => PART_MARKER_PATTERN.test(line))
  if (firstPartIndex >= 0) {
    lines.splice(firstPartIndex + 1, 0, 'tempo=120')
    return lines.join('\n')
  }
  return normalized ? `tempo=120\n${normalized}` : 'tempo=120'
}

export function ensureRecognizedPageTempoHeader(text: string, pageIndex: number): string {
  const normalized = normalizeLineEndings(text)
  return pageIndex === 0 ? ensureRecognizedTempoHeader(normalized) : normalized
}

/** 识别进行中批次可能只有页标记。正文到齐后补入对应源页，不对已有正文重新猜分页。 */
export function restoreJianpuPageText(
  batchText: string,
  pages: JianpuPageSource[],
): string {
  const text = normalizeLineEndings(batchText)
  if (!pages.some(page => page.jianpuText?.trim())) return text
  // 单页转换的响应只含页内正文，工作区还要补齐该源页的文件名与定位标记。
  if (pages.length === 1 && text.trim() && !hasJianpuPageMarkers(text)) {
    return composeJianpuPageText([{ ...pages[0], jianpuText: text }])
  }
  if (!text.trim() || parseJianpuPageSections(text).every(section => !section.body.trim())) {
    return composeJianpuPageText(pages)
  }
  return text
}

export function replaceJianpuSectionBody(
  text: string,
  pageIndex: number,
  body: string,
  source: JianpuPageSource = {},
): string {
  const sections = parseJianpuPageSections(text)
  const section = sections.find((item) => item.pageIndex === pageIndex) ?? sections[pageIndex]
  if (section) {
    section.pageIndex = pageIndex
    section.body = normalizeLineEndings(body)
    if (!section.inputFileName) section.inputFileName = source.inputFileName ?? ''
    return serializeJianpuPageSections(sections)
  }

  sections.push({
    pageIndex,
    inputFileName: source.inputFileName ?? '',
    body: normalizeLineEndings(body),
    markerLine: '',
    markerLineIndex: -1,
  })
  sections.sort((left, right) => left.pageIndex - right.pageIndex)
  return serializeJianpuPageSections(sections)
}

export function removeJianpuPageSection(text: string, pageIndex: number): string {
  if (!hasJianpuPageMarkers(text)) return pageIndex === 0 ? '' : text
  const sections = parseJianpuPageSections(text)
  const removeIndex = sections.findIndex((section) => section.pageIndex === pageIndex)
  const resolvedIndex = removeIndex >= 0 ? removeIndex : pageIndex
  if (resolvedIndex < 0 || resolvedIndex >= sections.length) return text
  sections.splice(resolvedIndex, 1)
  sections.forEach((section, index) => {
    section.pageIndex = index
  })
  return serializeJianpuPageSections(sections)
}
