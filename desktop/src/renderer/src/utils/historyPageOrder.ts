import type { TaskPage } from '../models/workspace'
import { reconcileTextAnchors } from './textAnchorTracking'
import type { HistoryPage } from '../models/types'
import {
  composeJianpuPageText, parseJianpuPageSections, serializeJianpuPageSections,
  splitInlineComment, type JianpuPageSection,
} from './jianpuPageSections'

type Page = Pick<HistoryPage, 'id' | 'input_file_name' | 'jianpu_text' | 'status'>
type State = { tempo: string; key: string; meter: string }
const initial = (): State => ({ tempo: 'tempo=120', key: '1=C', meter: '4/4' })
const titleLine = /^\s*title\s*=/i

function align(pages: Page[], text: string) {
  const sections = parseJianpuPageSections(text)
  if (sections.some((s, i) => s.pageIndex !== i)) return null
  if (sections.length === pages.length) return sections
  // 识别失败时，历史正文可能没有失败页的分页行。仅补能唯一确认的空位。
  const aligned = pages.map((page, pageIndex) => ({
    pageIndex, inputFileName: page.input_file_name, markerLine: '', markerLineIndex: -1, body: '',
  }))
  const filled = new Set<number>()
  for (const section of sections) {
    const i = pages.findIndex(p => p.input_file_name === section.inputFileName)
    if (!section.inputFileName || i < 0 || filled.has(i)
      || pages.some((p, j) => j !== i && p.input_file_name === section.inputFileName)) return null
    filled.add(i)
    aligned[i] = section
  }
  return pages.every((p, i) => filled.has(i) || p.status === 'failed' || !p.jianpu_text.trim()) ? aligned : null
}

function declaration(token: string): keyof State | null {
  if (/^tempo\s*=\s*\d+$/i.test(token)) return 'tempo'
  if (/^1\s*=\s*[A-G][#b]?$/.test(token)) return 'key'
  if (/^\d+\/\d+$/.test(token)) return 'meter'
  return null
}

function inspect(body: string, state: State) {
  const inherited = { ...state }
  const explicit = new Set<keyof State>()
  let music = false
  let lyrics = false
  let chords = false
  for (const line of body.split('\n')) {
    const code = splitInlineComment(line).trim()
    if (lyrics || code.startsWith('/L:')) {
      lyrics = !code.endsWith('/')
      continue
    }
    if (chords || code.startsWith('/C:')) {
      chords = !code.endsWith('/')
      continue
    }
    if (!code || /^(title|instrument)\s*=/i.test(code)) continue
    for (const token of code.match(/(?:tempo|1)\s*=\s*[^\s|]+|[^\s|]+/gi) ?? []) {
      const key = declaration(token)
      if (!key) {
        music = true
        continue
      }
      if (!music) explicit.add(key)
      state[key] = token.replace(/\s/g, '')
    }
  }
  return { inherited, explicit, music }
}

function insertHeader(body: string, header: string[]) {
  if (!header.length) return body
  const lines = body.split('\n')
  const first = lines.findIndex(line => line.trim() && !line.trim().startsWith('//'))
  lines.splice(first < 0 ? 0 : first, 0, ...header)
  return lines.join('\n')
}

function replaceTitle(body: string, oldTitle?: string, newTitle?: string) {
  if (!oldTitle) return newTitle ? insertHeader(body, [newTitle]) : body
  const lines = body.split('\n')
  lines.splice(lines.indexOf(oldTitle), 1, ...(newTitle ? [newTitle] : []))
  return lines.join('\n')
}

function preserveHeaders(original: JianpuPageSection[], order: number[]) {
  const previous = initial()
  const contexts = original.map(s => inspect(s.body, previous))
  const titlePage = contexts.findIndex(c => c.music)
  const first = order.find(i => contexts[i]!.music)
  const title = original[titlePage]?.body.split('\n').find(line => titleLine.test(line))
  const destinationTitle = original[first ?? -1]?.body.split('\n').find(line => titleLine.test(line))
  const current = initial()
  return order.map((i, pageIndex) => {
    const context = contexts[i]!
    const header: string[] = []
    let body = original[i]!.body
    if (first !== undefined && titlePage !== first) {
      if (i === titlePage) body = replaceTitle(body, title, destinationTitle)
      if (i === first) body = replaceTitle(body, destinationTitle, title)
    }
    if (context.music) {
      for (const key of ['tempo', 'key', 'meter'] as const) {
        if (!context.explicit.has(key) && context.inherited[key] !== current[key]) header.push(context.inherited[key])
      }
    }
    body = insertHeader(body, header)
    inspect(body, current)
    return { ...original[i]!, body, pageIndex }
  })
}

export function planPageOrder(pages: Page[], text: string, order: number[], draft = false) {
  let sections
  try {
    const empty = !text.trim() || (!draft && parseJianpuPageSections(text).every(s => !s.body.trim()))
    sections = empty ? parseJianpuPageSections(composeJianpuPageText(pages.map(p => ({
      inputFileName: p.input_file_name, jianpuText: draft ? '' : p.jianpu_text,
    })))) : align(pages, text)
  } catch {
    return null
  }
  if (!sections || sections.length !== pages.length) return null
  const sorted = preserveHeaders(sections, order)
  return {
    jianpu_text: serializeJianpuPageSections(sorted),
    pages: sorted.map((s, i) => ({ page_id: pages[order[i]!]!.id, jianpu_text: s.body })),
  }
}


export function orderedSourcePages(pages: TaskPage[], ids: number[], updates: { jianpuText: string }[], pending: string[]) {
  const byId = new Map(pages.map(page => [page.historyPageId, page]))
  if (new Set(ids).size !== ids.length || pages.length !== ids.length || ids.some(id => !byId.has(id))) return null
  return ids.map((id, i) => {
    const page = byId.get(id)!
    const body = updates[i]!.jianpuText
    if (pending.includes(page.id) || body === page.jianpuText) return page
    const anchors = page.textAnchorBaselineAnchors.length
      ? reconcileTextAnchors(page.textAnchorBaselineText, body, page.textAnchorBaselineAnchors, page.textAnchors).anchors
      : page.textAnchors
    return { ...page, textAnchors: anchors, jianpuText: body }
  })
}
