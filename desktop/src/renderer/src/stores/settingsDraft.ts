import { type SettingsQuery } from '../api/settings'
import type { LocaleCode } from '../i18n'
import {
  defaultJianpuNoteFont, defaultJianpuNoteWeight, pickJianpuGapPixels, type JianpuLayoutConfig,
} from '../utils/jianpuLayout'
import type {
  AccidentalMode,
  MeasureNumberMode,
  PolyphonyMode,
  SettingsResponse,
  TargetKey,
  ThemeMode,
} from '../models/types'

/** 设置草稿和界面偏好。指纹只比较可保存字段，切换供应商时保留各自的编辑。 */
export const providerKinds = ['ocr', 'ai', 'assistant'] as const
export type ProviderKind = typeof providerKinds[number]

const DEFAULT_OMR_MAX_PARALLEL_PAGES = 2

export interface SettingsDraftProvider {
  provider: string
  apiKey: string
}

interface Preferences {
  audiverisPath: string
  javaHome: string
  audiverisMaxHeap: string
  omrMaxParallelPages: number
  audiverisMaxPixelCount: string
  audiverisScanExtraCandidates: boolean
  audiverisStepTimeoutSeconds: number
  audiverisBinarizationThreshold: number
  pdfUploadDpi: number
  audiverisAutoUpscale: boolean
  audiverisMinImageEdge: number
  targetKey: TargetKey
  accidentalMode: AccidentalMode
  polyphonyMode: PolyphonyMode
  measureNumberMode: MeasureNumberMode
  jianpuSyntaxHighlight: boolean
  jianpuMeasureDurationCheck: boolean
  layout: JianpuLayoutConfig
  enableOmrOcr: boolean
  outputDir: string
  jianpuAutoTranspose: boolean
}

/** 只从后端响应挑选可编辑字段。已保存值与草稿用同一组默认值，布局沿用出版请求字段。 */
export function readPreferences(data: Partial<SettingsResponse>): Preferences {
  return {
    audiverisPath: data.audiveris_path ?? '',
    javaHome: data.java_home ?? '',
    audiverisMaxHeap: data.audiveris_max_heap ?? '3g',
    omrMaxParallelPages: data.omr_max_parallel_pages ?? DEFAULT_OMR_MAX_PARALLEL_PAGES,
    audiverisMaxPixelCount: data.audiveris_max_pixel_count ?? '20000000',
    audiverisScanExtraCandidates: data.audiveris_scan_extra_candidates ?? true,
    audiverisStepTimeoutSeconds: data.audiveris_step_timeout_seconds ?? 120,
    audiverisBinarizationThreshold: data.audiveris_binarization_threshold ?? 0,
    pdfUploadDpi: data.pdf_upload_dpi ?? 0,
    audiverisAutoUpscale: data.audiveris_auto_upscale ?? true,
    audiverisMinImageEdge: data.audiveris_min_image_edge ?? 2500,
    targetKey: data.target_key ?? 'auto',
    accidentalMode: data.accidental_mode ?? 'auto',
    polyphonyMode: data.polyphony_mode ?? 'auto',
    measureNumberMode: data.measure_number_mode ?? 'row_start',
    jianpuSyntaxHighlight: data.jianpu_syntax_highlight ?? true,
    jianpuMeasureDurationCheck: data.jianpu_measure_duration_check ?? true,
    enableOmrOcr: data.enable_omr_ocr ?? false,
    outputDir: data.output_dir ?? '',
    jianpuAutoTranspose: data.jianpu_auto_transpose ?? true,
    layout: {
      ...pickJianpuGapPixels(data),
      jianpu_content_scale_percent: data.jianpu_content_scale_percent ?? 88,
      jianpu_system_gap_percent: data.jianpu_system_gap_percent ?? 40,
      jianpu_short_note_gap_percent: data.jianpu_short_note_gap_percent ?? 20,
      jianpu_beat_gap_percent: data.jianpu_beat_gap_percent ?? 100,
      jianpu_break_beams_at_beat: data.jianpu_break_beams_at_beat ?? true,
      jianpu_balance_systems: data.jianpu_balance_systems ?? true,
      jianpu_measures_per_system: data.jianpu_measures_per_system ?? 0,
      jianpu_margin_top_mm: data.jianpu_margin_top_mm ?? 8,
      jianpu_margin_bottom_mm: data.jianpu_margin_bottom_mm ?? 5,
      jianpu_margin_left_mm: data.jianpu_margin_left_mm ?? 10,
      jianpu_margin_right_mm: data.jianpu_margin_right_mm ?? 10,
      jianpu_header_gap_mm: data.jianpu_header_gap_mm ?? 3,
      jianpu_footer_protection_mm: data.jianpu_footer_protection_mm ?? 2,
      jianpu_note_font: data.jianpu_note_font ?? defaultJianpuNoteFont,
      jianpu_note_weight: data.jianpu_note_weight ?? defaultJianpuNoteWeight,
      jianpu_note_size_percent: data.jianpu_note_size_percent ?? 100,
      jianpu_lyric_size_percent: data.jianpu_lyric_size_percent ?? 100,
      jianpu_title_size_percent: data.jianpu_title_size_percent ?? 100,
      jianpu_annotation_size_percent: data.jianpu_annotation_size_percent ?? 100,
      jianpu_part_gap_percent: data.jianpu_part_gap_percent ?? 75,
      jianpu_voice_gap_percent: data.jianpu_voice_gap_percent ?? 80,
      jianpu_lyric_line_gap_percent: data.jianpu_lyric_line_gap_percent ?? 90,
      jianpu_lyric_note_gap_percent: data.jianpu_lyric_note_gap_percent ?? 90,
    },
  }
}

