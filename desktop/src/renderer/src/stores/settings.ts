import { requireData } from '../api/client'
import { defineStore } from 'pinia'
import { computed, reactive, ref } from 'vue'
import { settingsApi, type SettingsQuery } from '../api/settings'
import { locale, setLocale, type LocaleCode } from '../i18n'
import { defaultJianpuNoteFont, defaultJianpuNoteWeight, jianpuLayoutConfigKey, pickJianpuGapPixels, type JianpuGapPixels, type JianpuNoteFont } from '../utils/jianpuLayout'
import type {
  AccidentalMode,
  CacheCleanupResponse,
  LlmProviderOption,
  MeasureNumberMode,
  MeasuresPerSystem,
  PolyphonyMode,
  SettingsResponse,
  StoragePaths,
  TargetKey,
  ThemeMode,
} from '../models/types'

export type ProviderKind = 'ocr' | 'ai' | 'assistant'

const DEFAULT_OMR_MAX_PARALLEL_PAGES = 2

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

const THEME_MODE_KEY = 'score-trans-theme-mode'
const SHOW_RECOGNITION_OVERLAY_KEY = 'score-trans-show-recognition-overlay'
const SHOW_OCR_OVERLAY_KEY = 'score-trans-show-ocr-overlay'

function loadThemeMode(): ThemeMode {
  try {
    const raw = localStorage.getItem(THEME_MODE_KEY)
    if (raw === 'dark' || raw === 'light' || raw === 'system') return raw
  } catch {
    // localStorage may be unavailable in restricted renderer contexts.
  }
  return 'light'
}

function loadBooleanPreference(key: string, fallback: boolean): boolean {
  try {
    const raw = localStorage.getItem(key)
    if (raw === '1') return true
    if (raw === '0') return false
  } catch {
    // localStorage may be unavailable in restricted renderer contexts.
  }
  return fallback
}

function saveBooleanPreference(key: string, value: boolean): void {
  try {
    localStorage.setItem(key, value ? '1' : '0')
  } catch {
    // Preference remains effective for the current session.
  }
}

function emptyProviderDetails(): ProviderDraftDetails {
  return {
    provider: '',
    apiKey: '',
    apiKeySet: false,
    baseUrl: '',
    model: '',
  }
}

