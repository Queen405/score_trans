import { chordBlockLineIndexes, findChordBlockRange, findLyricBlockRange, lyricBlockLineIndexes } from './jianpuSyntax'
import { PART_MARKER_PATTERN, normalizeLineEndings, tryParseJianpuPageMarker } from './jianpuPageSections'
import { createPartCounter, type MeasureSpan, type MeasureWalkLine } from './jianpuPartCounter'

export interface JianpuPageSummary {
  pageIndex: number
  pageNumber: number
  inputFileName: string
  firstMeasureNumber: number
  lastMeasureNumber: number | null
  measureCount: number
  markerLineIndex: number
}

// 4 字符可容纳 "1-3"、"10-"；gutter 宽度见 JianpuEditor（44px），更长截断为 n+。
const MAX_GUTTER_LABEL_LENGTH = 4

function formatGutterRange(first: number, last: number): string {
  if (first === last) return String(first)
  const label = `${first}-${last}`
  // 一行挤了太多小节时退化为 `n+`，避免撑破 gutter（宽度见 JianpuEditor）。
  return label.length > MAX_GUTTER_LABEL_LENGTH ? `${first}+` : label
}


/** 页码范围和行号栏共用一次计数。生效范围由编辑器的 computed 管理。 */
export function jianpuMeasureIndex(text: string, initialMeasureNumber = 1) {
  const normalized = normalizeLineEndings(text)
  const lines = normalized.split('\n')
  const lyricLines = lyricBlockLineIndexes(normalized)
  const chordLines = chordBlockLineIndexes(normalized)
  const lineResults: MeasureWalkLine[] = lines.map(() => ({
    firstMeasure: null,
    lastMeasure: null,
  }))

  const markers = lines.map(tryParseJianpuPageMarker)
  const pagePlan = markers.flatMap((marker, lineIndex) => marker ? [{ ...marker, lineIndex }] : [])
  if (!pagePlan.length) pagePlan.push({ lineIndex: -1, pageNumber: 1, inputFileName: '' })

  const pages: JianpuPageSummary[] = []
  const measureSpans: MeasureSpan[] = []
  let pageStart = Math.max(1, Math.trunc(initialMeasureNumber))
  for (const [index, page] of pagePlan.entries()) {
    // 首个分页标记之前的前缀归第一页。页内各声部共用起始号，按最长声部推进。
    const start = index === 0 ? 0 : page.lineIndex
    const end = pagePlan[index + 1]?.lineIndex ?? lines.length
    let count = 0
    let part = createPartCounter(pageStart, lineResults, measureSpans)
    for (let i = start; i < end; i++) {
      if (lyricLines.has(i) || chordLines.has(i) || markers[i]) continue
      if (PART_MARKER_PATTERN.test(lines[i])) {
        count = Math.max(count, part.finish())
        // 只用第一个有内容的声部建立歌词与物理小节的映射。
        part = createPartCounter(pageStart, lineResults, count > 0 ? null : measureSpans)
      } else {
        part.readLine(lines[i], i)
      }
    }
    count = Math.max(count, part.finish())
    pages.push({
      pageIndex: page.pageNumber - 1,
      pageNumber: page.pageNumber,
      inputFileName: page.inputFileName,
      firstMeasureNumber: pageStart,
      lastMeasureNumber: count ? pageStart + count - 1 : null,
      measureCount: count,
      markerLineIndex: page.lineIndex,
    })
    pageStart += count
  }

  const lyricRanges = lyricLineMeasureRanges(normalized)
  const chordRanges = blockLineMeasureRanges(normalized, findChordBlockRange(normalized))
  const labels = markers.map((marker, index) => {
    if (marker) return `P${marker.pageNumber}`

    if (lyricLines.has(index) || chordLines.has(index)) {
      // 歌词/和弦行：按物理小节线性映射到谱面小节，取 repeat 加权显示号。
      const range = (lyricLines.has(index) ? lyricRanges : chordRanges).get(index)
      const firstSpan = range ? measureSpans[range.first - 1] : undefined
      if (!range || !firstSpan) return ''
      // 歌词小节数超出谱面（非法文档）时截断到最后一个已映射小节。
      const lastSpan = measureSpans[Math.min(range.last, measureSpans.length) - 1]
      return formatGutterRange(firstSpan.first, lastSpan.last)
    }
    const info = lineResults[index]
    if (!info || info.firstMeasure === null || info.lastMeasure === null) return ''
    return formatGutterRange(info.firstMeasure, info.lastMeasure)
  })

  return { labels, pages }
}

/**
 * 歌词块每一行覆盖的歌词小节序号区间（1 起，线性计数）。
 *
 * 规则与后端 `_extract_lyric_blocks` 一致：`|` 划分小节（`&` 分流不占号、
 * 空段占号、全空白段不产生小节），换行等同空白。归属：闭合 `|` 所在行
 * 计入该小节；有内容的行同时计入其当前未闭合小节——跨行小节的每一行、
 * 不写 `|` 的整段歌词因此都能显示小节号。未闭合的块（非法文档）尽力扫到文末。
 */
function lyricLineMeasureRanges(
  text: string,
): Map<number, { first: number; last: number }> {
  return blockLineMeasureRanges(text, findLyricBlockRange(text))
}

function blockLineMeasureRanges(
  text: string,
  { start, end }: { start: number; end: number },
): Map<number, { first: number; last: number }> {
  const ranges = new Map<number, { first: number; last: number }>()
  if (start < 0) return ranges
  const limit = end < start ? text.length : end

  const attribute = (line: number, measure: number): void => {
    const entry = ranges.get(line)
    if (entry) entry.last = measure
    else ranges.set(line, { first: measure, last: measure })
  }

  let lineIndex = 0
  for (let index = 0; index < start; index += 1) {
    if (text[index] === '\n') lineIndex += 1
  }
  let measure = 1
  for (let index = start + 3; index < limit; index += 1) {
    const char = text[index]
    if (char === '\n') {
      lineIndex += 1
      continue
    }
    if (char === '|') {
      attribute(lineIndex, measure)
      measure += 1
      continue
    }
    if (char === ' ' || char === '\t' || char === '\r') continue
    // 任意非空白（含 `&`）都算内容，与后端 `strip()` 非空判定一致；
    // 内容行归属当前未闭合小节。
    attribute(lineIndex, measure)
  }
  return ranges
}