export interface SettingsDraft extends Preferences {
  dataDir: string
  cacheDir: string
  providers: Record<ProviderKind, SettingsDraftProvider>
  locale: LocaleCode
  themeMode: ThemeMode
  showRecognitionOverlay: boolean
  showOcrOverlay: boolean
}

export interface ProviderDraftDetails {
  provider: string
  apiKey: string
  apiKeySet: boolean
  baseUrl: string
  model: string
}

export const THEME_MODE_KEY = 'score-trans-theme-mode'
export const SHOW_RECOGNITION_OVERLAY_KEY = 'score-trans-show-recognition-overlay'
export const SHOW_OCR_OVERLAY_KEY = 'score-trans-show-ocr-overlay'

export function loadThemeMode(): ThemeMode {
  try {
    const raw = localStorage.getItem(THEME_MODE_KEY)
    if (raw === 'dark' || raw === 'light' || raw === 'system') return raw
  } catch {
    // localStorage may be unavailable in restricted renderer contexts.
  }
  return 'light'
}

export function loadBooleanPreference(key: string, fallback: boolean): boolean {
  try {
    const raw = localStorage.getItem(key)
    if (raw === '1') return true
    if (raw === '0') return false
  } catch {
    // localStorage may be unavailable in restricted renderer contexts.
  }
  return fallback
}

export function saveBooleanPreference(key: string, value: boolean): void {
  try {
    localStorage.setItem(key, value ? '1' : '0')
  } catch {
    // Preference remains effective for the current session.
  }
}

export function emptyProviderDetails(): ProviderDraftDetails {
  return {
    provider: '',
    apiKey: '',
    apiKeySet: false,
    baseUrl: '',
    model: '',
  }
}

export function cloneDraft(draft: SettingsDraft): SettingsDraft {
  return {
    ...draft,
    layout: { ...draft.layout },
    providers: {
      ocr: { ...draft.providers.ocr },
      ai: { ...draft.providers.ai },
      assistant: { ...draft.providers.assistant },
    },
  }
}

export function draftFingerprint(draft: SettingsDraft): string {
  return JSON.stringify(draft)
}

export function normalizePath(value: string): string {
  return value.trim().replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase()
}

export function providerQuery(kind: ProviderKind, provider: string): SettingsQuery {
  return { [`${kind}_provider`]: provider }
}

export function providerDetailsFromResponse(
  kind: ProviderKind,
  provider: string,
  data: SettingsResponse,
): ProviderDraftDetails {
  return {
    provider,
    apiKey: data[`${kind}_api_key`] ?? '',
    apiKeySet: data[`${kind}_api_key_set`] ?? false,
    baseUrl: data[`${kind}_base_url`] ?? '',
    model: data[`${kind}_model`] ?? '',
  }
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
