import type { JianpuLayoutConfig } from './jianpuLayout'

export interface LayoutPagePreview {
  drawing: string
  marginY: number
  footerY: number
  features: string[]
}

export function readLayoutPagePreview(svg: SVGSVGElement): LayoutPagePreview | null {
  const drawing = svg.getAttribute('data-layout-drawing')
  const margin = svg.getAttribute('data-layout-margin-y')
  const footer = svg.getAttribute('data-layout-footer-y')
  if (!drawing || margin === null || footer === null) return null
  const marginY = Number(margin)
  const footerY = Number(footer)
  if (!Number.isFinite(marginY) || !Number.isFinite(footerY)) return null
  const features = (svg.getAttribute('data-layout-features') || '').split(' ').filter(Boolean)
  return { drawing, marginY, footerY, features }
}

const settingFeatures: Partial<Record<keyof JianpuLayoutConfig, string>> = {
  jianpu_system_gap_percent: 'systems',
  jianpu_system_gap_px: 'systems',
  jianpu_part_gap_percent: 'parts',
  jianpu_part_gap_px: 'parts',
  jianpu_voice_gap_percent: 'voices',
  jianpu_voice_gap_px: 'voices',
  jianpu_lyric_size_percent: 'lyrics',
  jianpu_lyric_note_gap_percent: 'lyrics',
  jianpu_lyric_note_gap_px: 'lyrics',
  jianpu_lyric_line_gap_percent: 'lyric-verses',
  jianpu_lyric_line_gap_px: 'lyric-verses',
  jianpu_short_note_gap_percent: 'short-notes',
  jianpu_beat_gap_percent: 'beat-gaps',
  jianpu_break_beams_at_beat: 'beams',
}

export function layoutPreviewEffect(
  field: keyof JianpuLayoutConfig,
  pageIndex: number,
  pages: (LayoutPagePreview | null)[],
  previous: (LayoutPagePreview | null)[],
) {
  const current = pages[pageIndex]
  if (!current) return null
  const feature = settingFeatures[field]
  const unavailable = feature && !current.features.includes(feature)
    ? { kind: 'inapplicable' as const, feature }
    : null
  if (previous.length && pages.every(Boolean) && previous.every(Boolean)) {
    const changedPages = pages.flatMap((page, index) => (
      page?.drawing === previous[index]?.drawing ? [] : [index + 1]
    ))
    if (changedPages.includes(pageIndex + 1)) return null
    if (pages.length !== previous.length) {
      return { kind: 'page-count' as const, count: pages.length }
    }
    if (changedPages.length) {
      return { kind: 'other-pages' as const, pages: changedPages }
    }
    return unavailable ?? { kind: 'unchanged' as const }
  }
  return unavailable
}
