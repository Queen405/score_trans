import { notice, errorNotice } from '../i18n/notice'
import type { TextAttachmentUpdate } from '../models/workspace'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useLogStore } from '../stores/log'
import { convertApi } from '../api/convert'
import { ApiError, requireData } from '../api/client'
import { sameRenderFiles, saveMeasureJournal } from '../utils/measureEdits'
import type { MusicXmlToJianpuResponse } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { precedingMusicXmlPages } from '../utils/musicXmlBatch'
import { isRenderAborted } from '../utils/renderAbort'
import { ensureRecognizedPageTempoHeader, ensureRecognizedTempoHeader, replaceJianpuSectionBody } from '../utils/jianpuPageSections'
import { hashJianpuText } from '../utils/jianpuTextState'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import type { WorkspacePersistence } from './persistence/coordinator'
import { useMessage } from 'naive-ui'
import { t, present } from '../i18n'
import { useMeasureJournal } from './useMeasureJournal'
import { usePublicationState } from './usePublicationState'
import type { Ref } from 'vue'
import { computed, ref, shallowRef, watch } from 'vue'
import type { ConvertAction, useOutputErrors } from './useOutputErrors'

interface WorkspaceCommandsOptions {
  publication: ReturnType<typeof usePublicationState>
  journal: ReturnType<typeof useMeasureJournal>
  outputErrors: ReturnType<typeof useOutputErrors>
  jianpuText: Ref<string>
  editMode: Ref<boolean>
  cancelEditMode: () => void
  deletedEntityIds: Ref<Set<string>>
  candidateSelections: Ref<Record<string, string>>
  ensureCurrentMusicXml: () => Promise<void>
  currentBatchLocalIndex: Readonly<Ref<number>>
  workspacePersistence: WorkspacePersistence
  errorLine: Ref<number>
  flushPendingEdits: (mode?: 'save' | 'preview' | 'persist') => Promise<boolean>
  canSaveCurrentPage: Readonly<Ref<boolean>>
}

export interface RecognitionDiffState {
  original: string
  proposed: string
  pageCount: number
}

