import { notice, errorNotice, type LocalizedMessage } from '../i18n/notice'
import { nextTick, watch, onUnmounted } from 'vue'
import { findJianpuNoteSpans } from '../utils/jianpuPlayback'
import { useMessage } from 'naive-ui'
import { t, present } from '../i18n'
import { classifyKeyEdit, remapOffset } from '../utils/jianpuTranspose'
import { AutoTransposeGate } from '../utils/autoTransposeGate'
import { useSettingsStore } from '../stores/settings'
import { useLogStore } from '../stores/log'
import { jianpuApi } from '../api/jianpu'
import type { Ref } from 'vue'
import type { RekeySpanMapping } from '../utils/textAnchorTracking'
interface TransposeEmit {
  (event: 'update:modelValue', value: string): void
  (event: 'cursor-change', value: number): void
  (event: 'rekey-applied', value: { before: string; after: string; anchorMapping: RekeySpanMapping[] | null }): void
}
interface AutoTransposeOptions {
  props: Readonly<{ modelValue: string; readOnly?: boolean }>
  transposing: Ref<boolean>
  textareaRef: Ref<HTMLTextAreaElement | null>
  emit: TransposeEmit
}

/** 防抖期间记录转调前后的文本。保存前等待最后一次转调，过期响应不能覆盖新的编辑。 */
export function useAutoTranspose({ props, transposing, textareaRef, emit }: AutoTransposeOptions) {
  const settings = useSettingsStore()
  const logStore = useLogStore()
  const message = useMessage()

  // 自动转调：debounce 后把「编辑前 → 编辑后」交给后端重记谱。
  // 基线时机与竞态判定全部在 AutoTransposeGate 里，此处只负责计时器与 DOM。
  let keyChangeTimer: ReturnType<typeof setTimeout> | null = null
  let autoTransposeTask: Promise<void> | null = null
  const KEY_CHANGE_DEBOUNCE_MS = 600
  const autoTransposeGate = new AutoTransposeGate(classifyKeyEdit)

  function clearKeyChangeTimer(): void {
    if (keyChangeTimer !== null) {
      clearTimeout(keyChangeTimer)
      keyChangeTimer = null
    }
  }

  function scheduleKeyChangeCheck(before: string, after: string): void {
    clearKeyChangeTimer()
    if (!settings.jianpuAutoTranspose || !findJianpuNoteSpans(before).length) {
      autoTransposeGate.reset()
      return
    }
    autoTransposeGate.recordEdit(before, after)
    keyChangeTimer = setTimeout(() => {
      keyChangeTimer = null
      // The task reports failures; background execution must also consume rejection.
      void triggerAutoTranspose().catch(() => {})
    }, KEY_CHANGE_DEBOUNCE_MS)
  }

  // Keep the reason visible when automatic transposition cannot finish.
  const SKIP_MESSAGES: Record<string, string> = {
    parse_error: 'components.jianpuEditor.skipSyntaxError',
    unresolvable_key_change: 'components.jianpuEditor.skipUnresolvableKeyChange',
  }

  // 保存前调用：把待执行的转调立刻做完并等它落地，避免 debounce 落进保存窗口。
  // 刻意不用 cancel —— 丢掉待发转调会留下「新调号 + 未转调音符」的错谱，比报错更糟。
  async function flushPendingAutoTranspose(mode: 'save' | 'preview' | 'persist' = 'save'): Promise<void> {
    clearKeyChangeTimer()
    await nextTick()
    try {
      await triggerAutoTranspose(mode === 'persist' ? 'save' : mode)
    } catch (error) {
      const mayKeepSource = (mode === 'preview' && error instanceof UnresolvedKeyChangeError)
        || (mode !== 'save' && error instanceof InvalidTransposeSourceError)
      if (!mayKeepSource) throw error
    }
    await nextTick()
  }

  class TransposeError extends Error {
    constructor(readonly localized: LocalizedMessage) {
      super(present(localized))
    }
  }
  class UnresolvedKeyChangeError extends TransposeError {}
  class InvalidTransposeSourceError extends TransposeError {}

  function triggerAutoTranspose(mode: 'save' | 'preview' = 'save'): Promise<void> {
    if (autoTransposeTask) return autoTransposeTask
    autoTransposeTask = performAutoTranspose(mode).finally(() => {
      autoTransposeTask = null
    })
    return autoTransposeTask
  }

  async function performAutoTranspose(mode: 'save' | 'preview'): Promise<void> {
    if (!settings.jianpuAutoTranspose || props.readOnly) return
    const pending = autoTransposeGate.takePending(props.modelValue)
    if (pending === null) return
    const requestId = autoTransposeGate.beginRequest()
    // 转调期间锁定编辑器：响应落地前的任何输入都会让在途结果作废，
    // 还会留下「新调号 + 未转调音符」的错谱。
    transposing.value = true
    try {
      const result = await jianpuApi.rekeyText({
        text: pending.text,
        previous_text: pending.baseline,
      })
      if (props.readOnly) return
      if (!autoTransposeGate.acceptResponse(requestId, pending.text, props.modelValue)) {
        throw new TransposeError({ key: 'components.jianpuEditor.sheetChangedDuringTranspose' })
      }
      if (result.error) {
        throw result.error
      }
      const skipReason = result.data?.skip_reason
      if (skipReason) {
        const reason = {
          key: SKIP_MESSAGES[skipReason] ?? 'components.jianpuEditor.skipFallback',
          params: { reason: skipReason },
          detail: result.data?.skip_detail,
        }
        if (skipReason === 'parse_error') throw new InvalidTransposeSourceError(reason)
        if (skipReason === 'unresolvable_key_change' || skipReason === 'no_key_token') {
          throw new UnresolvedKeyChangeError(reason)
        }
        throw new TransposeError(reason)
      }
      const transposed = result.data?.transposed_text
      if (!transposed) {
        throw new TransposeError({ key: 'components.jianpuEditor.noTransposedText' })
      }
      if (transposed === pending.text) {
        autoTransposeGate.commitRequest()
        return
      }
      emit('rekey-applied', {
        before: pending.text,
        after: transposed,
        anchorMapping: result.data?.anchor_mapping ?? null,
      })
      // Queue the semantic marker before changing v-model so a synchronous
      // parent watcher cannot mistake this update for ordinary user input.
      applyTransposed(pending.text, transposed)
      autoTransposeGate.commitRequest()
    } catch (error: unknown) {
      autoTransposeGate.rollbackRequest(requestId)
      if (settings.jianpuAutoTranspose && props.modelValue === pending.text) {
        // Keep the failed edit retryable even after its debounce timer has fired.
        autoTransposeGate.recordEdit(pending.baseline, pending.text)
      }
      if (mode === 'preview' && (error instanceof UnresolvedKeyChangeError || error instanceof InvalidTransposeSourceError)) throw error
      const detail = errorNotice(error)
      logStore.addError(notice('components.jianpuEditor.transposeFailed', { detail }))
      message.warning(t('components.jianpuEditor.transposeIncomplete', { detail }))
      throw error
    } finally {
      transposing.value = false
    }
  }

  function applyTransposed(before: string, after: string): void {
    const el = textareaRef.value
    const cursor = el ? el.selectionStart : null
    const anchor = el ? el.selectionEnd : null
    emit('update:modelValue', after)
    if (cursor === null) return
    const nextStart = remapOffset(before, after, cursor)
    const nextEnd = anchor === null ? nextStart : remapOffset(before, after, anchor)
    emit('cursor-change', nextStart)
    nextTick(() => {
      const current = textareaRef.value
      if (!current) return
      current.selectionStart = nextStart
      current.selectionEnd = nextEnd
    })
  }

  // 禁用自动转调或退出批次时，取消待发编辑并让在途响应失效。
  watch([() => settings.jianpuAutoTranspose, () => props.readOnly], ([enabled, readOnly]) => {
    if (enabled && !readOnly) return
    clearKeyChangeTimer()
    autoTransposeGate.reset()
  })

  onUnmounted(() => {
    clearKeyChangeTimer()
    autoTransposeGate.reset()
  })
  return { scheduleKeyChangeCheck, flushPendingAutoTranspose }
}
