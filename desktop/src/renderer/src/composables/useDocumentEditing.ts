import { ref, watch, onUnmounted } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useSyntaxDiagnosticsStore } from '../stores/syntaxDiagnostics'
import { readMeasureJournal } from '../utils/measureEdits'
import { useLiveJianpuPreview } from './useLiveJianpuPreview'
import { loadRenderPageIndex } from './useViewPersistence'
import { clearedTranscriptionPageIds } from '../utils/musicXmlBatch'
import { useTextAnchors, type RekeyAppliedPayload } from './useTextAnchors'
import { useMeasureJournal } from './useMeasureJournal'
import { usePublicationState } from './usePublicationState'
import type { Ref } from 'vue'

interface DocumentEditingOptions {
  publication: ReturnType<typeof usePublicationState>
  journal: ReturnType<typeof useMeasureJournal>
  jianpuText: Ref<string>
  closeLayoutEditor: () => void
  errorLine: Ref<number>
}

/** 区分程序回填与用户输入。同一轮更新中，只有和回填内容完全一致的文本才跳过脏标记。 */
export function useDocumentEditing({ publication, journal, jianpuText, closeLayoutEditor, errorLine }: DocumentEditingOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const syntaxStore = useSyntaxDiagnosticsStore()
  const { initialMeasureNumber, currentLayoutConfig, isViewingFinal, ocrEditedRenderIds, finalRenderPageIndex, layoutEditorOpen, currentHistoryBatchId, setFinalSvgFileIds } = publication
  const { cachedMeasureIndexes, restoredMeasurePreviews, measureIndex, measureJournal, inlineMeasureEditText, clearMeasureJournal } = journal

  const livePreview = useLiveJianpuPreview()
  onUnmounted(livePreview.dispose)
  const { svg: livePreviewSvg, error: livePreviewError, warnings: livePreviewWarnings, loading: livePreviewLoading } = livePreview
  const liveRenderEnabled = ref(true)

  // 加载文本时浏览器可能把文本框光标移到末尾，预览仍从首小节开始。
  const liveCursorOffset = ref(0)
  const { updateTextAnchorsAfterEdit, updateTextAnchorsAfterRekey } = useTextAnchors()

  const pendingRekeyApplied = ref<RekeyAppliedPayload | null>(null)
  const initialMeasureNumberStorageKey = 'score-trans.initial-measure-number'

  // A token identifies exactly one value copied from workspace state. Unlike a
  // nextTick flag, it cannot suppress an unrelated user edit in the same flush.
  let editorSyncGeneration = 0
  let pendingExternalEditorSync: { generation: number; text: string } | null = null

  function initialMeasureNumberKey(batchId: string | null): string {
    return `${initialMeasureNumberStorageKey}.${batchId || 'current'}`
  }

  function loadInitialMeasureNumber(batchId: string | null): number {
    const raw = Number.parseInt(localStorage.getItem(initialMeasureNumberKey(batchId)) || '', 10)
    return Number.isInteger(raw) && raw >= 1 ? raw : 1
  }

  watch(
    [
      jianpuText, liveCursorOffset, liveRenderEnabled, initialMeasureNumber,
      () => store.currentBatchId, () => currentLayoutConfig.value.jianpu_break_beams_at_beat,
      () => currentLayoutConfig.value.jianpu_note_font, () => currentLayoutConfig.value.jianpu_note_weight,
      isViewingFinal,
    ],
    ([text, cursorOffset, enabled, initialNumber, documentId]) => {
      livePreview.update({
        documentId,
        enabled: enabled && !isViewingFinal.value,
        request: {
          jianpu_text: text,
          cursor_offset: cursorOffset,
          measure_number_mode: 'none',
          initial_measure_number: initialNumber,
          jianpu_break_beams_at_beat: currentLayoutConfig.value.jianpu_break_beams_at_beat,
          jianpu_note_font: currentLayoutConfig.value.jianpu_note_font,
          jianpu_note_weight: currentLayoutConfig.value.jianpu_note_weight,
        },
      })
    }, { flush: 'post', immediate: true },
  )
  function toggleLiveRender(): void {
    liveRenderEnabled.value = !liveRenderEnabled.value
  }

  watch(() => store.currentBatchId, (batchId) => {
    ocrEditedRenderIds.value = null
    isViewingFinal.value = false
    finalRenderPageIndex.value = loadRenderPageIndex(batchId) ?? 0
    liveCursorOffset.value = 0
    if (layoutEditorOpen.value) closeLayoutEditor()
    syntaxStore.resetForDocument(store.currentBatchJianpuText)
    errorLine.value = -1
    // Boxes belong to the previous batch's render; keeping them would attach hot
    // zones to the wrong measures.
    cachedMeasureIndexes.clear()
    restoredMeasurePreviews.clear()
    measureIndex.value = { fileId: '', boxes: [] }
    const historyId = currentHistoryBatchId()
    measureJournal.value = historyId
      ? readMeasureJournal(historyId, store.currentBatchRenderPageFileIds, store.currentBatchJianpuText)
      : null
    initialMeasureNumber.value = loadInitialMeasureNumber(batchId)
  }, { immediate: true })
  watch(initialMeasureNumber, (value) => {
    const normalized = typeof value === 'number' && Number.isInteger(value) && value >= 1
      ? value
      : 1
    if (value !== normalized) {
      initialMeasureNumber.value = normalized
      return
    }
    // 与当前批次已持久化的值一致说明是批次切换/初始化加载，不是用户修改，
    // 此时不能让已有渲染失效。
    const changed = loadInitialMeasureNumber(store.currentBatchId) !== normalized
    localStorage.setItem(
      initialMeasureNumberKey(store.currentBatchId),
      String(normalized),
    )
    if (changed) {
      store.setBatchRenderPageFileIds([])
      setFinalSvgFileIds([])
    }
  })

  watch(() => store.currentBatchJianpuText, (v) => {
    if (v !== jianpuText.value) {
      const generation = ++editorSyncGeneration
      pendingExternalEditorSync = { generation, text: v }
      jianpuText.value = v
    }
  }, { immediate: true })
  watch(jianpuText, (v, previous) => {
    const isInlineMeasureEdit = v === inlineMeasureEditText.value
    inlineMeasureEditText.value = null
    const isExternalSync = pendingExternalEditorSync?.text === v
    if (isExternalSync) {
      pendingExternalEditorSync = null
      if (measureJournal.value && measureJournal.value.text !== v) {
        clearMeasureJournal()
        store.setBatchRenderOutputStale(true)
        measureIndex.value = { fileId: '', boxes: [] }
      }
    }
    if (isExternalSync) pendingRekeyApplied.value = null
    const rekey = pendingRekeyApplied.value
    const isRekeySync = !!rekey
      && rekey.before === previous
      && rekey.after === v
    if (isRekeySync) pendingRekeyApplied.value = null
    if (store.currentBatchId && v !== store.currentBatchJianpuText) {
      const isUserEdit = !isExternalSync && !isRekeySync
      const shouldMarkDirty = !isExternalSync
      if (isRekeySync && rekey) {
        updateTextAnchorsAfterRekey(rekey)
      } else if (isUserEdit) {
        updateTextAnchorsAfterEdit(previous ?? '', v)
        for (const pageId of clearedTranscriptionPageIds(store.currentBatchPages, previous ?? '', v)) {
          store.markBatchJianpuPagePending(pageId)
        }
      }
      store.setBatchJianpuText(v, shouldMarkDirty)
      if ((isUserEdit || isRekeySync) && !isInlineMeasureEdit) {
        clearMeasureJournal()
        store.setBatchRenderPageFileIds([])
        setFinalSvgFileIds([])
      }
      errorLine.value = -1
    }
    if (isInlineMeasureEdit) void syntaxStore.validate(v)
    else syntaxStore.schedule(v)
  }, { immediate: true })

  function handleRekeyApplied(payload: RekeyAppliedPayload): void {
    pendingRekeyApplied.value = payload
  }

  watch(() => settings.jianpuMeasureDurationCheck, () => {
    syntaxStore.resetForDocument(jianpuText.value)
  })

  return {
    livePreviewSvg, livePreviewError, livePreviewWarnings,
    livePreviewLoading, liveRenderEnabled, liveCursorOffset, toggleLiveRender,
    handleRekeyApplied,
  }
}
