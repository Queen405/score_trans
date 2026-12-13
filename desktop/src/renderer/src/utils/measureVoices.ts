import type { RenderPageMeasureBox } from '../models/types'
import { tokenizeJianpuLine } from './jianpuSyntax'

/** 同一份源小节可以有多个绘制位置。只在同一源页、同一小节和同一区间内联动。 */
export function measureRows<T extends RenderPageMeasureBox>(boxes: readonly T[], box: T): T[] {
  const current = boxes.find(b => b.part_index === box.part_index && b.index === box.index)
  if (!current || current.source_start == null || current.source_end == null) return [box]
  return boxes.filter(b => b.source_page_index === current.source_page_index && b.index === current.index
    && b.source_start === current.source_start && b.source_end === current.source_end)
    .sort((a, b) => a.part_index - b.part_index)
}

/** 通过语法分词跳过注释、歌词和标记里的分隔符，偏移与 textarea 一样按 UTF-16 计。 */
function* measureTokens(text: string) {
  let offset = 0
  for (const line of text.split('\n')) {
    for (const token of tokenizeJianpuLine(line)) {
      const start = offset
      offset += token.text.length
      if (token.type !== 'comment' && token.text.trim()) yield { ...token, start, end: offset }
    }
    offset++
  }
}

export function voiceSelection(text: string, row: number): { start: number; end: number } {
  let lane = 0
  let selection: { start: number; end: number } | undefined
  for (const token of measureTokens(text)) {
    if (token.type === 'barline') {
      if (token.text === '&') lane++
      else if (token.text !== '|:') return selection ?? { start: token.start, end: token.start }
    } else if (lane === row) {
      selection = { start: selection?.start ?? token.start, end: token.end }
    }
  }
  return selection ?? { start: text.length, end: text.length }
}
