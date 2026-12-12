import { computed, onScopeDispose, ref } from 'vue'
import { defineStore } from 'pinia'
import { syntaxApi } from '../api/syntax'
import type { LocalizedMessage } from '../i18n/notice'
import type { SyntaxDiagnostic } from '../models/types'
import type { LyricLineSummary } from '../models/contracts'

const VALIDATION_DEBOUNCE_MS = 400
const DIAGNOSTIC_HIGHLIGHT_MS = 3000
const TRUNCATED_MARKER_ID = 'syntax-warning-truncated'

export const useSyntaxDiagnosticsStore = defineStore('syntaxDiagnostics', () => {
  const diagnostics = ref<SyntaxDiagnostic[]>([])
  const validatedText = ref<string | null>(null)
  const lyrics = ref<LyricLineSummary[]>([])
  const loading = ref(false)
  const error = ref<LocalizedMessage | null>(null)
  const activeId = ref<string | null>(null)
  const selectionVersion = ref(0)
  let sequence = 0
  let timer: ReturnType<typeof setTimeout> | null = null
  let highlightTimer: ReturnType<typeof setTimeout> | null = null
  let controller: AbortController | null = null

  const errorCount = computed(() => diagnostics.value.filter((item) => item.severity === 'error').length)
  const warningCount = computed(() => (
    diagnostics.value.filter((item) => item.severity === 'warning' && item.id !== TRUNCATED_MARKER_ID).length
  ))
  const hideWarnings = ref(false)
  const visibleDiagnostics = computed(() => (
    hideWarnings.value
      ? diagnostics.value.filter((item) => item.severity !== 'warning')
      : diagnostics.value
  ))

  function toggleHideWarnings(): void {
    hideWarnings.value = !hideWarnings.value
    if (
      hideWarnings.value
      && activeId.value !== null
      && diagnostics.value.some((item) => item.id === activeId.value && item.severity === 'warning')
    ) {
      setActive(null)
    }
  }

  function clear(): void {
    sequence += 1
    if (timer !== null) clearTimeout(timer)
    timer = null
    controller?.abort()
    controller = null
    diagnostics.value = []
    validatedText.value = null
    lyrics.value = []
    clearActive()
    selectionVersion.value += 1
    error.value = null
    loading.value = false
  }

  async function validate(text: string): Promise<void> {
    if (timer !== null) clearTimeout(timer)
    timer = null
    const requestSequence = ++sequence
    controller?.abort()
    controller = new AbortController()
    if (!text.trim()) {
      diagnostics.value = []
      validatedText.value = text
      lyrics.value = []
      clearActive()
      error.value = null
      loading.value = false
      return
    }
    loading.value = true
    error.value = null
    const result = await syntaxApi.validate({ jianpu_text: text }, controller.signal)
    if (requestSequence !== sequence) return
    loading.value = false
    if (result.error) {
      if (result.error.code === 'aborted') return
      diagnostics.value = []
      validatedText.value = null
      lyrics.value = []
      clearActive()
      error.value = result.error.localized
      return
    }
    diagnostics.value = result.data.diagnostics
    validatedText.value = text
    lyrics.value = result.data.lyrics ?? []
    if (!diagnostics.value.some((item) => item.id === activeId.value)) clearActive()
  }

  function schedule(text: string): void {
    if (timer !== null) clearTimeout(timer)
    timer = setTimeout(() => {
      timer = null
      void validate(text)
    }, VALIDATION_DEBOUNCE_MS)
  }

  function clearActive(): void {
    if (highlightTimer !== null) clearTimeout(highlightTimer)
    highlightTimer = null
    activeId.value = null
  }

  function setActive(id: string | null): void {
    clearActive()
    activeId.value = id
    selectionVersion.value += 1
    if (id !== null) highlightTimer = setTimeout(clearActive, DIAGNOSTIC_HIGHLIGHT_MS)
  }

  onScopeDispose(clearActive)

  return {
    diagnostics,
    validatedText,
    lyrics,
    visibleDiagnostics,
    loading,
    error,
    activeId,
    selectionVersion,
    errorCount,
    warningCount,
    hideWarnings,
    toggleHideWarnings,
    clear,
    validate,
    schedule,
    setActive,
  }
})
