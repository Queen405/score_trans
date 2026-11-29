import type { A4LayoutRequest } from '../models/types'

export type JianpuLayoutConfig = Required<A4LayoutRequest>

export function jianpuLayoutKey(
  contentScalePercent: number,
  systemGapPercent: number,
  shortNoteGapPercent: number,
  beatGapPercent: number,
  breakBeamsAtBeat: boolean,
  measuresPerSystem: 0 | 3 | 4 | 5 | 6 | 7 | 8,
  layoutExtras = '',
): string {
  const base = `${contentScalePercent}:${systemGapPercent}:${shortNoteGapPercent}:${beatGapPercent}:${breakBeamsAtBeat ? 1 : 0}:${measuresPerSystem || 'a'}`
  return layoutExtras ? `${base}:${layoutExtras}` : base
}

export function isRenderLayoutStale(renderLayoutKey: string, currentLayoutKey: string): boolean {
  return renderLayoutKey !== currentLayoutKey
}


export function cloneJianpuLayoutConfig(
  config: JianpuLayoutConfig,
): JianpuLayoutConfig {
  return { ...config, jianpu_balance_systems: config.jianpu_balance_systems ?? true }
}

export function resolveJianpuLayoutConfig(
  globalConfig: JianpuLayoutConfig,
  override: JianpuLayoutConfig | null | undefined,
): JianpuLayoutConfig {
  return cloneJianpuLayoutConfig(override ?? globalConfig)
}

export function jianpuLayoutConfigKey(config: JianpuLayoutConfig): string {
  return jianpuLayoutKey(
    config.jianpu_content_scale_percent,
    config.jianpu_system_gap_percent,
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
      config.jianpu_part_gap_percent,
      config.jianpu_voice_gap_percent,
      config.jianpu_lyric_line_gap_percent,
      config.jianpu_lyric_note_gap_percent,
    ].join(':') + (config.jianpu_balance_systems === false ? ':precise' : ''),
  )
}
