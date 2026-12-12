import { useSettingsStorage } from './settingsStorage'
import { requireData } from '../api/client'
import { defineStore } from 'pinia'
import { computed, reactive, ref, toRefs } from 'vue'
import { settingsApi } from '../api/settings'
import { locale, setLocale } from '../i18n'
import type { LlmProviderOption, SettingsResponse, ThemeMode } from '../models/types'
import {
  readPreferences, providerKinds, THEME_MODE_KEY, SHOW_RECOGNITION_OVERLAY_KEY,
  SHOW_OCR_OVERLAY_KEY, loadThemeMode, loadBooleanPreference, saveBooleanPreference,
  emptyProviderDetails, cloneDraft, draftFingerprint, providerQuery,
  providerDetailsFromResponse, errorMessage, type ProviderKind, type SettingsDraft,
  type ProviderDraftDetails,
} from './settingsDraft'

export const useSettingsStore = defineStore('settings', () => {
  const current = reactive(readPreferences({}))
  const { layout: jianpuLayoutRequest, ...preferences } = toRefs(current)
  const jianpuBreakBeamsAtBeat = computed(() => current.layout.jianpu_break_beams_at_beat)
  const {
    dataDir, cacheDir, activeDataDir, activeCacheDir, storageConfigPath, storageRestartRequired,
    cacheSizeBytes, cacheSizeAvailable, cacheSizeLoading, cacheSizeError,
    loadCacheSize, clearCache, relaunchApp, loadStoragePaths, saveWithStorage,
  } = useSettingsStorage()

  const agnes = { ...emptyProviderDetails(), provider: 'agnes_3_0_flash', baseUrl: 'https://apihub.agnes-ai.com/v1', model: 'agnes-3.0-flash' }
  const providerDefaults = {
    ocr: {
      ...emptyProviderDetails(), provider: 'siliconflow_deepseek_ocr',
      baseUrl: 'https://api.siliconflow.cn/v1', model: 'deepseek-ai/DeepSeek-OCR',
    },
    ai: agnes,
    assistant: agnes,
  }
  const savedProviders = reactive({ ...providerDefaults })
  const providerOptions = reactive<Record<ProviderKind, LlmProviderOption[]>>({ ocr: [], ai: [], assistant: [] })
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

  const draft = reactive(currentDraft())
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

  const draftDirty = computed(
    () => draftReady.value && !!draftBaseline.value && draftFingerprint(draft) !== draftFingerprint(draftBaseline.value),
  )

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

  function currentDraft(): SettingsDraft {
    function providerDraft(kind: ProviderKind) {
      const { provider, apiKey } = savedProviders[kind]
      return { provider, apiKey }
    }
    return {
      ...current,
      layout: { ...current.layout },
      dataDir: dataDir.value,
      cacheDir: cacheDir.value,
      providers: { ocr: providerDraft('ocr'), ai: providerDraft('ai'), assistant: providerDraft('assistant') },
      locale: locale.value,
      themeMode: themeMode.value,
      showRecognitionOverlay: showRecognitionOverlay.value,
      showOcrOverlay: showOcrOverlay.value,
    }
  }

  function beginEdit(): void {
    // 保持面板引用的草稿对象不变，嵌套布局和供应商密钥必须与已保存值隔离。
    Object.assign(draft, currentDraft())
    for (const kind of providerKinds) {
      providerLoadVersion[kind]++
      providerDetailLoading[kind] = false
      Object.assign(draftProviderDetails[kind], savedProviders[kind])
      providerDetailError[kind] = null
    }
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
      const data = await saveWithStorage(next.dataDir, next.cacheDir, () => requireData(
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
          measure_number_mode: next.measureNumberMode,
          jianpu_syntax_highlight: next.jianpuSyntaxHighlight,
          jianpu_measure_duration_check: next.jianpuMeasureDurationCheck,
          ...next.layout,
          enable_omr_ocr: next.enableOmrOcr,
          jianpu_auto_transpose: next.jianpuAutoTranspose,
          ocr_provider: changedProvider('ocr'),
          ocr_api_key: changedKey('ocr'),
          ai_provider: changedProvider('ai'),
          ai_api_key: changedKey('ai'),
          assistant_provider: changedProvider('assistant'),
          assistant_api_key: changedKey('assistant'),
        }),
      ))
      applySettings(data)
      setThemeMode(next.themeMode)
      setShowRecognitionOverlay(next.showRecognitionOverlay)
      setShowOcrOverlay(next.showOcrOverlay)
      if (next.locale !== locale.value) setLocale(next.locale)
      beginEdit()
      return storageRestartRequired.value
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
    Object.assign(draftProviderDetails[kind], {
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
      Object.assign(draftProviderDetails[kind], details)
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

  function applySettings(data: SettingsResponse): void {
    Object.assign(current, readPreferences(data))
    activeDataDir.value = data.data_dir ?? ''
    activeCacheDir.value = data.cache_dir ?? data.work_dir ?? ''
    if (!dataDir.value) dataDir.value = activeDataDir.value
    if (!cacheDir.value) cacheDir.value = activeCacheDir.value
    for (const kind of providerKinds) {
      const defaults = providerDefaults[kind]
      const provider = data[`${kind}_provider`] ?? defaults.provider
      savedProviders[kind] = {
        ...providerDetailsFromResponse(kind, provider, data),
        baseUrl: data[`${kind}_base_url`] ?? defaults.baseUrl,
        model: data[`${kind}_model`] ?? defaults.model,
      }
      providerOptions[kind] = data[`${kind}_provider_options`] ?? []
    }
  }

  return {
    ...preferences,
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
    jianpuLayoutRequest,
    jianpuBreakBeamsAtBeat,
    providerOptions,
    savedProviders,
    ocrApiKeySet: computed(() => savedProviders.ocr.apiKeySet),
    aiApiKeySet: computed(() => savedProviders.ai.apiKeySet),
    assistantApiKeySet: computed(() => savedProviders.assistant.apiKeySet),
    themeMode,
    showRecognitionOverlay,
    showOcrOverlay,
    loaded,
    loading,
    loadError,
    saving,
    saveError,
    draft,
    draftReady,
    draftBaseline,
    sharedProviderKinds,
    setDraftApiKey,
    draftDirty,
    draftProviderDetails,
    providerDetailLoading,
    providerDetailError,
    load,
    beginEdit,
    discardDraft,
    applyDraft,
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