/** 保存、还原和合并只对发起操作时的批次生效。切换前先提交草稿，再决定是否替换当前工作区。 */
export function useWorkspaceCommands({
  publication, journal, outputErrors, jianpuText, editMode,
  cancelEditMode, deletedEntityIds, candidateSelections, ensureCurrentMusicXml,
  currentBatchLocalIndex, workspacePersistence, errorLine, flushPendingEdits,
  canSaveCurrentPage,
}: WorkspaceCommandsOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()
  const { setFinalSvgFileIds, layoutEditorOpen, isViewingFinal, ocrEditedRenderIds, finalSvgFileIds, finalRenderPageIndex } = publication
  const { measureJournal } = journal
  const { handleMissingMusicxml, extractErrorLine } = outputErrors
  const recognition = ref<RecognitionDiffState | null>(null)
  const pendingReset = shallowRef<{
    pageId: string
    initialOriginal: string
    initialBatchOriginal: string
    original: string
    proposed: string
    target: string
    result: MusicXmlToJianpuResponse
    resetJianpuText: string
  } | null>(null)
  const recognitionDiff = computed(() => pendingReset.value ?? recognition.value)
  watch([() => store.currentPage?.id, jianpuText, recognition], () => {
    const reset = pendingReset.value
    if (reset && (reset.pageId !== store.currentPage?.id || reset.original !== jianpuText.value || recognition.value)) {
      pendingReset.value = null
    }
  })
  const recognitionAcceptedText = ref<string | null>(null)
  const recognitionProposedText = ref<string | null>(null)

  function buildPendingRecognitionDiff(): RecognitionDiffState | null {
    const pendingIds = new Set(store.currentBatchJianpuPendingPageIds)
    if (!pendingIds.size) return null
    const baseline = recognitionAcceptedText.value ?? jianpuText.value
    let merged = recognitionProposedText.value ?? baseline
    if (recognitionProposedText.value === null) {
      store.currentBatchPages.forEach((page, pageIndex) => {
        if (pendingIds.has(page.id)) merged = replaceJianpuSectionBody(merged, pageIndex, page.jianpuText, page)
      })
      recognitionProposedText.value = merged
    }
    return { original: baseline, proposed: merged, pageCount: pendingIds.size }
  }

  watch(
    [() => store.currentBatchJianpuPendingPageIds.join(','), jianpuText],
    ([pendingKey], [previousKey]) => {
      if (pendingKey !== previousKey && pendingKey !== '') {
        recognitionAcceptedText.value = null
        recognitionProposedText.value = null
      }
      const next = buildPendingRecognitionDiff()
      if (!next) {
        recognitionAcceptedText.value = null
        recognitionProposedText.value = null
      }
      recognition.value = next
    },
    { immediate: true },
  )

  function acceptPendingRecognitionResults(): void | Promise<void> {
    const proposed = recognitionDiff.value?.proposed
    if (proposed === undefined || store.isBusy || layoutEditorOpen.value) return
    return applyRecognitionDiffText(proposed, proposed)
  }

  function applyRecognitionDiffText(text: string, proposed: string): void | Promise<void> {
    if (pendingReset.value) return decideReset(text, proposed)
    const pendingIds = store.currentBatchJianpuPendingPageIds
    if (!pendingIds.length) return
    recognitionAcceptedText.value = text
    recognitionProposedText.value = proposed
    store.setBatchJianpuText(text, true)
    const next = buildPendingRecognitionDiff()
    // Rejecting a block leaves the editor text unchanged, so its watcher may not run.
    recognition.value = next
    if (!next || next.original === next.proposed) {
      store.clearBatchJianpuPendingPages()
      store.setBatchRenderPageFileIds([])
      setFinalSvgFileIds([])
      recognition.value = null
      recognitionAcceptedText.value = null
      recognitionProposedText.value = null
      message.success(t('convert.editor.merged', { count: pendingIds.length }))
    }
  }

  function rejectPendingRecognitionResults(): void {
    if (pendingReset.value) {
      const reset = pendingReset.value
      if (store.currentBatchJianpuText !== reset.initialBatchOriginal) {
        store.setBatchJianpuText(reset.initialBatchOriginal, true)
        store.setBatchRenderPageFileIds([])
        setFinalSvgFileIds([])
      }
      pendingReset.value = null
      return
    }
    const batchId = store.currentBatchId
    const count = store.currentBatchJianpuPendingPageIds.length
    if (!batchId || !count || store.isBusy || layoutEditorOpen.value) return
    // Reuse the batch save cycle so the current score is kept and the pending IDs
    // are cleared in history when the user saves the decision.
    store.setBatchJianpuText(store.currentBatchJianpuText, true, batchId)
    store.clearBatchJianpuPendingPages(batchId)
    recognition.value = null
    recognitionAcceptedText.value = null
    recognitionProposedText.value = null
    message.success(t('convert.editor.recognitionRejected', { count }))
  }

  async function resetAll(): Promise<void> {
    const page = store.currentPage
    if (!page || store.isBusy || pendingReset.value || store.currentBatchJianpuPendingPageIds.length) return
    store.setBusy(true)
    try {
      if (!(await flushPendingEdits('preview')) || store.currentPage?.id !== page.id) return
      await ensureCurrentMusicXml()
      if (store.currentPage?.id !== page.id) return
      const original = jianpuText.value
      const pageIndex = Math.max(0, currentBatchLocalIndex.value)
      const isCurrent = () => store.currentPage?.id === page.id && jianpuText.value === original
        && !store.currentBatchJianpuPendingPageIds.length
      const result = await requireData(convertApi.musicxmlToJianpu({
        musicxml_file_id: store.musicxmlFileId,
        preceding_pages: precedingMusicXmlPages(
          store.currentBatchPages, original, pageIndex,
        ),
        target_key: settings.targetKey,
        accidental_mode: settings.accidentalMode,
        polyphony_mode: settings.polyphonyMode,
      }))
      const split = splitJianpuAndOcr(result.jianpu_text)
      if (!isCurrent()) return
      const resetJianpuText = ensureRecognizedPageTempoHeader(split.jianpuText, pageIndex)
      const nextBatchText = ensureRecognizedTempoHeader(
        replaceJianpuSectionBody(original, pageIndex, resetJianpuText, page),
      )
      if (original === nextBatchText) return
      isViewingFinal.value = false
      pendingReset.value = {
        pageId: page.id,
        initialOriginal: original,
        initialBatchOriginal: store.currentBatchJianpuText,
        original,
        proposed: nextBatchText,
        target: nextBatchText,
        result,
        resetJianpuText,
      }
    } catch (e: unknown) {
      reportResetError(e)
    } finally {
      store.setBusy(false)
    }
  }

  function reportResetError(error: unknown): void {
    const msg = handleMissingMusicxml(error)
    log.addError(notice('convert.message.resetFailed', { msg }))
    message.error(present(msg))
  }

  async function decideReset(text: string, proposed: string): Promise<void> {
    const reset = pendingReset.value
    const page = store.currentPage
    if (!reset || page?.id !== reset.pageId || store.isBusy) return
    if (text !== reset.target) {
      pendingReset.value = text === proposed ? null : { ...reset, original: text, proposed }
      if (text !== reset.original) {
        store.setBatchJianpuText(text, true)
        store.setBatchRenderPageFileIds([])
        setFinalSvgFileIds([])
      }
      return
    }
    store.setBusy(true)
    try {
      const patch = await resetPagePatch(reset.result, reset.resetJianpuText)
      if (pendingReset.value !== reset || store.currentPage?.id !== reset.pageId) return
      pendingReset.value = null
      await commitReset(page, patch, text, reset.result)
    } catch (e: unknown) {
      reportResetError(e)
    } finally {
      store.setBusy(false)
    }
  }

  async function resetPagePatch(result: MusicXmlToJianpuResponse, resetJianpuText: string): Promise<Partial<TaskPage>> {
    const alignment = reconcileTextAnchors(
      result.jianpu_text,
      resetJianpuText,
      result.text_anchors ?? [],
    )
    const textAnchorBaselineAnchors = alignment.reconciled
      ? alignment.anchors
      : (result.text_anchors ?? []).map((anchor) => ({ ...anchor, valid: false }))
    return {
      jianpuText: resetJianpuText,
      jianpuDirty: false,
      ocrText: '',
      textAttachments: [],
      textAnchors: textAnchorBaselineAnchors.map((anchor) => ({ ...anchor })),
      textAnchorBaselineText: resetJianpuText,
      textAnchorBaselineAnchors,
      textHash: await hashJianpuText(resetJianpuText),
      workingMusicxml: store.originalMusicxml,
      deletedSourceIds: [],
      recognitionCandidateSelections: {},
    }
  }

  async function commitReset(
    page: TaskPage, pagePatch: Partial<TaskPage>, nextBatchText: string, result: MusicXmlToJianpuResponse,
  ): Promise<void> {
    if (page.batchId) {
      await workspacePersistence.saveBatch(store, page.batchId, 'reset', {
        pages: store.currentBatchPages.map((entry) =>
          entry.id === page.id ? { ...entry, ...pagePatch } : entry,
        ),
        jianpuText: nextBatchText,
        renderPageFileIds: [],
        renderPageOcrTexts: [],
        renderOutputStale: true,
        renderLayoutKey: '',
      })
    }
    if (store.currentPage?.id !== page.id) return
    if (editMode.value) cancelEditMode()
    deletedEntityIds.value = new Set()
    candidateSelections.value = {}
    store.patchPageById(page.id, pagePatch)
    store.setBatchJianpuText(nextBatchText, false)
    store.setOcrText('')
    store.setBatchRenderPageFileIds([])
    store.setBatchRenderPageOcrTexts([], true)
    isViewingFinal.value = false
    setFinalSvgFileIds([])
    for (const warning of result.warnings ?? []) log.addLog(warning, 'warn')
    log.addLog(notice('convert.message.resetLog'))
    message.success(t('convert.message.resetDone'))
  }

  async function saveJianpu(): Promise<boolean> {
    if (store.isBusy) return false
    store.setBusy(true)
    errorLine.value = -1
    try {
      if (!(await flushPendingEdits('persist'))) return false
      if (!canSaveCurrentPage.value) {
        message.warning(t('convert.message.nothingToSave'))
        return false
      }
      const batchId = store.currentBatchId
      if (!batchId) throw new ApiError({ key: 'convert.message.noBatch' })
      const saved = await workspacePersistence.saveBatch(store, batchId)
      const journal = measureJournal.value
      if (store.currentBatchId === batchId && journal && journal.text === saved.jianpu_text
        && sameRenderFiles(journal.fileIds, saved.render_page_file_ids ?? [])) {
        saveMeasureJournal(saved.id, journal, 'saved')
      }
      if (saved.manual_jianpu_id) {
        log.addLog(notice(saved.pages[0]?.musicxml_file_id
          ? 'convert.message.savedManualJianpu'
          : 'convert.message.savedManualJianpuDraft'))
      } else {
        log.addLog(notice('convert.message.savedOmr'))
      }
      message.success(t('convert.message.saved'))
      return true
    } catch (e: unknown) {
      if (isRenderAborted(e)) return false
      const raw = errorNotice(e)
      errorLine.value = extractErrorLine(e)
      log.addError(notice('convert.message.saveFailed', { msg: raw }))
      message.error(present(raw))
      return false
    } finally {
      store.setBusy(false)
    }
  }

  function handleOcrTextUpdate(value: string): void {
    ocrEditedRenderIds.value = finalSvgFileIds.value
    store.setBatchRenderPageOcrText(finalRenderPageIndex.value, value, true)
  }

  function handleTextAttachmentUpdate(update: TextAttachmentUpdate): void {
    const page = store.currentBatchPages[update.sourcePageIndex]
    if (!page) return
    const target = page.textAttachments.find(
      (attachment) => attachment.id === update.sourceAttachmentId,
    )
    if (!target) return

    const textAttachments = update.deleted
      ? page.textAttachments.filter((attachment) => attachment.id !== target.id)
      : page.textAttachments.map((attachment) => {
        if (attachment.id !== target.id) return attachment
        return {
          ...attachment,
          text: update.text ?? attachment.text,
          font_size: update.fontSize ?? attachment.font_size,
          anchor: {
            ...attachment.anchor,
            offset_x: update.offsetX ?? attachment.anchor.offset_x,
            offset_y: update.offsetY ?? attachment.anchor.offset_y,
          },
        }
      })
    store.patchPageById(page.id, { textAttachments })
    store.markBatchAttachmentUserEdited(page.batchId)
  }

  // loadBatch 会整页替换当前批次。切走前先保存仍有历史目标的编辑；没有本地批次
  // 或历史目标已被删除时保留现场，等目标成功加载后再随工作区替换一起丢弃。
  async function persistUnsavedBeforeReplace(action: ConvertAction): Promise<boolean> {
    store.setBusy(true)
    try {
      if (!(await flushPendingEdits('persist'))) return false
      if (!store.hasUnsavedChanges) return true
      const result = await workspacePersistence.saveAllUnsavedBatches(store, {
        mode: 'discard',
      })
      if (result.savedBatchIds.length) {
        log.addLog(notice('convert.message.autoSaved', { action: { key: `convert.action.${action}` } }))
      }
      return true
    } catch (e: unknown) {
      if (isRenderAborted(e)) return false
      const msg = errorNotice(e)
      log.addError(notice('convert.message.autoSaveFailedLog', { action: { key: `convert.action.${action}` }, msg }))
      message.error(t('convert.message.autoSaveFailedMsg', { action: { key: `convert.action.${action}` }, msg }))
      return false
    } finally {
      store.setBusy(false)
    }
  }

  return {
    recognitionDiff, pendingReset, acceptPendingRecognitionResults, applyRecognitionDiffText,
    rejectPendingRecognitionResults, resetAll, saveJianpu,
    handleOcrTextUpdate, handleTextAttachmentUpdate, persistUnsavedBeforeReplace,
  }
}
