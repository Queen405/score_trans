import { guide as zh } from '../../i18n/locales/zh-CN/syntax'
import { guide as en } from '../../i18n/locales/en-US/syntax'
import {
  chapters, examples, referenceGroups, referenceNotation,
  type EntryId, type SyntaxExample,
} from './catalog'

export type GuideMessages = typeof zh
export const messages = { 'zh-CN': zh, 'en-US': en }
export const chapterPages = ['metadata', 'notes', 'duration', 'measures', 'expression', 'lyrics', 'tech'] as const
export type GuidePage = typeof chapterPages[number] | 'start' | 'ref'
export type GroupId = keyof GuideMessages['sections']
export type GuideGroup = { id: GroupId; ids: readonly EntryId[] }

const profiles = ['general', 'erhu', 'ruan', 'guzheng'] as const
const reference: GuideGroup[] = Object.entries(referenceGroups)
  .map(([id, ids]) => ({ id: id as GroupId, ids }))
const techniques = profiles.map(id => ({ id, ids: chapters[id] }))

export function groupsFor(page: GuidePage): GuideGroup[] {
  if (page === 'start') return []
  if (page === 'ref') return reference
  if (page === 'tech') return techniques
  return [{ id: page, ids: chapters[page] }]
}

const destinations = new Map<EntryId, { page: GuidePage; group: GuideGroup }>()
for (const page of ['ref', ...chapterPages] as const) {
  for (const group of groupsFor(page)) {
    for (const id of group.ids) destinations.set(id, { page, group })
  }
}

export function pageFor(id: EntryId, current: GuidePage): GuidePage {
  if (id === 'quickStart') return 'start'
  if (groupsFor(current).some(g => g.ids.includes(id))) return current
  return destinations.get(id)!.page
}

export function guideEntry(id: EntryId, language: keyof typeof messages, quick = false) {
  const item: SyntaxExample = examples[id]
  const local = (v: SyntaxExample['notation']) => typeof v === 'string' ? v : v[language === 'zh-CN' ? 0 : 1]
  const [name, summary, description] = messages[language].entries[id]
  const destination = destinations.get(id)
  return {
    id, name, summary, description,
    example: local(item.example),
    notation: local((quick && referenceNotation[id]) || item.notation).replace(/\s+/g, ' '),
    profile: destination?.page === 'tech' ? messages[language].sections[destination.group.id] : '',
    header: item.header,
    silent: !!item.silent,
  }
}

export type GuideEntry = ReturnType<typeof guideEntry>

const related: Partial<Record<EntryId, EntryId[]>> = {
  quickStart: ['keySignature', 'timeSignature', 'tempo', 'half', 'lyricsBlock'],
  slur: ['tie', 'triplet', 'dotsDashes'],
  tie: ['slur', 'dash', 'dotsDashes'],
  notesRests: ['multirest', 'octaves', 'accidentals'],
  multirest: ['rest', 'measureRest', 'repeatMeasure'],
  octaves: ['notesRests', 'accidentals', 'microtones'],
  tuplets: ['triplet', 'quadruplet', 'tupletLength'],
  tupletLength: ['tuplets', 'fraction', 'tupletDuration'],
  chord: ['chordDuration', 'voices', 'arpeggios'],
  lyricsBlock: ['alignment', 'verses', 'lyricDuration'],
  degrees: ['octaveUp', 'octaveDown', 'rest'],
  dot: ['dash', 'tie', 'eighth'],
  triplet: ['spacedTuplet', 'tupletDuration', 'fraction'],
  endings: ['repeat', 'closedEnding', 'openEnding'],
  arpeggios: ['chord', 'chordDuration', 'stacked'],
}

export function relatedEntries(id: EntryId): EntryId[] {
  if (related[id]) return related[id]
  const ids = destinations.get(id)!.group.ids
  const center = ids.indexOf(id)
  return ids.filter(other => other !== id)
    .sort((a, b) => Math.abs(ids.indexOf(a) - center) - Math.abs(ids.indexOf(b) - center))
    .slice(0, 3)
}

const normalize = (s: string) => s.replace(/[「」]/g, '').toLowerCase().trim()
const index = (Object.keys(examples) as EntryId[]).map(id => {
  const original: SyntaxExample = examples[id]
  const names: string[] = []
  const summaries = [...original.keywords ?? []]
  const descriptions: string[] = []
  for (const language of ['zh-CN', 'en-US'] as const) {
    const entry = guideEntry(id, language)
    names.push(entry.name, entry.notation, guideEntry(id, language, true).notation)
    summaries.push(entry.summary, entry.profile)
    descriptions.push(entry.description, entry.example)
  }
  return { id, names: names.map(normalize), summaries: summaries.map(normalize), descriptions: descriptions.map(normalize) }
})

// Search the two languages together. Reused quick-reference entries appear only once.
export function searchGuide(query: string, current: GuidePage): GuideGroup[] {
  const needle = normalize(query)
  if (!needle) return groupsFor(current)
  const results = new Map<GuidePage, { id: EntryId; rank: number }[]>()
  const matches = (s: string) => s.includes(needle)
  for (const entry of index) {
    const rank = entry.names.includes(needle) ? 0 : entry.names.some(matches) ? 1
      : entry.summaries.some(matches) ? 2 : entry.descriptions.some(matches) ? 3 : -1
    if (rank < 0) continue
    const page = pageFor(entry.id, current)
    const group = results.get(page) ?? []
    group.push({ id: entry.id, rank })
    results.set(page, group)
  }
  return Array.from(results, ([id, rows]) => {
    rows.sort((a, b) => a.rank - b.rank)
    return { id, ids: rows.map(r => r.id), rank: rows[0].rank }
  }).sort((a, b) => a.rank - b.rank || Number(b.id === current) - Number(a.id === current))
}

export function panelSizes(
  width: number, windowWidth: number, showNav: boolean, showDetails: boolean,
  preferred: { nav?: number; info?: number },
) {
  const drawer = windowWidth <= 1050
  const overlay = windowWidth <= 780
  const clamp = (v: number, min: number, max: number) => Math.min(max, Math.max(min, Math.round(v)))
  const defaultNav = overlay ? 246 : windowWidth <= 1250 ? 184 : clamp(windowWidth * 0.142, 200, 244)
  const defaultInfo = drawer ? 373 : windowWidth <= 1250 ? 318 : clamp(windowWidth * 0.24, 332, 416)
  const room = width - 480
  const navMin = 180
  const infoMin = 274
  const fixedInfo = !drawer && showDetails
  const navLimit = overlay ? Math.floor(width * 0.9) : room - (fixedInfo ? infoMin : 0)
  const navMax = Math.max(navMin, Math.min(400, navLimit))
  const nav = clamp(preferred.nav ?? defaultNav, navMin, navMax)
  const workWidth = width - (!overlay && showNav ? nav : 0)
  const infoMax = Math.max(infoMin, Math.min(720, drawer ? Math.floor(workWidth * 0.97) : workWidth - 480))
  const info = clamp(preferred.info ?? defaultInfo, infoMin, infoMax)
  return {
    nav: { width: nav, min: navMin, max: fixedInfo ? Math.max(navMin, Math.min(navMax, room - info)) : navMax },
    info: { width: info, min: infoMin, max: infoMax },
  }
}
