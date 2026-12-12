import type { TextAttachmentUpdate } from '../models/workspace'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useLogStore } from '../stores/log'
import { convertApi } from '../api/convert'
import { ApiError, requireData } from '../api/client'
import { sameRenderFiles, saveMeasureJournal } from '../utils/measureEdits'
import type { TaskPage } from '../models/workspace'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { precedingMusicXmlPages } from '../utils/musicXmlBatch'
import { isRenderAborted } from '../utils/renderAbort'
import { ensureRecognizedPageTempoHeader, ensureRecognizedTempoHeader, replaceJianpuSectionBody } from '../utils/jianpuPageSections'
import { hashJianpuText } from '../utils/jianpuTextState'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import { createWorkspacePersistence } from '../utils/workspacePersistence'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import { useMeasureJournal } from './useMeasureJournal'
import { usePublicationState } from './usePublicationState'
import type { Ref } from 'vue'
import type { ConvertAction, useOutputErrors } from './useOutputErrors'

interface WorkspaceCommandsOptions {
  publication: ReturnType<typeof usePublicationState>
  journal: ReturnType<typeof useMeasureJournal>
  outputErrors: ReturnType<typeof useOutputErrors>
  jianpuText: Ref<string>
  confirmDiscardUnsaved: (action: 'reset') => Promise<boolean>
  editMode: Ref<boolean>
  cancelEditMode: () => void
  deletedEntityIds: Ref<Set<string>>
  candidateSelections: Ref<Record<string, string>>
  ensureCurrentMusicXml: () => Promise<void>
  currentBatchLocalIndex: Readonly<Ref<number>>
  workspacePersistence: ReturnType<typeof createWorkspacePersistence>
  errorLine: Ref<number>
  flushPendingEdits: (mode?: 'save' | 'preview' | 'persist') => Promise<boolean>
  canSaveCurrentPage: Readonly<Ref<boolean>>
}


