import { type SettingsQuery } from '../api/settings'
import type { LocaleCode } from '../i18n'
import { type JianpuGapPixels, type JianpuNoteFont } from '../utils/jianpuLayout'
import type {
  AccidentalMode,
  MeasureNumberMode,
  MeasuresPerSystem,
  PolyphonyMode,
  SettingsResponse,
  TargetKey,
  ThemeMode,
} from '../models/types'

/** 设置草稿和界面偏好。指纹只比较可保存字段，切换供应商时保留各自的编辑。 */
export type ProviderKind = 'ocr' | 'ai' | 'assistant'

export const DEFAULT_OMR_MAX_PARALLEL_PAGES = 2

export interface SettingsDraftProvider {
  provider: string
  apiKey: string
}

export interface SettingsDraft {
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
  dataDir: string
  cacheDir: string
  targetKey: TargetKey
  accidentalMode: AccidentalMode
  polyphonyMode: PolyphonyMode
  measureNumberMode: MeasureNumberMode
  jianpuSyntaxHighlight: boolean
  jianpuMeasureDurationCheck: boolean
  jianpuContentScalePercent: number
  jianpuSystemGapPercent: number
  jianpuGapPixels: JianpuGapPixels
  jianpuShortNoteGapPercent: number
  jianpuBeatGapPercent: number
  jianpuBreakBeamsAtBeat: boolean
  jianpuBalanceSystems: boolean
  jianpuMeasuresPerSystem: MeasuresPerSystem
  jianpuMarginTopMm: number
  jianpuMarginBottomMm: number
  jianpuMarginLeftMm: number
  jianpuMarginRightMm: number
  jianpuHeaderGapMm: number
  jianpuFooterProtectionMm: number
  jianpuNoteFont: JianpuNoteFont
  jianpuNoteWeight: number
  jianpuNoteSizePercent: number
  jianpuLyricSizePercent: number
  jianpuTitleSizePercent: number
  jianpuAnnotationSizePercent: number
  jianpuPartGapPercent: number
  jianpuVoiceGapPercent: number
  jianpuLyricLineGapPercent: number
  jianpuLyricNoteGapPercent: number
  enableOmrOcr: boolean
  outputDir: string
  jianpuAutoTranspose: boolean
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
    jianpuGapPixels: { ...draft.jianpuGapPixels },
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
  if (kind === 'ocr') return { ocr_provider: provider }
  if (kind === 'ai') return { ai_provider: provider }
  return { assistant_provider: provider }
}

export function providerDetailsFromResponse(
  kind: ProviderKind,
  provider: string,
  data: SettingsResponse,
): ProviderDraftDetails {
  if (kind === 'ocr') {
    return {
      provider,
      apiKey: data.ocr_api_key ?? '',
      apiKeySet: data.ocr_api_key_set ?? false,
      baseUrl: data.ocr_base_url ?? '',
      model: data.ocr_model ?? '',
    }
  }
  if (kind === 'ai') {
    return {
      provider,
      apiKey: data.ai_api_key ?? '',
      apiKeySet: data.ai_api_key_set ?? false,
      baseUrl: data.ai_base_url ?? '',
      model: data.ai_model ?? '',
    }
  }
  return {
    provider,
    apiKey: data.assistant_api_key ?? '',
    apiKeySet: data.assistant_api_key_set ?? false,
    baseUrl: data.assistant_base_url ?? '',
    model: data.assistant_model ?? '',
  }
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
