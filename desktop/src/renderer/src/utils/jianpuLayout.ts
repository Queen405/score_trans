import type { BatchRenderRequest, A4LayoutRequest, AccidentalMode, TargetKey, MeasureNumberMode, PolyphonyMode } from '../models/types'

const gapPercentFields = {
  jianpu_system_gap_px: 'jianpu_system_gap_percent',
  jianpu_part_gap_px: 'jianpu_part_gap_percent',
  jianpu_voice_gap_px: 'jianpu_voice_gap_percent',
  jianpu_lyric_line_gap_px: 'jianpu_lyric_line_gap_percent',
  jianpu_lyric_note_gap_px: 'jianpu_lyric_note_gap_percent',
} as const

export type JianpuGapPixelField = keyof typeof gapPercentFields
export type JianpuGapPixels = Partial<Record<JianpuGapPixelField, number>>
export type JianpuNoteFont = NonNullable<A4LayoutRequest['jianpu_note_font']>
export const defaultJianpuNoteFont: JianpuNoteFont = 'arial'
export const minJianpuNoteWeight = 400
export const maxJianpuNoteWeight = 700
export const defaultJianpuNoteWeight = maxJianpuNoteWeight
export type JianpuLayoutConfig = Required<Omit<A4LayoutRequest,
  JianpuGapPixelField | 'jianpu_note_weight'>> & JianpuGapPixels & { jianpu_note_weight: number }
type StoredJianpuLayoutConfig = Omit<JianpuLayoutConfig, 'jianpu_note_font' | 'jianpu_note_weight'>
  & Pick<A4LayoutRequest, 'jianpu_note_font' | 'jianpu_note_weight'>

const gapPixelFields = Object.keys(gapPercentFields) as JianpuGapPixelField[]
export const maxGapPixels = 50
const cssPixelsPerMillimetre = 96 / 25.4
const pageUnitsPerMillimetre = 1240 / 210
// 与后端 BASE_CONTENT_SCALE_PERCENT 一致。独立控件始终显示 100% 下的基础尺寸。
const baseContentScalePercent = 88
const millimetresPerUnit = baseContentScalePercent / 100 / pageUnitsPerMillimetre
const pointsPerMillimetre = 72 / 25.4

export const jianpuDistanceFields = {
  jianpu_note_size_percent: { min: 70, max: 140, unit: 'pt' },
  jianpu_lyric_size_percent: { min: 60, max: 150, unit: 'pt' },
  jianpu_title_size_percent: { min: 60, max: 160, unit: 'pt' },
  jianpu_annotation_size_percent: { min: 60, max: 150, unit: 'pt' },
  jianpu_short_note_gap_percent: { min: 20, max: 180, unit: 'px' },
  jianpu_beat_gap_percent: { min: 0, max: 200, unit: 'px' },
} as const

export type JianpuDistanceField = keyof typeof jianpuDistanceFields
const fixedSpacingDensity: Partial<Record<JianpuLayoutConfig['jianpu_measures_per_system'], number>> = {
  6: 0.85, 7: 0.70, 8: 0.40,
}

function referenceDistance(config: JianpuLayoutConfig, field: JianpuDistanceField): number {
  // Match PublicationStyle and _a4_renderer. The final SVG scales all page units by content scale.
  const pointsPerUnit = millimetresPerUnit * pointsPerMillimetre
  switch (field) {
    case 'jianpu_note_size_percent': return 32 * pointsPerUnit
    case 'jianpu_lyric_size_percent': return 22 * pointsPerUnit
    case 'jianpu_title_size_percent': return 50 * pointsPerUnit
    case 'jianpu_annotation_size_percent': return 15 * pointsPerUnit
    default: {
      const density = fixedSpacingDensity[config.jianpu_measures_per_system] ?? 1
      const pixelsPerUnit = millimetresPerUnit * cssPixelsPerMillimetre * density
      if (field === 'jianpu_short_note_gap_percent') {
        return 28 * (config.jianpu_note_size_percent / 100) * pixelsPerUnit * density
      }
      return 13 * pixelsPerUnit * (config.jianpu_measures_per_system ? 0.5 : 1)
    }
  }
}

export function jianpuLayoutDistance(
  config: JianpuLayoutConfig,
  field: JianpuDistanceField,
  percent = config[field],
) {
  const { min, max, unit } = jianpuDistanceFields[field]
  const reference = referenceDistance(config, field)
  const distance = (percent: number) => Math.round(reference * percent) / 100
  return { min: distance(min), max: distance(max), value: distance(percent), step: Math.ceil(reference) / 100, unit }
}

