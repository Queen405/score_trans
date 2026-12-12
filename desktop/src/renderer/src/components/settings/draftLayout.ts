import type { SettingsDraft } from '../../stores/settings'
import { pickJianpuGapPixels, type JianpuLayoutConfig } from '../../utils/jianpuLayout'

export function draftLayout(draft: SettingsDraft): JianpuLayoutConfig {
  return {
    ...draft.jianpuGapPixels,
    jianpu_content_scale_percent: draft.jianpuContentScalePercent,
    jianpu_system_gap_percent: draft.jianpuSystemGapPercent,
    jianpu_short_note_gap_percent: draft.jianpuShortNoteGapPercent,
    jianpu_beat_gap_percent: draft.jianpuBeatGapPercent,
    jianpu_break_beams_at_beat: draft.jianpuBreakBeamsAtBeat,
    jianpu_balance_systems: draft.jianpuBalanceSystems,
    jianpu_measures_per_system: draft.jianpuMeasuresPerSystem,
    jianpu_margin_top_mm: draft.jianpuMarginTopMm,
    jianpu_margin_bottom_mm: draft.jianpuMarginBottomMm,
    jianpu_margin_left_mm: draft.jianpuMarginLeftMm,
    jianpu_margin_right_mm: draft.jianpuMarginRightMm,
    jianpu_header_gap_mm: draft.jianpuHeaderGapMm,
    jianpu_footer_protection_mm: draft.jianpuFooterProtectionMm,
    jianpu_note_font: draft.jianpuNoteFont,
    jianpu_note_weight: draft.jianpuNoteWeight,
    jianpu_note_size_percent: draft.jianpuNoteSizePercent,
    jianpu_lyric_size_percent: draft.jianpuLyricSizePercent,
    jianpu_title_size_percent: draft.jianpuTitleSizePercent,
    jianpu_annotation_size_percent: draft.jianpuAnnotationSizePercent,
    jianpu_part_gap_percent: draft.jianpuPartGapPercent,
    jianpu_voice_gap_percent: draft.jianpuVoiceGapPercent,
    jianpu_lyric_line_gap_percent: draft.jianpuLyricLineGapPercent,
    jianpu_lyric_note_gap_percent: draft.jianpuLyricNoteGapPercent,
  }
}

export function applyDraftLayout(draft: SettingsDraft, value: JianpuLayoutConfig) {
  draft.jianpuGapPixels = pickJianpuGapPixels(value)
  draft.jianpuContentScalePercent = value.jianpu_content_scale_percent
  draft.jianpuSystemGapPercent = value.jianpu_system_gap_percent
  draft.jianpuShortNoteGapPercent = value.jianpu_short_note_gap_percent
  draft.jianpuBeatGapPercent = value.jianpu_beat_gap_percent
  draft.jianpuBreakBeamsAtBeat = value.jianpu_break_beams_at_beat
  draft.jianpuBalanceSystems = value.jianpu_balance_systems
  draft.jianpuMeasuresPerSystem = value.jianpu_measures_per_system
  draft.jianpuMarginTopMm = value.jianpu_margin_top_mm
  draft.jianpuMarginBottomMm = value.jianpu_margin_bottom_mm
  draft.jianpuMarginLeftMm = value.jianpu_margin_left_mm
  draft.jianpuMarginRightMm = value.jianpu_margin_right_mm
  draft.jianpuHeaderGapMm = value.jianpu_header_gap_mm
  draft.jianpuFooterProtectionMm = value.jianpu_footer_protection_mm
  draft.jianpuNoteFont = value.jianpu_note_font
  draft.jianpuNoteWeight = value.jianpu_note_weight
  draft.jianpuNoteSizePercent = value.jianpu_note_size_percent
  draft.jianpuLyricSizePercent = value.jianpu_lyric_size_percent
  draft.jianpuTitleSizePercent = value.jianpu_title_size_percent
  draft.jianpuAnnotationSizePercent = value.jianpu_annotation_size_percent
  draft.jianpuPartGapPercent = value.jianpu_part_gap_percent
  draft.jianpuVoiceGapPercent = value.jianpu_voice_gap_percent
  draft.jianpuLyricLineGapPercent = value.jianpu_lyric_line_gap_percent
  draft.jianpuLyricNoteGapPercent = value.jianpu_lyric_note_gap_percent
}
