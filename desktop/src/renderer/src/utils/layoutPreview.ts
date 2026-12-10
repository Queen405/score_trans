import type { JianpuLayoutConfig } from './jianpuLayout'

export interface LayoutPagePreview {
  drawing: string
  footerY: number
  features: string[]
  headerGap?: { headerBottomY: number; firstSystemTopY: number }
}

const marginFields = {
  top: 'jianpu_margin_top_mm',
  bottom: 'jianpu_margin_bottom_mm',
  left: 'jianpu_margin_left_mm',
  right: 'jianpu_margin_right_mm',
} as const

type MarginSide = keyof typeof marginFields
const marginSides = Object.keys(marginFields) as MarginSide[]

export interface LayoutPreviewGuides {
  margins: { active: MarginSide; values: Record<MarginSide, number> } | null
  footerProtectionY: number | null
  headerGap: (NonNullable<LayoutPagePreview['headerGap']> & { millimetres: number; leftMargin: number }) | null
}

export function layoutPreviewGuides(
  field: keyof JianpuLayoutConfig | null,
  config: JianpuLayoutConfig,
  page: LayoutPagePreview | null,
  hasCurrentFrame: boolean,
): LayoutPreviewGuides | null {
  const active = marginSides.find(side => marginFields[side] === field)
  const margins = active ? {
    active,
    values: {
      top: config.jianpu_margin_top_mm,
      bottom: config.jianpu_margin_bottom_mm,
      left: config.jianpu_margin_left_mm,
      right: config.jianpu_margin_right_mm,
    },
  } : null
  const footerProtectionY = field === 'jianpu_footer_protection_mm' ? page?.footerY ?? null : null
  const headerGap = field === 'jianpu_header_gap_mm' && hasCurrentFrame && page?.headerGap
    ? { ...page.headerGap, millimetres: config.jianpu_header_gap_mm, leftMargin: config.jianpu_margin_left_mm }
    : null
  return margins || footerProtectionY !== null || headerGap ? { margins, footerProtectionY, headerGap } : null
}

interface MarginGuideLine {
  side: MarginSide
  millimetres: number
  x1: number
  x2: number
  y1: number
  y2: number
}

export function layoutMarginLines(
  values: Record<MarginSide, number>, width: number, height: number,
): MarginGuideLine[] {
  // The renderer uses the A4 width to define a uniform scale on both axes.
  const perMillimetre = width / 210
  return marginSides.flatMap<MarginGuideLine>((side) => {
    const millimetres = values[side]
    if (!Number.isFinite(millimetres)) return []
    const inset = Math.max(0, millimetres * perMillimetre)
    if (side === 'top' || side === 'bottom') {
      const y = side === 'top' ? Math.min(inset, height) : Math.max(0, height - inset)
      return [{ side, millimetres, x1: 0, x2: width, y1: y, y2: y }]
    }
    const x = side === 'left' ? Math.min(inset, width) : Math.max(0, width - inset)
    return [{ side, millimetres, x1: x, x2: x, y1: 0, y2: height }]
  })
}

const rhythmGapFeatures = {
  jianpu_short_note_gap_percent: 'short-notes',
  jianpu_beat_gap_percent: 'beat-gaps',
} as const

export type RhythmGapSetting = keyof typeof rhythmGapFeatures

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
  ...rhythmGapFeatures,
  jianpu_break_beams_at_beat: 'beams',
}

export function disabledRhythmGaps(
  pages: readonly (LayoutPagePreview | null)[],
  pageCount: number,
): RhythmGapSetting[] {
  if (!pageCount || pages.length !== pageCount || pages.some((page) => !page)) return []
  return (Object.keys(rhythmGapFeatures) as RhythmGapSetting[]).filter((field) =>
    !pages.some((page) => page?.features.includes(rhythmGapFeatures[field])),
  )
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