/** 保存、还原和合并只对发起操作时的批次生效。切换前先提交草稿，再决定是否替换当前工作区。 */
export function useWorkspaceCommands({
  publication, journal, outputErrors, jianpuText, confirmDiscardUnsaved, editMode,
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
  const { handleMissingMusicxml, extractErrorLineFromMessage, actionLabel } = outputErrors

  function mergePendingRecognitionResults(): void {
    const pendingIds = new Set(store.currentBatchJianpuPendingPageIds)
    if (!pendingIds.size) return
    let merged = jianpuText.value
    store.currentBatchPages.forEach((page, pageIndex) => {
      if (!pendingIds.has(page.id)) return
      merged = replaceJianpuSectionBody(merged, pageIndex, page.jianpuText, page)
    })
    store.setBatchJianpuText(merged, true)
    store.clearBatchJianpuPendingPages()
    store.setBatchRenderPageFileIds([])
    setFinalSvgFileIds([])
    message.success(t('convert.editor.merged', { count: pendingIds.size }))
  }

  function rejectPendingRecognitionResults(): void {
    const batchId = store.currentBatchId
    const count = store.currentBatchJianpuPendingPageIds.length
    if (!batchId || !count || store.isBusy || layoutEditorOpen.value) return
    // Reuse the batch save cycle so the current score is kept and the pending IDs
    // are cleared in history when the user saves the decision.
    store.setBatchJianpuText(store.currentBatchJianpuText, true, batchId)
    store.clearBatchJianpuPendingPages(batchId)
    message.success(t('convert.editor.recognitionRejected', { count }))
  }

  async function resetAll(): Promise<void> {
    if (!(await confirmDiscardUnsaved('reset'))) return
    store.setBusy(true)
    try {
      if (editMode.value) cancelEditMode()
      deletedEntityIds.value = new Set()
      candidateSelections.value = {}

      await ensureCurrentMusicXml()
      const result = await requireData(convertApi.musicxmlToJianpu({
        musicxml_file_id: store.musicxmlFileId,
        preceding_pages: precedingMusicXmlPages(
          store.currentBatchPages, jianpuText.value, Math.max(0, currentBatchLocalIndex.value),
        ),
        target_key: settings.targetKey,
        accidental_mode: settings.accidentalMode,
        polyphony_mode: settings.polyphonyMode,
      }))
      const split = splitJianpuAndOcr(result.jianpu_text)
      const pageIndex = Math.max(0, currentBatchLocalIndex.value)
      const resetJianpuText = ensureRecognizedPageTempoHeader(
        split.jianpuText,
        pageIndex,
      )
      const alignment = reconcileTextAnchors(
        result.jianpu_text,
        resetJianpuText,
        result.text_anchors ?? [],
      )
      const textAnchorBaselineAnchors = alignment.reconciled
        ? alignment.anchors
        : (result.text_anchors ?? []).map((anchor) => ({ ...anchor, valid: false }))
      const page = store.currentPage
      if (page) {
        const pagePatch: Partial<TaskPage> = {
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
        const nextBatchText = ensureRecognizedTempoHeader(
          replaceJianpuSectionBody(
            jianpuText.value,
            pageIndex,
            resetJianpuText,
            { inputFileName: page.inputFileName },
          ),
        )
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
        store.patchPageById(page.id, pagePatch)
        store.setBatchJianpuText(nextBatchText, false)
      }
      store.setOcrText('')
      store.setBatchRenderPageFileIds([])
      store.setBatchRenderPageOcrTexts([], true)
      isViewingFinal.value = false
      setFinalSvgFileIds([])
      const resetWarnings = result.warnings ?? []
      for (const warning of resetWarnings) {
        log.addLog(warning, 'warn')
      }
      log.addLog(t('convert.message.resetLog'))
      message.success(t('convert.message.resetDone'))
    } catch (e: unknown) {
      const raw = e instanceof Error ? e.message : String(e)
      const msg = e instanceof ApiError ? handleMissingMusicxml(raw) : raw
      log.addError(t('convert.message.resetFailed', { msg }))
      message.error(msg)
    } finally {
      store.setBusy(false)
    }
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
      if (!batchId) throw new Error(t('convert.message.noBatch'))
      const saved = await workspacePersistence.saveBatch(store, batchId)
      const journal = measureJournal.value
      if (store.currentBatchId === batchId && journal && journal.text === saved.jianpu_text
        && sameRenderFiles(journal.fileIds, saved.render_page_file_ids ?? [])) {
        saveMeasureJournal(saved.id, journal, 'saved')
      }
      if (saved.manual_jianpu_id) {
        log.addLog(t(saved.pages[0]?.musicxml_file_id
          ? 'convert.message.savedManualJianpu'
          : 'convert.message.savedManualJianpuDraft'))
      } else {
        log.addLog(t('convert.message.savedOmr'))
      }
      message.success(t('convert.message.saved'))
      return true
    } catch (e: unknown) {
      if (isRenderAborted(e)) return false
      const raw = e instanceof Error ? e.message : String(e)
      errorLine.value = extractErrorLineFromMessage(raw)
      log.addError(t('convert.message.saveFailed', { msg: raw }))
      message.error(raw)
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
        log.addLog(t('convert.message.autoSaved', { action: actionLabel(action) }))
      }
      return true
    } catch (e: unknown) {
      if (isRenderAborted(e)) return false
      const msg = e instanceof Error ? e.message : String(e)
      log.addError(t('convert.message.autoSaveFailedLog', { action: actionLabel(action), msg }))
      message.error(t('convert.message.autoSaveFailedMsg', { action: actionLabel(action), msg }))
      return false
    } finally {
      store.setBusy(false)
    }
  }

  return {
    mergePendingRecognitionResults, rejectPendingRecognitionResults, resetAll, saveJianpu,
    handleOcrTextUpdate, handleTextAttachmentUpdate, persistUnsavedBeforeReplace,
  }
}
