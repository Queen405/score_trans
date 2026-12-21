import { notice } from '../i18n/notice'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useLogStore } from '../stores/log'
import { convertApi } from '../api/convert'
import type { MusicXmlToJianpuResponse } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { precedingMusicXmlPages } from '../utils/musicXmlBatch'
import { ensureRecognizedPageTempoHeader, ensureRecognizedTempoHeader, replaceJianpuSectionBody } from '../utils/jianpuPageSections'
import { hashJianpuText } from '../utils/jianpuTextState'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import { useMessage } from 'naive-ui'
import { t, present } from '../i18n'
import { requireData } from '../api/client'
import { shallowRef, watch, type Ref } from 'vue'
import type { RecognitionDiffState, WorkspaceCommandsOptions } from './useWorkspaceCommands'

export interface PageReset {
  pageId: string
  initialBatchOriginal: string
  original: string
  proposed: string
  target: string
  result: MusicXmlToJianpuResponse
  resetJianpuText: string
}

export function usePageReset(options: WorkspaceCommandsOptions, recognition: Ref<RecognitionDiffState | null>) {
  const { jianpuText, outputErrors, publication } = options
  const store = useWorkspaceStore()
  const message = useMessage()
  const log = useLogStore()
  const { setFinalSvgFileIds } = publication
  const { handleMissingMusicxml } = outputErrors
  const pendingReset = shallowRef<PageReset | null>(null)
  watch([() => store.currentPage?.id, jianpuText, recognition], () => {
    const reset = pendingReset.value
    if (reset && (reset.pageId !== store.currentPage?.id || reset.original !== jianpuText.value || recognition.value)) {
      pendingReset.value = null
    }
  })

  function rejectReset() {
    const reset = pendingReset.value
    if (!reset) return
    if (store.currentBatchJianpuText !== reset.initialBatchOriginal) {
      store.setBatchJianpuText(reset.initialBatchOriginal, true)
      store.setBatchRenderPageFileIds([])
      setFinalSvgFileIds([])
    }
    pendingReset.value = null
  }

  function reportResetError(error: unknown): void {
    const msg = handleMissingMusicxml(error)
    log.addError(notice('convert.message.resetFailed', { msg }))
    message.error(present(msg))
  }

  const decideReset = useResetDecision(options, pendingReset, reportResetError)
  const resetAll = useResetPreview(options, pendingReset, reportResetError)
  return { pendingReset, resetAll, decideReset, rejectReset }
}

function useResetDecision(
  options: WorkspaceCommandsOptions,
  pendingReset: Ref<PageReset | null>,
  reportResetError: (error: unknown) => void,
) {
  const store = useWorkspaceStore()
  const { setFinalSvgFileIds } = options.publication
  const commitReset = useResetCommit(options)
  return async function decideReset(text: string, proposed: string): Promise<void> {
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
      const patch = await resetPagePatch(reset.result, reset.resetJianpuText, store.originalMusicxml)
      if (pendingReset.value !== reset || store.currentPage?.id !== reset.pageId) return
      pendingReset.value = null
      await commitReset(page, patch, text, reset.result)
    } catch (e: unknown) {
      reportResetError(e)
    } finally {
      store.setBusy(false)
    }
  }
}

function useResetPreview(
  options: WorkspaceCommandsOptions,
  pendingReset: Ref<PageReset | null>,
  reportResetError: (error: unknown) => void,
) {
  const { jianpuText, currentBatchLocalIndex, flushPendingEdits, ensureCurrentMusicXml, publication } = options
  const { isViewingFinal } = publication
  const store = useWorkspaceStore()
  const preview = useConvertedPage()
  const canPreview = () => !store.isBusy && !pendingReset.value && !store.currentBatchJianpuPendingPageIds.length
  const isCurrent = (reset: PageReset | null) => reset && reset.pageId === store.currentPage?.id
    && reset.original === jianpuText.value && !store.currentBatchJianpuPendingPageIds.length

  return async function resetAll(): Promise<void> {
    const page = store.currentPage
    if (!page || !canPreview()) return
    store.setBusy(true)
    try {
      if (!(await flushPendingEdits('preview')) || store.currentPage?.id !== page.id) return
      await ensureCurrentMusicXml()
      if (store.currentPage?.id !== page.id) return
      const original = jianpuText.value
      const pageIndex = Math.max(0, currentBatchLocalIndex.value)
      const reset = await preview(page, original, pageIndex)
      if (!isCurrent(reset)) return
      isViewingFinal.value = false
      pendingReset.value = reset
    } catch (e: unknown) {
      reportResetError(e)
    } finally {
      store.setBusy(false)
    }
  }
}

function useConvertedPage() {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  return async function preview(page: TaskPage, original: string, pageIndex: number): Promise<PageReset | null> {
    const result = await requireData(convertApi.musicxmlToJianpu({
      musicxml_file_id: store.musicxmlFileId,
      preceding_pages: precedingMusicXmlPages(store.currentBatchPages, original, pageIndex),
      target_key: settings.targetKey,
      accidental_mode: settings.accidentalMode,
      polyphony_mode: settings.polyphonyMode,
    }))
    const split = splitJianpuAndOcr(result.jianpu_text)
    const resetJianpuText = ensureRecognizedPageTempoHeader(split.jianpuText, pageIndex)
    const target = ensureRecognizedTempoHeader(replaceJianpuSectionBody(original, pageIndex, resetJianpuText, page))
    if (target === original) return null
    return {
      pageId: page.id, initialBatchOriginal: store.currentBatchJianpuText,
      original, proposed: target, target, result, resetJianpuText,
    }
  }
}

async function resetPagePatch(result: MusicXmlToJianpuResponse, resetJianpuText: string, originalMusicxml: string): Promise<Partial<TaskPage>> {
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
    workingMusicxml: originalMusicxml,
    deletedSourceIds: [],
    recognitionCandidateSelections: {},
  }
}

function useResetCommit(options: WorkspaceCommandsOptions) {
  const { editMode, cancelEditMode, deletedEntityIds, candidateSelections, workspacePersistence, publication } = options
  const { setFinalSvgFileIds, isViewingFinal } = publication
  const store = useWorkspaceStore()
  const log = useLogStore()
  const message = useMessage()
  return async function commitReset(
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
}