export function jianpuPercentFromDistance(config: JianpuLayoutConfig, field: JianpuDistanceField, distance: number): number {
  const { min, max } = jianpuDistanceFields[field]
  return Math.max(min, Math.min(max, Math.round(distance / referenceDistance(config, field) * 100)))
}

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
  const ratio = config[gapPercentFields[field]] / 100
  if (config.jianpu_measures_per_system) {
    switch (field) {
      case 'jianpu_system_gap_px':
      case 'jianpu_part_gap_px':
        return Math.round(4 * ratio * cssPixelsPerMillimetre * 100) / 100
      case 'jianpu_voice_gap_px':
        return Math.round(4 * (ratio - 0.5) * cssPixelsPerMillimetre * 100) / 100
    }
  }
  const gapUnits = {
    jianpu_system_gap_px: 12,
    jianpu_part_gap_px: 24,
    jianpu_voice_gap_px: 32,
    // 与后端 PublicationStyle.lyric_verse_clearance / lyric_clearance 基准一致
    jianpu_lyric_line_gap_px: 13,
    jianpu_lyric_note_gap_px: 22,
  }
  const mm = gapUnits[field] * ratio * millimetresPerUnit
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
  const scaleKey = contentScalePercent === 100 ? baseContentScalePercent : `s${contentScalePercent}`
  const base = `${scaleKey}:${systemGap}:${shortNoteGapPercent}:${beatGapPercent}:${breakBeamsAtBeat ? 1 : 0}:${measuresPerSystem || 'a'}`
  return layoutExtras ? `${base}:${layoutExtras}` : base
}

export function isRenderLayoutStale(renderLayoutKey: string, currentLayoutKey: string): boolean {
  return renderLayoutKey !== currentLayoutKey
}


export function cloneJianpuLayoutConfig(
  config: StoredJianpuLayoutConfig,
): JianpuLayoutConfig {
  const font = config.jianpu_note_font ?? defaultJianpuNoteFont
  const copy = {
    ...config,
    jianpu_balance_systems: config.jianpu_balance_systems ?? true,
    jianpu_page_fill_percent: config.jianpu_page_fill_percent ?? 90,
    jianpu_note_font: font,
    jianpu_note_weight: config.jianpu_note_weight ?? defaultJianpuNoteWeight,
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
    jianpu_note_weight: override.jianpu_note_weight ?? globalConfig.jianpu_note_weight,
  })
}

export function jianpuLayoutConfigKey(config: JianpuLayoutConfig): string {
  const weightSuffix = config.jianpu_note_weight === defaultJianpuNoteWeight && config.jianpu_note_font !== 'noto-serif'
    ? ''
    : config.jianpu_note_weight === minJianpuNoteWeight
      ? ':note-regular'
      : `:note-weight-${config.jianpu_note_weight}`
  function gapToken(field: JianpuGapPixelField): string | number {
    const pixels = config[field]
    const percent = config[gapPercentFields[field]]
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
    ].map(value => typeof value === 'number' ? decimalToken(value) : value).join(':')
      + (config.jianpu_balance_systems === false ? ':precise' : '')
      + (config.jianpu_balance_systems !== false && (config.jianpu_page_fill_percent ?? 90) !== 90 ? ':fill' + config.jianpu_page_fill_percent : '')
      + (config.jianpu_note_font && config.jianpu_note_font !== 'arimo' ? ':font-' + config.jianpu_note_font : '')
      + weightSuffix,
  )
}

/** 小于百万分之一的边距也使用普通十进制，与 Python 保留同样的有效位。 */
function decimalToken(value: number): string {
  const [mantissa, exponent] = String(value).split('e-')
  return exponent ? '0.' + '0'.repeat(Number(exponent) - 1) + mantissa.replace('.', '') : mantissa
}

interface PublicationSettings {
  targetKey: TargetKey
  accidentalMode: AccidentalMode
  polyphonyMode: PolyphonyMode
  measureNumberMode: MeasureNumberMode
}

export function publicationNotation(settings: PublicationSettings) {
  return {
    target_key: settings.targetKey,
    accidental_mode: settings.accidentalMode,
    polyphony_mode: settings.polyphonyMode,
    measure_number_mode: settings.measureNumberMode,
  }
}

export function previewPublicationKey(request: BatchRenderRequest): string {
  return publicationKey(request as JianpuLayoutConfig, {
    targetKey: request.target_key ?? 'auto',
    accidentalMode: request.accidental_mode ?? 'auto',
    polyphonyMode: request.polyphony_mode ?? 'auto',
    measureNumberMode: request.measure_number_mode ?? 'all',
  }, request.initial_measure_number ?? 1)
}

/** 版式相同的两张谱仍可能有不同的小节号和调号。历史与导出按实际输出选项复用。 */
export function publicationKey(
  layout: JianpuLayoutConfig, settings: PublicationSettings, initialMeasureNumber: number,
): string {
  return JSON.stringify([
    jianpuLayoutConfigKey(layout),
    settings.targetKey, settings.accidentalMode, settings.measureNumberMode, settings.polyphonyMode,
    Math.max(1, Math.trunc(initialMeasureNumber || 1)),
  ])
}
