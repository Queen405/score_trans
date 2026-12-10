import type { A4LayoutRequest } from '../models/types'

const legacyGapPercentFields = {
  jianpu_system_gap_px: 'jianpu_system_gap_percent',
  jianpu_part_gap_px: 'jianpu_part_gap_percent',
  jianpu_voice_gap_px: 'jianpu_voice_gap_percent',
  jianpu_lyric_line_gap_px: 'jianpu_lyric_line_gap_percent',
  jianpu_lyric_note_gap_px: 'jianpu_lyric_note_gap_percent',
} as const

export type JianpuGapPixelField = keyof typeof legacyGapPercentFields
export type JianpuGapPixels = Partial<Record<JianpuGapPixelField, number>>
export type JianpuNoteFont = NonNullable<A4LayoutRequest['jianpu_note_font']>
export const defaultJianpuNoteFont: JianpuNoteFont = 'arial'
export const minJianpuNoteWeight = 400
export const maxJianpuNoteWeight = 700
export const defaultJianpuNoteWeight = maxJianpuNoteWeight
export type JianpuLayoutConfig = Required<Omit<A4LayoutRequest,
  JianpuGapPixelField | 'jianpu_note_weight' | 'jianpu_note_bold'>> & JianpuGapPixels & { jianpu_note_weight: number }
type StoredJianpuLayoutConfig = Omit<JianpuLayoutConfig, 'jianpu_note_font' | 'jianpu_note_weight'>
  & Pick<A4LayoutRequest, 'jianpu_note_font' | 'jianpu_note_weight' | 'jianpu_note_bold'>

export function legacyJianpuNoteWeight(font: JianpuNoteFont, bold = true): number {
  if (!bold) return minJianpuNoteWeight
  return font === 'noto-serif' ? 550 : defaultJianpuNoteWeight
}

const gapPixelFields = Object.keys(legacyGapPercentFields) as JianpuGapPixelField[]
export const maxGapPixels = 50
const cssPixelsPerMillimetre = 96 / 25.4
const pageUnitsPerMillimetre = 1240 / 210

export function pickJianpuGapPixels(source: Partial<Record<JianpuGapPixelField, number | null>>): JianpuGapPixels {
  const pixels: JianpuGapPixels = {}
  for (const field of gapPixelFields) {
    const value = source[field]
    if (value != null) pixels[field] = value
  }
  return pixels
}

export function jianpuGapPixels(config: JianpuLayoutConfig, field: JianpuGapPixelField): number {
  const pixels = config[field]
  if (pixels !== undefined) return pixels
  const ratio = config[legacyGapPercentFields[field]] / 100
  if (config.jianpu_measures_per_system) {
    switch (field) {
      case 'jianpu_system_gap_px':
      case 'jianpu_part_gap_px':
        return Math.round(4 * ratio * cssPixelsPerMillimetre * 100) / 100
      case 'jianpu_voice_gap_px':
        return Math.round(4 * (ratio - 0.5) * cssPixelsPerMillimetre * 100) / 100
    }
  }
  const legacyBase = {
    jianpu_system_gap_px: 12,
    jianpu_part_gap_px: 24,
    jianpu_voice_gap_px: 32,
    jianpu_lyric_line_gap_px: 8,
    jianpu_lyric_note_gap_px: 6,
  }
  const mm = legacyBase[field] * ratio * config.jianpu_content_scale_percent / 100 / pageUnitsPerMillimetre
  return Math.round(mm * cssPixelsPerMillimetre * 100) / 100
}

export function jianpuLayoutKey(
  contentScalePercent: number,
  systemGap: number | string,
  shortNoteGapPercent: number,
  beatGapPercent: number,
  breakBeamsAtBeat: boolean,
  measuresPerSystem: 0 | 3 | 4 | 5 | 6 | 7 | 8,
  layoutExtras = '',
): string {
  const base = `${contentScalePercent}:${systemGap}:${shortNoteGapPercent}:${beatGapPercent}:${breakBeamsAtBeat ? 1 : 0}:${measuresPerSystem || 'a'}`
  return layoutExtras ? `${base}:${layoutExtras}` : base
}

export function isRenderLayoutStale(renderLayoutKey: string, currentLayoutKey: string): boolean {
  return renderLayoutKey !== currentLayoutKey
}


export function cloneJianpuLayoutConfig(
  config: StoredJianpuLayoutConfig,
): JianpuLayoutConfig {
  const { jianpu_note_bold: bold, ...layout } = config
  const font = layout.jianpu_note_font ?? defaultJianpuNoteFont
  const copy = {
    ...layout,
    jianpu_balance_systems: layout.jianpu_balance_systems ?? true,
    jianpu_note_font: font,
    jianpu_note_weight: layout.jianpu_note_weight ?? legacyJianpuNoteWeight(font, bold),
  }
  for (const field of gapPixelFields) {
    if (copy[field] == null) delete copy[field]
  }
  return copy
}

export function resolveJianpuLayoutConfig(
  globalConfig: JianpuLayoutConfig,
  override: StoredJianpuLayoutConfig | null | undefined,
): JianpuLayoutConfig {
  if (!override) return cloneJianpuLayoutConfig(globalConfig)
  const font = override.jianpu_note_font ?? globalConfig.jianpu_note_font
  return cloneJianpuLayoutConfig({
    ...override,
    jianpu_note_font: font,
    jianpu_note_weight: override.jianpu_note_weight ?? (override.jianpu_note_bold == null
      ? globalConfig.jianpu_note_weight
      : legacyJianpuNoteWeight(font, override.jianpu_note_bold)),
  })
}

export function jianpuLayoutConfigKey(config: JianpuLayoutConfig): string {
  const weightSuffix = config.jianpu_note_weight === legacyJianpuNoteWeight(config.jianpu_note_font)
    ? ''
    : config.jianpu_note_weight === minJianpuNoteWeight
      ? ':note-regular'
      : `:note-weight-${config.jianpu_note_weight}`
  function gapToken(field: JianpuGapPixelField): string | number {
    const pixels = config[field]
    const percent = config[legacyGapPercentFields[field]]
    if (pixels == null) return percent
    const token = `px${Math.round(pixels * 100)}`
    return field === 'jianpu_lyric_line_gap_px' || field === 'jianpu_lyric_note_gap_px'
      ? `${token}~${percent}`
      : token
  }
  return jianpuLayoutKey(
    config.jianpu_content_scale_percent,
    gapToken('jianpu_system_gap_px'),
    config.jianpu_short_note_gap_percent,
    config.jianpu_beat_gap_percent,
    config.jianpu_break_beams_at_beat,
    config.jianpu_measures_per_system,
    [
      config.jianpu_margin_top_mm,
      config.jianpu_margin_bottom_mm,
      config.jianpu_margin_left_mm,
      config.jianpu_margin_right_mm,
      config.jianpu_header_gap_mm,
      config.jianpu_footer_protection_mm,
      config.jianpu_note_size_percent,
      config.jianpu_lyric_size_percent,
      config.jianpu_title_size_percent,
      config.jianpu_annotation_size_percent,
      gapToken('jianpu_part_gap_px'),
      gapToken('jianpu_voice_gap_px'),
      gapToken('jianpu_lyric_line_gap_px'),
      gapToken('jianpu_lyric_note_gap_px'),
    ].join(':')
      + (config.jianpu_balance_systems === false ? ':precise' : '')
      + (config.jianpu_note_font && config.jianpu_note_font !== 'arimo' ? ':font-' + config.jianpu_note_font : '')
      + weightSuffix,
  )
}
