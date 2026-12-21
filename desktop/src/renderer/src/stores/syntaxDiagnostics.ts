import { computed, onScopeDispose, ref } from 'vue'
import { defineStore } from 'pinia'
import { syntaxApi } from '../api/syntax'
import type { LocalizedMessage } from '../i18n/notice'
import type { SyntaxDiagnostic } from '../models/types'
import type { LyricLineSummary } from '../models/contracts'

const VALIDATION_DEBOUNCE_MS = 400
const DIAGNOSTIC_HIGHLIGHT_MS = 3000
const TRUNCATED_MARKER_ID = 'syntax-warning-truncated'

/** 仅持有当前编辑器的一次定时任务或在途请求。正文以外的校验条件变化由 Store 显式失效。 */
function createValidationQueue(
  request: (text: string, signal: AbortSignal) => Promise<void>, isValidated: (text: string) => boolean,
) {
  const loading = ref(false)
  let scheduled: { text: string; timer: ReturnType<typeof setTimeout> } | null = null
  let inFlight: { text: string; controller: AbortController; done: Promise<void> } | null = null

  function cancelPending(): void {
    if (scheduled) clearTimeout(scheduled.timer)
    scheduled = null
    inFlight?.controller.abort()
    inFlight = null
    loading.value = false
  }

  function validate(text: string): Promise<void> {
    if (inFlight?.text === text) return inFlight.done
    cancelPending()
    if (isValidated(text)) return Promise.resolve()
    const controller = new AbortController()
    loading.value = !!text.trim()
    const done = request(text, controller.signal).finally(() => {
      if (controller.signal.aborted) return
      inFlight = null
      loading.value = false
    })
    inFlight = { text, controller, done }
    return done
  }

  function schedule(text: string): void {
    if (scheduled?.text === text || inFlight?.text === text) return
    // 正文一变就让上一份校验失效，防抖等待期间也不能接收它的结果。
    cancelPending()
    if (isValidated(text)) return
    scheduled = { text, timer: setTimeout(() => { void validate(text) }, VALIDATION_DEBOUNCE_MS) }
  }

  return { cancelPending, loading, schedule, validate }
}

export const useSyntaxDiagnosticsStore = defineStore('syntaxDiagnostics', () => {
  const editorSessionId = crypto.randomUUID()
  const diagnostics = ref<SyntaxDiagnostic[]>([])
  const validatedText = ref<string | null>(null)
  const lyrics = ref<LyricLineSummary[]>([])
  const error = ref<LocalizedMessage | null>(null)
  const activeId = ref<string | null>(null)
  const selectionVersion = ref(0)
  let highlightTimer: ReturnType<typeof setTimeout> | null = null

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

  const { cancelPending, loading, schedule, validate } = createValidationQueue(
    requestValidation, text => validatedText.value === text,
  )

  function resetForDocument(text: string): void {
    clear()
    schedule(text)
  }

  function clear(): void {
    cancelPending()
    diagnostics.value = []
    validatedText.value = null
    lyrics.value = []
    clearActive()
    selectionVersion.value += 1
    error.value = null
  }

  async function requestValidation(text: string, signal: AbortSignal): Promise<void> {
    error.value = null
    if (!text.trim()) {
      diagnostics.value = []
      lyrics.value = []
      validatedText.value = text
      clearActive()
      return
    }
    const result = await syntaxApi.validate({ jianpu_text: text, editor_session_id: editorSessionId }, signal)
    if (signal.aborted) return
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

  onScopeDispose(clear)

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
    resetForDocument,
    validate,
    schedule,
    setActive,
  }
})
