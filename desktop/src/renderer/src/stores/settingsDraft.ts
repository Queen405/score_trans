import { type SettingsQuery } from '../api/settings'
import type { LocaleCode } from '../i18n'
import {
  defaultJianpuNoteFont, defaultJianpuNoteWeight, pickJianpuGapPixels, type JianpuGapPixelField, type JianpuLayoutConfig,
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
  copistaConfidence: number
  copistaCandidateFloor: number
  copistaCandidates: boolean
  copistaAttention: boolean
  audiverisAutoUpscale: boolean
  audiverisMinImageEdge: number
  targetKey: TargetKey
  accidentalMode: AccidentalMode
  polyphonyMode: PolyphonyMode
  measureNumberMode: MeasureNumberMode
  aiReviewEnabled: boolean
  aiReviewThinking: boolean
  aiReviewEffort: 'low' | 'high' | 'max'
  aiReviewConcurrency: number
  jianpuSyntaxHighlight: boolean
  jianpuMeasureDurationCheck: boolean
  layout: JianpuLayoutConfig
  enableOmrOcr: boolean
  outputDir: string
  jianpuAutoTranspose: boolean
}

type LayoutDefaults = Omit<JianpuLayoutConfig, JianpuGapPixelField>

const layoutDefaults: LayoutDefaults = {
  jianpu_content_scale_percent: 100,
  jianpu_system_gap_percent: 40,
  jianpu_short_note_gap_percent: 20,
  jianpu_beat_gap_percent: 100,
  jianpu_break_beams_at_beat: true,
  jianpu_balance_systems: true,
  jianpu_page_fill_percent: 90,
  jianpu_measures_per_system: 0,
  jianpu_margin_top_mm: 8,
  jianpu_margin_bottom_mm: 5,
  jianpu_margin_left_mm: 10,
  jianpu_margin_right_mm: 10,
  jianpu_header_gap_mm: 3,
  jianpu_footer_protection_mm: 2,
  jianpu_note_font: defaultJianpuNoteFont,
  jianpu_note_weight: defaultJianpuNoteWeight,
  jianpu_note_size_percent: 100,
  jianpu_lyric_size_percent: 100,
  jianpu_title_size_percent: 100,
  jianpu_annotation_size_percent: 100,
  jianpu_part_gap_percent: 75,
  jianpu_voice_gap_percent: 80,
  jianpu_lyric_line_gap_percent: 90,
  jianpu_lyric_note_gap_percent: 90,
}

function readLayout(data: Partial<SettingsResponse>): JianpuLayoutConfig {
  const layout = { ...layoutDefaults }
  const fields: Partial<LayoutDefaults> = data
  function read<K extends keyof LayoutDefaults>(key: K): void {
    const value = fields[key]
    if (value != null) layout[key] = value
  }
  for (const key of Object.keys(layout) as (keyof LayoutDefaults)[]) read(key)
  return { ...pickJianpuGapPixels(data), ...layout }
}

function recognitionPreferences(data: Partial<SettingsResponse>) {
  return {
    audiverisPath: data.audiveris_path ?? '',
    javaHome: data.java_home ?? '',
    audiverisMaxHeap: data.audiveris_max_heap ?? '3g',
    omrMaxParallelPages: data.omr_max_parallel_pages ?? DEFAULT_OMR_MAX_PARALLEL_PAGES,
    audiverisMaxPixelCount: data.audiveris_max_pixel_count ?? '20000000',
    audiverisScanExtraCandidates: data.audiveris_scan_extra_candidates ?? true,
    audiverisStepTimeoutSeconds: data.audiveris_step_timeout_seconds ?? 120,
    audiverisBinarizationThreshold: data.audiveris_binarization_threshold ?? 0,
    enableOmrOcr: data.enable_omr_ocr ?? false,
  }
}

function reviewPreferences(data: Partial<SettingsResponse>) {
  return {
    aiReviewEnabled: data.ai_review_enabled ?? true,
    aiReviewThinking: data.ai_review_thinking ?? true,
    aiReviewEffort: data.ai_review_effort ?? 'high',
    aiReviewConcurrency: Math.min(data.ai_review_concurrency ?? 1, 4),
  }
}

function notationPreferences(data: Partial<SettingsResponse>) {
  return {
    targetKey: data.target_key ?? 'auto',
    accidentalMode: data.accidental_mode ?? 'auto',
    polyphonyMode: data.polyphony_mode ?? 'auto',
    measureNumberMode: data.measure_number_mode ?? 'row_start',
    jianpuSyntaxHighlight: data.jianpu_syntax_highlight ?? true,
    jianpuMeasureDurationCheck: data.jianpu_measure_duration_check ?? true,
    jianpuAutoTranspose: data.jianpu_auto_transpose ?? true,
  }
}

/** 只合入可编辑字段。不可将响应中的密钥或供应商信息展开到偏好中。 */
export function readPreferences(data: Partial<SettingsResponse>): Preferences {
  return {
    ...recognitionPreferences(data),
    ...notationPreferences(data),
    ...reviewPreferences(data),
    pdfUploadDpi: data.pdf_upload_dpi ?? 0,
    copistaConfidence: data.copista_confidence ?? 5,
    copistaCandidateFloor: data.copista_candidate_floor ?? 1,
    copistaCandidates: data.copista_candidates ?? false,
    copistaAttention: data.copista_attention ?? false,
    audiverisAutoUpscale: data.audiveris_auto_upscale ?? true,
    audiverisMinImageEdge: data.audiveris_min_image_edge ?? 2500,
    outputDir: data.output_dir ?? '',
    layout: readLayout(data),
  }
}

export interface SettingsDraft extends Preferences {
  dataDir: string
  cacheDir: string
  providers: Record<ProviderKind, SettingsDraftProvider>
  locale: LocaleCode
  startupPage: 'recognize' | 'convert'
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

export const STARTUP_PAGE_KEY = 'score-trans-startup-page'
export const THEME_MODE_KEY = 'score-trans-theme-mode'
export const SHOW_RECOGNITION_OVERLAY_KEY = 'score-trans-show-recognition-overlay'
export const SHOW_OCR_OVERLAY_KEY = 'score-trans-show-ocr-overlay'

export function loadStartupPage(): SettingsDraft['startupPage'] {
  try {
    return localStorage.getItem(STARTUP_PAGE_KEY) === 'convert' ? 'convert' : 'recognize'
  } catch {
    return 'recognize'
  }
}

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