export const useSettingsStore = defineStore('settings', () => {
  const audiverisPath = ref('')
  const javaHome = ref('')
  const audiverisMaxHeap = ref('3g')
  const omrMaxParallelPages = ref(DEFAULT_OMR_MAX_PARALLEL_PAGES)
  const audiverisMaxPixelCount = ref('20000000')
  const audiverisScanExtraCandidates = ref(true)
  const audiverisStepTimeoutSeconds = ref(120)
  const audiverisBinarizationThreshold = ref(0)
  const pdfUploadDpi = ref(0)
  const audiverisAutoUpscale = ref(true)
  const audiverisMinImageEdge = ref(2500)
  const dataDir = ref('')
  const cacheDir = ref('')
  const activeDataDir = ref('')
  const activeCacheDir = ref('')
  const storageConfigPath = ref('')
  const cacheSizeBytes = ref(0)
  const cacheSizeAvailable = ref(false)
  const cacheSizeLoading = ref(false)
  const cacheSizeError = ref(false)
  let cacheSizeRequest: Promise<void> | null = null
  let cacheSizeGeneration = 0
  const storageRestartRequired = ref(false)
  const targetKey = ref<TargetKey>('auto')
  const accidentalMode = ref<AccidentalMode>('auto')
  const polyphonyMode = ref<PolyphonyMode>('auto')
  const showMeasureNumbers = ref(true)
  const measureNumberMode = ref<MeasureNumberMode>('row_start')
  const jianpuSyntaxHighlight = ref(true)
  const jianpuMeasureDurationCheck = ref(true)
  const jianpuContentScalePercent = ref(88)
  const jianpuSystemGapPercent = ref(40)
  const jianpuGapPixels = ref<JianpuGapPixels>({})
  const jianpuShortNoteGapPercent = ref(20)
  const jianpuBeatGapPercent = ref(100)
  const jianpuBreakBeamsAtBeat = ref(true)
  const jianpuBalanceSystems = ref(true)
  const jianpuMeasuresPerSystem = ref<MeasuresPerSystem>(0)
  const jianpuMarginTopMm = ref(8)
  const jianpuMarginBottomMm = ref(5)
  const jianpuMarginLeftMm = ref(10)
  const jianpuMarginRightMm = ref(10)
  const jianpuHeaderGapMm = ref(3)
  const jianpuFooterProtectionMm = ref(2)
  const jianpuNoteFont = ref<JianpuNoteFont>(defaultJianpuNoteFont)
  const jianpuNoteWeight = ref(defaultJianpuNoteWeight)
  const jianpuNoteSizePercent = ref(100)
  const jianpuLyricSizePercent = ref(100)
  const jianpuTitleSizePercent = ref(100)
  const jianpuAnnotationSizePercent = ref(100)
  const jianpuPartGapPercent = ref(75)
  const jianpuVoiceGapPercent = ref(80)
  const jianpuLyricLineGapPercent = ref(90)
  const jianpuLyricNoteGapPercent = ref(90)
  const enableOmrOcr = ref(false)
  const outputDir = ref('')
  const jianpuAutoTranspose = ref(true)
  const ocrProvider = ref('siliconflow_deepseek_ocr')
  const ocrProviderOptions = ref<LlmProviderOption[]>([])
  const ocrApiKey = ref('')
  const ocrApiKeySet = ref(false)
  const ocrBaseUrl = ref('https://api.siliconflow.cn/v1')
  const ocrModel = ref('deepseek-ai/DeepSeek-OCR')
  const aiProvider = ref('agnes_3_0_flash')
  const aiProviderOptions = ref<LlmProviderOption[]>([])
  const aiApiKey = ref('')
  const aiApiKeySet = ref(false)
  const aiBaseUrl = ref('https://apihub.agnes-ai.com/v1')
  const aiModel = ref('agnes-3.0-flash')
  const assistantProvider = ref('agnes_3_0_flash')
  const assistantProviderOptions = ref<LlmProviderOption[]>([])
  const assistantApiKey = ref('')
  const assistantApiKeySet = ref(false)
  const assistantBaseUrl = ref('https://apihub.agnes-ai.com/v1')
  const assistantModel = ref('agnes-3.0-flash')
  const themeMode = ref<ThemeMode>(loadThemeMode())
  const showRecognitionOverlay = ref(loadBooleanPreference(SHOW_RECOGNITION_OVERLAY_KEY, true))
  const showOcrOverlay = ref(loadBooleanPreference(SHOW_OCR_OVERLAY_KEY, false))

  const loaded = ref(false)
  const loading = ref(false)
  const loadError = ref<string | null>(null)
  let loadPromise: Promise<void> | null = null
  const saving = ref(false)
  const saveError = ref<string | null>(null)
  const draftReady = ref(false)
  const draftBaseline = ref<SettingsDraft | null>(null)

  const apiKeyMissingVisible = ref(false)
  const apiKeyMissingKind = ref<ProviderKind | null>(null)
  const pendingOpenSettings = ref(false)
  const pendingSettingsCategory = ref<string | null>(null)

  const draft = reactive<SettingsDraft>({
    audiverisPath: '',
    javaHome: '',
    audiverisMaxHeap: '3g',
    omrMaxParallelPages: DEFAULT_OMR_MAX_PARALLEL_PAGES,
    audiverisMaxPixelCount: '20000000',
    audiverisScanExtraCandidates: true,
    audiverisStepTimeoutSeconds: 120,
    audiverisBinarizationThreshold: 0,
    pdfUploadDpi: 0,
    audiverisAutoUpscale: true,
    audiverisMinImageEdge: 2500,
    dataDir: '',
    cacheDir: '',
    targetKey: 'auto',
    accidentalMode: 'auto',
    polyphonyMode: 'auto',
    measureNumberMode: 'row_start',
    jianpuSyntaxHighlight: true,
    jianpuMeasureDurationCheck: true,
    jianpuContentScalePercent: 88,
    jianpuSystemGapPercent: 40,
    jianpuGapPixels: {},
    jianpuShortNoteGapPercent: 20,
    jianpuBeatGapPercent: 100,
    jianpuBreakBeamsAtBeat: true,
    jianpuBalanceSystems: true,
    jianpuMeasuresPerSystem: 0 as MeasuresPerSystem,
    jianpuMarginTopMm: 8,
    jianpuMarginBottomMm: 5,
    jianpuMarginLeftMm: 10,
    jianpuMarginRightMm: 10,
    jianpuHeaderGapMm: 3,
    jianpuFooterProtectionMm: 2,
    jianpuNoteFont: defaultJianpuNoteFont,
    jianpuNoteWeight: defaultJianpuNoteWeight,
    jianpuNoteSizePercent: 100,
    jianpuLyricSizePercent: 100,
    jianpuTitleSizePercent: 100,
    jianpuAnnotationSizePercent: 100,
    jianpuPartGapPercent: 75,
    jianpuVoiceGapPercent: 80,
    jianpuLyricLineGapPercent: 90,
    jianpuLyricNoteGapPercent: 90,
    enableOmrOcr: false,
    outputDir: '',
    jianpuAutoTranspose: true,
    providers: {
      ocr: { provider: 'siliconflow_deepseek_ocr', apiKey: '' },
      ai: { provider: 'agnes_3_0_flash', apiKey: '' },
      assistant: { provider: 'agnes_3_0_flash', apiKey: '' },
    },
    locale: locale.value,
    themeMode: themeMode.value,
    showRecognitionOverlay: showRecognitionOverlay.value,
    showOcrOverlay: showOcrOverlay.value,
  })

  const draftProviderDetails = reactive<Record<ProviderKind, ProviderDraftDetails>>({
    ocr: emptyProviderDetails(),
    ai: emptyProviderDetails(),
    assistant: emptyProviderDetails(),
  })
  const providerDetailLoading = reactive<Record<ProviderKind, boolean>>({
    ocr: false,
    ai: false,
    assistant: false,
  })
  const providerDetailError = reactive<Record<ProviderKind, string | null>>({
    ocr: null,
    ai: null,
    assistant: null,
  })
  const providerLoadVersion: Record<ProviderKind, number> = {
    ocr: 0,
    ai: 0,
    assistant: 0,
  }
  const providerKinds = Object.keys(providerLoadVersion) as ProviderKind[]

  const draftDirty = computed(() =>
    draftReady.value && !!draftBaseline.value && draftFingerprint(draft) !== draftFingerprint(draftBaseline.value),
  )
  const jianpuLayoutRequest = computed(() => ({
    ...jianpuGapPixels.value,
    jianpu_content_scale_percent: jianpuContentScalePercent.value,
    jianpu_system_gap_percent: jianpuSystemGapPercent.value,
    jianpu_short_note_gap_percent: jianpuShortNoteGapPercent.value,
    jianpu_beat_gap_percent: jianpuBeatGapPercent.value,
    jianpu_break_beams_at_beat: jianpuBreakBeamsAtBeat.value,
    jianpu_balance_systems: jianpuBalanceSystems.value,
    jianpu_measures_per_system: jianpuMeasuresPerSystem.value,
    jianpu_margin_top_mm: jianpuMarginTopMm.value,
    jianpu_margin_bottom_mm: jianpuMarginBottomMm.value,
    jianpu_margin_left_mm: jianpuMarginLeftMm.value,
    jianpu_margin_right_mm: jianpuMarginRightMm.value,
    jianpu_header_gap_mm: jianpuHeaderGapMm.value,
    jianpu_footer_protection_mm: jianpuFooterProtectionMm.value,
    jianpu_note_font: jianpuNoteFont.value,
    jianpu_note_weight: jianpuNoteWeight.value,
    jianpu_note_size_percent: jianpuNoteSizePercent.value,
    jianpu_lyric_size_percent: jianpuLyricSizePercent.value,
    jianpu_title_size_percent: jianpuTitleSizePercent.value,
    jianpu_annotation_size_percent: jianpuAnnotationSizePercent.value,
    jianpu_part_gap_percent: jianpuPartGapPercent.value,
    jianpu_voice_gap_percent: jianpuVoiceGapPercent.value,
    jianpu_lyric_line_gap_percent: jianpuLyricLineGapPercent.value,
    jianpu_lyric_note_gap_percent: jianpuLyricNoteGapPercent.value,
  }))

  const jianpuLayoutKeyValue = computed(() => jianpuLayoutConfigKey(jianpuLayoutRequest.value))

  function load(): Promise<void> {
    if (loadPromise) return loadPromise
    loading.value = true
    loadError.value = null
    loadPromise = (async () => {
      try {
        const data = await requireData(settingsApi.get())
        applySettings(data)
        await loadStoragePaths()
        loaded.value = true
      } catch (error: unknown) {
        loaded.value = false
        loadError.value = errorMessage(error)
        console.error('Failed to load settings:', error)
      } finally {
        loading.value = false
        loadPromise = null
      }
    })()
    return loadPromise
  }

  function beginEdit(): void {
    for (const kind of providerKinds) {
      providerLoadVersion[kind]++
      providerDetailLoading[kind] = false
      providerDetailError[kind] = null
    }
    assignDraft({
      audiverisPath: audiverisPath.value,
      javaHome: javaHome.value,
      audiverisMaxHeap: audiverisMaxHeap.value,
      omrMaxParallelPages: omrMaxParallelPages.value,
      audiverisMaxPixelCount: audiverisMaxPixelCount.value,
      audiverisScanExtraCandidates: audiverisScanExtraCandidates.value,
      audiverisStepTimeoutSeconds: audiverisStepTimeoutSeconds.value,
      audiverisBinarizationThreshold: audiverisBinarizationThreshold.value,
      pdfUploadDpi: pdfUploadDpi.value,
      audiverisAutoUpscale: audiverisAutoUpscale.value,
      audiverisMinImageEdge: audiverisMinImageEdge.value,
      dataDir: dataDir.value,
      cacheDir: cacheDir.value,
      targetKey: targetKey.value,
      accidentalMode: accidentalMode.value,
      polyphonyMode: polyphonyMode.value,
      measureNumberMode: measureNumberMode.value,
      jianpuSyntaxHighlight: jianpuSyntaxHighlight.value,
      jianpuMeasureDurationCheck: jianpuMeasureDurationCheck.value,
      jianpuContentScalePercent: jianpuContentScalePercent.value,
      jianpuSystemGapPercent: jianpuSystemGapPercent.value,
      jianpuGapPixels: { ...jianpuGapPixels.value },
      jianpuShortNoteGapPercent: jianpuShortNoteGapPercent.value,
      jianpuBeatGapPercent: jianpuBeatGapPercent.value,
      jianpuBreakBeamsAtBeat: jianpuBreakBeamsAtBeat.value,
      jianpuBalanceSystems: jianpuBalanceSystems.value,
      jianpuMeasuresPerSystem: jianpuMeasuresPerSystem.value,
      jianpuMarginTopMm: jianpuMarginTopMm.value,
      jianpuMarginBottomMm: jianpuMarginBottomMm.value,
      jianpuMarginLeftMm: jianpuMarginLeftMm.value,
      jianpuMarginRightMm: jianpuMarginRightMm.value,
      jianpuHeaderGapMm: jianpuHeaderGapMm.value,
      jianpuFooterProtectionMm: jianpuFooterProtectionMm.value,
      jianpuNoteFont: jianpuNoteFont.value,
      jianpuNoteWeight: jianpuNoteWeight.value,
      jianpuNoteSizePercent: jianpuNoteSizePercent.value,
      jianpuLyricSizePercent: jianpuLyricSizePercent.value,
      jianpuTitleSizePercent: jianpuTitleSizePercent.value,
      jianpuAnnotationSizePercent: jianpuAnnotationSizePercent.value,
      jianpuPartGapPercent: jianpuPartGapPercent.value,
      jianpuVoiceGapPercent: jianpuVoiceGapPercent.value,
      jianpuLyricLineGapPercent: jianpuLyricLineGapPercent.value,
      jianpuLyricNoteGapPercent: jianpuLyricNoteGapPercent.value,
      enableOmrOcr: enableOmrOcr.value,
      outputDir: outputDir.value,
      jianpuAutoTranspose: jianpuAutoTranspose.value,
      providers: {
        ocr: { provider: ocrProvider.value, apiKey: ocrApiKey.value },
        ai: { provider: aiProvider.value, apiKey: aiApiKey.value },
        assistant: { provider: assistantProvider.value, apiKey: assistantApiKey.value },
      },
      locale: locale.value,
      themeMode: themeMode.value,
      showRecognitionOverlay: showRecognitionOverlay.value,
      showOcrOverlay: showOcrOverlay.value,
    })

    setDraftProviderDetails('ocr', {
      provider: ocrProvider.value,
      apiKey: ocrApiKey.value,
      apiKeySet: ocrApiKeySet.value,
      baseUrl: ocrBaseUrl.value,
      model: ocrModel.value,
    })
    setDraftProviderDetails('ai', {
      provider: aiProvider.value,
      apiKey: aiApiKey.value,
      apiKeySet: aiApiKeySet.value,
      baseUrl: aiBaseUrl.value,
      model: aiModel.value,
    })
    setDraftProviderDetails('assistant', {
      provider: assistantProvider.value,
      apiKey: assistantApiKey.value,
      apiKeySet: assistantApiKeySet.value,
      baseUrl: assistantBaseUrl.value,
      model: assistantModel.value,
    })

    draftReady.value = true
    draftBaseline.value = cloneDraft(draft)
    saveError.value = null
  }

  function discardDraft(): void {
    beginEdit()
  }

  // A profile ID names one key, even when multiple services select it.
  function sharedProviderKinds(kind: ProviderKind): ProviderKind[] {
    const id = draft.providers[kind].provider
    return providerKinds.filter(other => draft.providers[other].provider === id)
  }

  function setDraftApiKey(kind: ProviderKind, value: string): void {
    for (const other of sharedProviderKinds(kind)) {
      if (!providerDetailLoading[other]) draft.providers[other].apiKey = value
    }
  }

  async function applyDraft(): Promise<boolean> {
    if (!draftReady.value) beginEdit()
    const next = cloneDraft(draft)
    // Explicitly selecting a provider resets its custom endpoint and model on the server.
    function changedProvider(kind: ProviderKind): string | undefined {
      const id = next.providers[kind].provider
      return id === draftBaseline.value?.providers[kind].provider ? undefined : id
    }
    // Compare against the selected provider's key, not the previously active provider.
    // Omission preserves the saved key. An explicit empty string removes it.
    function changedKey(kind: ProviderKind): string | undefined {
      const { provider, apiKey } = next.providers[kind]
      const loaded = draftProviderDetails[kind]
      if (provider !== loaded.provider || apiKey === loaded.apiKey) return undefined
      return apiKey.trim()
    }
    saving.value = true
    saveError.value = null

    try {
      const data = await requireData(
        settingsApi.update({
          audiveris_path: next.audiverisPath,
          java_home: next.javaHome,
          audiveris_max_heap: next.audiverisMaxHeap as '1g' | '2g' | '3g' | '4g',
          omr_max_parallel_pages: next.omrMaxParallelPages,
          audiveris_max_pixel_count: next.audiverisMaxPixelCount,
          audiveris_scan_extra_candidates: next.audiverisScanExtraCandidates,
          audiveris_step_timeout_seconds: next.audiverisStepTimeoutSeconds,
          audiveris_binarization_threshold: next.audiverisBinarizationThreshold,
          pdf_upload_dpi: next.pdfUploadDpi,
          audiveris_auto_upscale: next.audiverisAutoUpscale,
          audiveris_min_image_edge: next.audiverisMinImageEdge,
          output_dir: next.outputDir,
          target_key: next.targetKey,
          accidental_mode: next.accidentalMode,
          polyphony_mode: next.polyphonyMode,
          show_measure_numbers: next.measureNumberMode !== 'none',
          measure_number_mode: next.measureNumberMode,
          jianpu_syntax_highlight: next.jianpuSyntaxHighlight,
          jianpu_measure_duration_check: next.jianpuMeasureDurationCheck,
          jianpu_content_scale_percent: next.jianpuContentScalePercent,
          jianpu_system_gap_percent: next.jianpuSystemGapPercent,
          ...next.jianpuGapPixels,
          jianpu_short_note_gap_percent: next.jianpuShortNoteGapPercent,
          jianpu_beat_gap_percent: next.jianpuBeatGapPercent,
          jianpu_break_beams_at_beat: next.jianpuBreakBeamsAtBeat,
          jianpu_balance_systems: next.jianpuBalanceSystems,
          jianpu_measures_per_system: next.jianpuMeasuresPerSystem,
          jianpu_margin_top_mm: next.jianpuMarginTopMm,
          jianpu_margin_bottom_mm: next.jianpuMarginBottomMm,
          jianpu_margin_left_mm: next.jianpuMarginLeftMm,
          jianpu_margin_right_mm: next.jianpuMarginRightMm,
          jianpu_header_gap_mm: next.jianpuHeaderGapMm,
          jianpu_footer_protection_mm: next.jianpuFooterProtectionMm,
          jianpu_note_font: next.jianpuNoteFont,
          jianpu_note_weight: next.jianpuNoteWeight,
          jianpu_note_size_percent: next.jianpuNoteSizePercent,
          jianpu_lyric_size_percent: next.jianpuLyricSizePercent,
          jianpu_title_size_percent: next.jianpuTitleSizePercent,
          jianpu_annotation_size_percent: next.jianpuAnnotationSizePercent,
          jianpu_part_gap_percent: next.jianpuPartGapPercent,
          jianpu_voice_gap_percent: next.jianpuVoiceGapPercent,
          jianpu_lyric_line_gap_percent: next.jianpuLyricLineGapPercent,
          jianpu_lyric_note_gap_percent: next.jianpuLyricNoteGapPercent,
          enable_omr_ocr: next.enableOmrOcr,
          jianpu_auto_transpose: next.jianpuAutoTranspose,
          ocr_provider: changedProvider('ocr'),
          ocr_api_key: changedKey('ocr'),
          ai_provider: changedProvider('ai'),
          ai_api_key: changedKey('ai'),
          assistant_provider: changedProvider('assistant'),
          assistant_api_key: changedKey('assistant'),
        }),
      )
      const storageResult = await persistStoragePaths(next.dataDir, next.cacheDir)

      applySettings(data)
      applyStoragePaths(storageResult.paths)
      storageRestartRequired.value = storageResult.restartRequired
      setThemeMode(next.themeMode)
      setShowRecognitionOverlay(next.showRecognitionOverlay)
      setShowOcrOverlay(next.showOcrOverlay)
      if (next.locale !== locale.value) setLocale(next.locale)
      beginEdit()
      return storageResult.restartRequired
    } catch (error: unknown) {
      saveError.value = errorMessage(error)
      throw error
    } finally {
      saving.value = false
    }
  }

  async function loadDraftProviderDetails(kind: ProviderKind): Promise<void> {
    const provider = draft.providers[kind].provider
    const version = providerLoadVersion[kind] + 1
    providerLoadVersion[kind] = version
    draft.providers[kind].apiKey = ''
    setDraftProviderDetails(kind, {
      provider,
      apiKey: '',
      apiKeySet: false,
      baseUrl: '',
      model: '',
    })
    providerDetailLoading[kind] = true
    providerDetailError[kind] = null

    try {
      const data = await requireData(settingsApi.get(providerQuery(kind, provider)))
      if (
        providerLoadVersion[kind] !== version ||
        draft.providers[kind].provider !== provider
      ) {
        return
      }
      const details = providerDetailsFromResponse(kind, provider, data)
      setDraftProviderDetails(kind, details)
      const edited = sharedProviderKinds(kind).find(other =>
        other !== kind && !providerDetailLoading[other] && !providerDetailError[other] &&
        draft.providers[other].apiKey !== draftProviderDetails[other].apiKey)
      draft.providers[kind].apiKey = edited ? draft.providers[edited].apiKey : details.apiKey
    } catch (error: unknown) {
      if (providerLoadVersion[kind] !== version) return
      providerDetailError[kind] = errorMessage(error)
      throw error
    } finally {
      if (providerLoadVersion[kind] === version) {
        providerDetailLoading[kind] = false
      }
    }
  }

  function setThemeMode(mode: ThemeMode): void {
    themeMode.value = mode
    try {
      localStorage.setItem(THEME_MODE_KEY, mode)
    } catch {
      // Theme remains effective for the current session.
    }
  }

  function setShowRecognitionOverlay(value: boolean): void {
    showRecognitionOverlay.value = value
    saveBooleanPreference(SHOW_RECOGNITION_OVERLAY_KEY, value)
  }

  function setShowOcrOverlay(value: boolean): void {
    showOcrOverlay.value = value
    saveBooleanPreference(SHOW_OCR_OVERLAY_KEY, value)
  }

  function notifyApiKeyMissing(kind: ProviderKind): void {
    apiKeyMissingKind.value = kind
    apiKeyMissingVisible.value = true
  }

  function clearApiKeyMissing(): void {
    apiKeyMissingVisible.value = false
    apiKeyMissingKind.value = null
  }

  function requestOpenSettings(): void {
    clearApiKeyMissing()
    pendingOpenSettings.value = true
    pendingSettingsCategory.value = 'services'
  }

  function loadCacheSize(): Promise<void> {
    if (cacheSizeRequest) return cacheSizeRequest
    const generation = cacheSizeGeneration
    cacheSizeLoading.value = true
    cacheSizeError.value = false
    cacheSizeRequest = (async () => {
      try {
        const result = await requireData(settingsApi.cacheSize())
        if (generation !== cacheSizeGeneration) return
        cacheSizeBytes.value = result.cache_size_bytes
        cacheSizeAvailable.value = true
      } catch {
        if (generation === cacheSizeGeneration) cacheSizeError.value = true
      } finally {
        cacheSizeLoading.value = false
        cacheSizeRequest = null
      }
    })()
    return cacheSizeRequest
  }

  async function clearCache(): Promise<CacheCleanupResponse> {
    cacheSizeGeneration++
    const result = await requireData(settingsApi.clearCache())
    cacheSizeGeneration++
    cacheSizeBytes.value = result.after_bytes
    cacheSizeAvailable.value = true
    cacheSizeError.value = false
    const api = window.api
    if (typeof api.clearElectronCache === 'function') {
      await api.clearElectronCache()
    }
    return result
  }

  async function relaunchApp(): Promise<void> {
    const api = window.api
    if (typeof api.relaunchApp === 'function') {
      await api.relaunchApp()
    }
  }

  function applySettings(data: SettingsResponse): void {
    audiverisPath.value = data.audiveris_path
    javaHome.value = data.java_home
    audiverisMaxHeap.value = data.audiveris_max_heap ?? '3g'
    omrMaxParallelPages.value = data.omr_max_parallel_pages ?? DEFAULT_OMR_MAX_PARALLEL_PAGES
    audiverisMaxPixelCount.value = data.audiveris_max_pixel_count ?? '20000000'
    audiverisScanExtraCandidates.value = data.audiveris_scan_extra_candidates ?? true
    audiverisStepTimeoutSeconds.value = data.audiveris_step_timeout_seconds ?? 120
    audiverisBinarizationThreshold.value = data.audiveris_binarization_threshold ?? 0
    pdfUploadDpi.value = data.pdf_upload_dpi ?? 0
    audiverisAutoUpscale.value = data.audiveris_auto_upscale ?? true
    audiverisMinImageEdge.value = data.audiveris_min_image_edge ?? 2500
    activeDataDir.value = data.data_dir ?? ''
    activeCacheDir.value = data.cache_dir ?? data.work_dir ?? ''
    if (!dataDir.value) dataDir.value = activeDataDir.value
    if (!cacheDir.value) cacheDir.value = activeCacheDir.value
    targetKey.value = data.target_key ?? 'auto'
    accidentalMode.value = data.accidental_mode ?? 'auto'
    polyphonyMode.value = data.polyphony_mode ?? 'auto'
    measureNumberMode.value =
      data.measure_number_mode ?? (data.show_measure_numbers === false ? 'none' : 'row_start')
    showMeasureNumbers.value = measureNumberMode.value !== 'none'
    jianpuSyntaxHighlight.value = data.jianpu_syntax_highlight ?? true
    jianpuMeasureDurationCheck.value = data.jianpu_measure_duration_check ?? true
    jianpuContentScalePercent.value = data.jianpu_content_scale_percent ?? 88
    jianpuSystemGapPercent.value = data.jianpu_system_gap_percent ?? 40
    jianpuGapPixels.value = pickJianpuGapPixels(data)
    jianpuShortNoteGapPercent.value = data.jianpu_short_note_gap_percent ?? 20
    jianpuBeatGapPercent.value = data.jianpu_beat_gap_percent ?? 100
    jianpuBreakBeamsAtBeat.value = data.jianpu_break_beams_at_beat ?? true
    jianpuBalanceSystems.value = data.jianpu_balance_systems ?? true
    jianpuMeasuresPerSystem.value = data.jianpu_measures_per_system ?? 0
    jianpuMarginTopMm.value = data.jianpu_margin_top_mm ?? 8
    jianpuMarginBottomMm.value = data.jianpu_margin_bottom_mm ?? 5
    jianpuMarginLeftMm.value = data.jianpu_margin_left_mm ?? 10
    jianpuMarginRightMm.value = data.jianpu_margin_right_mm ?? 10
    jianpuHeaderGapMm.value = data.jianpu_header_gap_mm ?? 3
    jianpuFooterProtectionMm.value = data.jianpu_footer_protection_mm ?? 2
    jianpuNoteFont.value = data.jianpu_note_font ?? defaultJianpuNoteFont
    jianpuNoteWeight.value = data.jianpu_note_weight ?? defaultJianpuNoteWeight
    jianpuNoteSizePercent.value = data.jianpu_note_size_percent ?? 100
    jianpuLyricSizePercent.value = data.jianpu_lyric_size_percent ?? 100
    jianpuTitleSizePercent.value = data.jianpu_title_size_percent ?? 100
    jianpuAnnotationSizePercent.value = data.jianpu_annotation_size_percent ?? 100
    jianpuPartGapPercent.value = data.jianpu_part_gap_percent ?? 75
    jianpuVoiceGapPercent.value = data.jianpu_voice_gap_percent ?? 80
    jianpuLyricLineGapPercent.value = data.jianpu_lyric_line_gap_percent ?? 90
    jianpuLyricNoteGapPercent.value = data.jianpu_lyric_note_gap_percent ?? 90
    enableOmrOcr.value = data.enable_omr_ocr ?? false
    outputDir.value = data.output_dir ?? ''
    jianpuAutoTranspose.value = data.jianpu_auto_transpose ?? true
    ocrProvider.value = data.ocr_provider ?? 'siliconflow_deepseek_ocr'
    ocrProviderOptions.value = data.ocr_provider_options ?? []
    ocrApiKey.value = data.ocr_api_key ?? ''
    ocrApiKeySet.value = data.ocr_api_key_set ?? false
    ocrBaseUrl.value = data.ocr_base_url ?? 'https://api.siliconflow.cn/v1'
    ocrModel.value = data.ocr_model ?? 'deepseek-ai/DeepSeek-OCR'
    aiProvider.value = data.ai_provider ?? 'agnes_3_0_flash'
    aiProviderOptions.value = data.ai_provider_options ?? []
    aiApiKey.value = data.ai_api_key ?? ''
    aiApiKeySet.value = data.ai_api_key_set ?? false
    aiBaseUrl.value = data.ai_base_url ?? 'https://apihub.agnes-ai.com/v1'
    aiModel.value = data.ai_model ?? 'agnes-3.0-flash'
    assistantProvider.value =
      data.assistant_provider ?? 'agnes_3_0_flash'
    assistantProviderOptions.value = data.assistant_provider_options ?? []
    assistantApiKey.value = data.assistant_api_key ?? ''
    assistantApiKeySet.value = data.assistant_api_key_set ?? false
    assistantBaseUrl.value =
      data.assistant_base_url ?? 'https://apihub.agnes-ai.com/v1'
    assistantModel.value = data.assistant_model ?? 'agnes-3.0-flash'
  }

  async function loadStoragePaths(): Promise<void> {
    const api = window.api
    if (typeof api.getStoragePaths !== 'function') {
      dataDir.value = activeDataDir.value
      cacheDir.value = activeCacheDir.value
      storageRestartRequired.value = false
      return
    }

    const paths = await api.getStoragePaths()
    applyStoragePaths(paths)
  }

  async function persistStoragePaths(
    requestedDataDir: string,
    requestedCacheDir: string,
  ): Promise<{ paths: StoragePaths; restartRequired: boolean }> {
    const api = window.api
    if (typeof api.setStoragePaths !== 'function') {
      return {
        paths: {
          dataDir: requestedDataDir,
          cacheDir: requestedCacheDir,
          configPath: storageConfigPath.value,
        },
        restartRequired: false,
      }
    }

    const paths = (await api.setStoragePaths({
      dataDir: requestedDataDir,
      cacheDir: requestedCacheDir,
    })) as StoragePaths
    return {
      paths,
      restartRequired:
        normalizePath(paths.dataDir) !== normalizePath(activeDataDir.value) ||
        normalizePath(paths.cacheDir) !== normalizePath(activeCacheDir.value),
    }
  }

  function applyStoragePaths(paths: StoragePaths): void {
    dataDir.value = paths.dataDir
    cacheDir.value = paths.cacheDir
    storageConfigPath.value = paths.configPath
    storageRestartRequired.value =
      normalizePath(paths.dataDir) !== normalizePath(activeDataDir.value) ||
      normalizePath(paths.cacheDir) !== normalizePath(activeCacheDir.value)
  }

  function assignDraft(next: SettingsDraft): void {
    draft.audiverisPath = next.audiverisPath
    draft.javaHome = next.javaHome
    draft.audiverisMaxHeap = next.audiverisMaxHeap
    draft.omrMaxParallelPages = next.omrMaxParallelPages
    draft.audiverisMaxPixelCount = next.audiverisMaxPixelCount
    draft.audiverisScanExtraCandidates = next.audiverisScanExtraCandidates
    draft.audiverisStepTimeoutSeconds = next.audiverisStepTimeoutSeconds
    draft.audiverisBinarizationThreshold = next.audiverisBinarizationThreshold
    draft.pdfUploadDpi = next.pdfUploadDpi
    draft.audiverisAutoUpscale = next.audiverisAutoUpscale
    draft.audiverisMinImageEdge = next.audiverisMinImageEdge
    draft.dataDir = next.dataDir
    draft.cacheDir = next.cacheDir
    draft.targetKey = next.targetKey
    draft.accidentalMode = next.accidentalMode
    draft.polyphonyMode = next.polyphonyMode
    draft.measureNumberMode = next.measureNumberMode
    draft.jianpuSyntaxHighlight = next.jianpuSyntaxHighlight
    draft.jianpuMeasureDurationCheck = next.jianpuMeasureDurationCheck
    draft.jianpuContentScalePercent = next.jianpuContentScalePercent
    draft.jianpuSystemGapPercent = next.jianpuSystemGapPercent
    draft.jianpuGapPixels = { ...next.jianpuGapPixels }
    draft.jianpuShortNoteGapPercent = next.jianpuShortNoteGapPercent
    draft.jianpuBeatGapPercent = next.jianpuBeatGapPercent
    draft.jianpuBreakBeamsAtBeat = next.jianpuBreakBeamsAtBeat
    draft.jianpuBalanceSystems = next.jianpuBalanceSystems
    draft.jianpuMeasuresPerSystem = next.jianpuMeasuresPerSystem
    draft.jianpuMarginTopMm = next.jianpuMarginTopMm
    draft.jianpuMarginBottomMm = next.jianpuMarginBottomMm
    draft.jianpuMarginLeftMm = next.jianpuMarginLeftMm
    draft.jianpuMarginRightMm = next.jianpuMarginRightMm
    draft.jianpuHeaderGapMm = next.jianpuHeaderGapMm
    draft.jianpuFooterProtectionMm = next.jianpuFooterProtectionMm
    draft.jianpuNoteFont = next.jianpuNoteFont
    draft.jianpuNoteWeight = next.jianpuNoteWeight
    draft.jianpuNoteSizePercent = next.jianpuNoteSizePercent
    draft.jianpuLyricSizePercent = next.jianpuLyricSizePercent
    draft.jianpuTitleSizePercent = next.jianpuTitleSizePercent
    draft.jianpuAnnotationSizePercent = next.jianpuAnnotationSizePercent
    draft.jianpuPartGapPercent = next.jianpuPartGapPercent
    draft.jianpuVoiceGapPercent = next.jianpuVoiceGapPercent
    draft.jianpuLyricLineGapPercent = next.jianpuLyricLineGapPercent
    draft.jianpuLyricNoteGapPercent = next.jianpuLyricNoteGapPercent
    draft.enableOmrOcr = next.enableOmrOcr
    draft.outputDir = next.outputDir
    draft.jianpuAutoTranspose = next.jianpuAutoTranspose
    draft.providers.ocr = { ...next.providers.ocr }
    draft.providers.ai = { ...next.providers.ai }
    draft.providers.assistant = { ...next.providers.assistant }
    draft.locale = next.locale
    draft.themeMode = next.themeMode
    draft.showRecognitionOverlay = next.showRecognitionOverlay
    draft.showOcrOverlay = next.showOcrOverlay
  }

  function setDraftProviderDetails(
    kind: ProviderKind,
    details: ProviderDraftDetails,
  ): void {
    Object.assign(draftProviderDetails[kind], details)
  }

  return {
    audiverisPath,
    javaHome,
    audiverisMaxHeap,
    omrMaxParallelPages,
    audiverisMaxPixelCount,
    audiverisBinarizationThreshold,
    pdfUploadDpi,
    audiverisAutoUpscale,
    audiverisMinImageEdge,
    dataDir,
    cacheDir,
    activeDataDir,
    activeCacheDir,
    storageConfigPath,
    cacheSizeBytes,
    cacheSizeAvailable,
    cacheSizeLoading,
    cacheSizeError,
    storageRestartRequired,
    targetKey,
    accidentalMode,
    polyphonyMode,
    showMeasureNumbers,
    measureNumberMode,
    jianpuSyntaxHighlight,
    jianpuMeasureDurationCheck,
    jianpuContentScalePercent,
    jianpuSystemGapPercent,
    jianpuShortNoteGapPercent,
    jianpuBeatGapPercent,
    jianpuBreakBeamsAtBeat,
    jianpuBalanceSystems,
    jianpuMeasuresPerSystem,
    jianpuMarginTopMm,
    jianpuMarginBottomMm,
    jianpuMarginLeftMm,
    jianpuMarginRightMm,
    jianpuHeaderGapMm,
    jianpuFooterProtectionMm,
    jianpuNoteFont,
    jianpuNoteWeight,
    jianpuNoteSizePercent,
    jianpuLyricSizePercent,
    jianpuTitleSizePercent,
    jianpuAnnotationSizePercent,
    jianpuPartGapPercent,
    jianpuVoiceGapPercent,
    jianpuLyricLineGapPercent,
    jianpuLyricNoteGapPercent,
    jianpuLayoutKey: jianpuLayoutKeyValue,
    jianpuLayoutRequest,
    enableOmrOcr,
    outputDir,
    jianpuAutoTranspose,
    ocrProvider,
    ocrProviderOptions,
    ocrApiKey,
    ocrApiKeySet,
    ocrBaseUrl,
    ocrModel,
    aiProvider,
    aiProviderOptions,
    aiApiKey,
    aiApiKeySet,
    aiBaseUrl,
    aiModel,
    assistantProvider,
    assistantProviderOptions,
    assistantApiKey,
    assistantApiKeySet,
    assistantBaseUrl,
    assistantModel,
    themeMode,
    showRecognitionOverlay,
    showOcrOverlay,
    loaded,
    loading,
    loadError,
    saving,
    saveError,
    draft,
    draftBaseline,
    draftReady,
    draftDirty,
    draftProviderDetails,
    providerDetailLoading,
    providerDetailError,
    load,
    beginEdit,
    discardDraft,
    applyDraft,
    sharedProviderKinds,
    setDraftApiKey,
    loadDraftProviderDetails,
    clearCache,
    loadCacheSize,
    relaunchApp,
    setThemeMode,
    setShowRecognitionOverlay,
    setShowOcrOverlay,
    apiKeyMissingVisible,
    apiKeyMissingKind,
    pendingOpenSettings,
    pendingSettingsCategory,
    notifyApiKeyMissing,
    clearApiKeyMissing,
    requestOpenSettings,
  }
})

function cloneDraft(draft: SettingsDraft): SettingsDraft {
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

function draftFingerprint(draft: SettingsDraft): string {
  return JSON.stringify(draft)
}

function normalizePath(value: string): string {
  return value.trim().replace(/\\/g, '/').replace(/\/+$/, '').toLowerCase()
}

function providerQuery(kind: ProviderKind, provider: string): SettingsQuery {
  if (kind === 'ocr') return { ocr_provider: provider }
  if (kind === 'ai') return { ai_provider: provider }
  return { assistant_provider: provider }
}

function providerDetailsFromResponse(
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

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
