<template>
  <jianpu-layout-settings-panel v-model="layout" />
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useSettingsStore } from '../../stores/settings'
import { pickJianpuGapPixels, type JianpuLayoutConfig } from '../../utils/jianpuLayout'
import JianpuLayoutSettingsPanel from './JianpuLayoutSettingsPanel.vue'

const settings = useSettingsStore()
const layout = computed<JianpuLayoutConfig>({
  get: () => ({
    ...settings.draft.jianpuGapPixels,
    jianpu_content_scale_percent: settings.draft.jianpuContentScalePercent,
    jianpu_system_gap_percent: settings.draft.jianpuSystemGapPercent,
    jianpu_short_note_gap_percent: settings.draft.jianpuShortNoteGapPercent,
    jianpu_beat_gap_percent: settings.draft.jianpuBeatGapPercent,
    jianpu_break_beams_at_beat: settings.draft.jianpuBreakBeamsAtBeat,
    jianpu_balance_systems: settings.draft.jianpuBalanceSystems,
    jianpu_measures_per_system: settings.draft.jianpuMeasuresPerSystem,
    jianpu_margin_top_mm: settings.draft.jianpuMarginTopMm,
    jianpu_margin_bottom_mm: settings.draft.jianpuMarginBottomMm,
    jianpu_margin_left_mm: settings.draft.jianpuMarginLeftMm,
    jianpu_margin_right_mm: settings.draft.jianpuMarginRightMm,
    jianpu_header_gap_mm: settings.draft.jianpuHeaderGapMm,
    jianpu_footer_protection_mm: settings.draft.jianpuFooterProtectionMm,
    jianpu_note_font: settings.draft.jianpuNoteFont,
    jianpu_note_weight: settings.draft.jianpuNoteWeight,
    jianpu_note_size_percent: settings.draft.jianpuNoteSizePercent,
    jianpu_lyric_size_percent: settings.draft.jianpuLyricSizePercent,
    jianpu_title_size_percent: settings.draft.jianpuTitleSizePercent,
    jianpu_annotation_size_percent: settings.draft.jianpuAnnotationSizePercent,
    jianpu_part_gap_percent: settings.draft.jianpuPartGapPercent,
    jianpu_voice_gap_percent: settings.draft.jianpuVoiceGapPercent,
    jianpu_lyric_line_gap_percent: settings.draft.jianpuLyricLineGapPercent,
    jianpu_lyric_note_gap_percent: settings.draft.jianpuLyricNoteGapPercent,
  }),
  set: (value) => {
    settings.draft.jianpuGapPixels = pickJianpuGapPixels(value)
    settings.draft.jianpuContentScalePercent = value.jianpu_content_scale_percent
    settings.draft.jianpuSystemGapPercent = value.jianpu_system_gap_percent
    settings.draft.jianpuShortNoteGapPercent = value.jianpu_short_note_gap_percent
    settings.draft.jianpuBeatGapPercent = value.jianpu_beat_gap_percent
    settings.draft.jianpuBreakBeamsAtBeat = value.jianpu_break_beams_at_beat
    settings.draft.jianpuBalanceSystems = value.jianpu_balance_systems
    settings.draft.jianpuMeasuresPerSystem = value.jianpu_measures_per_system
    settings.draft.jianpuMarginTopMm = value.jianpu_margin_top_mm
    settings.draft.jianpuMarginBottomMm = value.jianpu_margin_bottom_mm
    settings.draft.jianpuMarginLeftMm = value.jianpu_margin_left_mm
    settings.draft.jianpuMarginRightMm = value.jianpu_margin_right_mm
    settings.draft.jianpuHeaderGapMm = value.jianpu_header_gap_mm
    settings.draft.jianpuFooterProtectionMm = value.jianpu_footer_protection_mm
    settings.draft.jianpuNoteFont = value.jianpu_note_font
    settings.draft.jianpuNoteWeight = value.jianpu_note_weight
    settings.draft.jianpuNoteSizePercent = value.jianpu_note_size_percent
    settings.draft.jianpuLyricSizePercent = value.jianpu_lyric_size_percent
    settings.draft.jianpuTitleSizePercent = value.jianpu_title_size_percent
    settings.draft.jianpuAnnotationSizePercent = value.jianpu_annotation_size_percent
    settings.draft.jianpuPartGapPercent = value.jianpu_part_gap_percent
    settings.draft.jianpuVoiceGapPercent = value.jianpu_voice_gap_percent
    settings.draft.jianpuLyricLineGapPercent = value.jianpu_lyric_line_gap_percent
    settings.draft.jianpuLyricNoteGapPercent = value.jianpu_lyric_note_gap_percent
  },
})
</script>
