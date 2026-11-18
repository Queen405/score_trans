import { computed, ref, watch } from 'vue'
import { defineStore } from 'pinia'
import { requireData } from '../api/client'
import { syntaxApi } from '../api/syntax'
import type { AiChatMessage, AiChatRun } from '../models/types'
import { t } from '../i18n'
import { useWorkspaceStore } from './workspace'
import { jianpuPageTextAtIndex, replaceJianpuSectionBody } from '../utils/jianpuPageSections'
import { hashJianpuText } from '../utils/jianpuTextState'
import {
  applyAssistantHunks,
  buildAssistantEditHunks,
  countIntroducedAssistantErrors,
  extractAssistantEditProposal,
  type AssistantEditHunk,
  type AssistantEditProposal,
  type AssistantHunkStatus,
} from '../utils/assistantEdits'

interface ReviewValidation {
  loading: boolean
  error: string
  errorCount: number
  introducedErrorCount: number
  warningCount: number
}

export interface AppliedEditSnapshot {
  batchId: string | null
  pageId: string
  pageIndex: number
  beforeText: string
  afterText: string
  afterHash: string
  beforeDirty: boolean
  beforeRenderIds: string[]
  beforeSvg: string
  beforeSvgIds: string[]
}

export const useAssistantEditReviewStore = defineStore('assistantEditReview', () => {
  const task = useWorkspaceStore()
  const proposal = ref<AssistantEditProposal | null>(null)
  const proposalCurrentText = ref('')
  const proposalStale = ref(false)
  const proposalSequence = ref(0)
  let staleSequence = 0
  const validation = ref<ReviewValidation>({
    loading: false,
    error: '',
    errorCount: 0,
    introducedErrorCount: 0,
    warningCount: 0,
  })
  const hunks = ref<AssistantEditHunk[]>([])
  const initialSnapshot = ref<AppliedEditSnapshot | null>(null)
  const hasAppliedChanges = ref(false)
  const lastAppliedEdit = ref<AppliedEditSnapshot | null>(null)

  const active = computed(() => proposal.value !== null)
  const acceptedHunkCount = computed(() => (
    hunks.value.filter((hunk) => hunk.status === 'accepted').length
  ))
  const resolvedHunkCount = computed(() => (
    hunks.value.filter((hunk) => hunk.status !== 'pending').length
  ))
  const addedLineCount = computed(() => (
    hunks.value.reduce((count, hunk) => count + hunk.replacementLines.length, 0)
  ))
  const removedLineCount = computed(() => (
    hunks.value.reduce((count, hunk) => count + hunk.baseLines.length, 0)
  ))
  const currentAssistantJianpuText = computed(() => {
    if (task.currentBatchId === null) return task.jianpuText
    const pages = task.currentBatchPages
    const localIndex = Math.max(0, pages.indexOf(task.currentPage))
    return jianpuPageTextAtIndex(
      task.currentBatchJianpuText,
      localIndex,
      task.currentPage?.jianpuText ?? '',
    )
  })
  const isCurrentTarget = computed(() => {
    const current = proposal.value
    return current !== null
      && task.currentBatchId === current.targetBatchId
      && (task.currentPage?.id ?? '') === current.targetPageId
  })
  const canApplyAccepted = computed(() => (
    proposal.value !== null
    && acceptedHunkCount.value > 0
    && !proposalStale.value
    && !validation.value.loading
    && !validation.value.error
    && validation.value.introducedErrorCount === 0
    && proposal.value.proposedText !== proposalCurrentText.value
  ))

  function workspaceSnapshot(
    current: AssistantEditProposal,
    beforeText: string,
    afterText: string,
    afterHash: string,
  ): AppliedEditSnapshot {
    return {
      batchId: current.targetBatchId,
      pageId: current.targetPageId,
      pageIndex: current.targetPageIndex,
      beforeText,
      afterText,
      afterHash,
      beforeDirty: task.currentBatchId === null
        ? task.jianpuDirty
        : task.currentBatchJianpuDirty,
      beforeRenderIds: [...task.currentBatchRenderPageFileIds],
      beforeSvg: task.currentPage?.svgFileId ?? '',
      beforeSvgIds: [...(task.currentPage?.svgFileIds ?? [])],
    }
  }

  function clearReview(): void {
    proposalSequence.value += 1
    proposal.value = null
    proposalCurrentText.value = ''
    proposalStale.value = false
    hunks.value = []
    initialSnapshot.value = null
    hasAppliedChanges.value = false
    validation.value = { loading: false, error: '', errorCount: 0, introducedErrorCount: 0, warningCount: 0 }
  }

  async function refreshStaleState(): Promise<void> {
    const current = proposal.value
    if (!current) return
    const requestSequence = ++staleSequence
    const currentHash = await hashJianpuText(currentAssistantJianpuText.value)
    if (requestSequence !== staleSequence || proposal.value !== current) return
    proposalStale.value = (
      !isCurrentTarget.value || currentHash !== current.baseHash
    )
  }

  async function validateReviewSubset(): Promise<void> {
    const current = proposal.value
    if (!current) return
    const requestSequence = ++proposalSequence.value
    const nextText = applyAssistantHunks(
      current.baseText,
      hunks.value,
      ['accepted', 'pending'],
    )
    validation.value = { loading: true, error: '', errorCount: 0, introducedErrorCount: 0, warningCount: 0 }
    try {
      const [baseline, result] = await Promise.all([
        requireData(syntaxApi.validate({ jianpu_text: current.baseText })),
        requireData(syntaxApi.validate({ jianpu_text: nextText })),
      ])
      if (requestSequence !== proposalSequence.value) return
      validation.value = {
        loading: false,
        error: '',
        errorCount: result.diagnostics.filter((item) => item.severity === 'error').length,
        introducedErrorCount: countIntroducedAssistantErrors(baseline.diagnostics, result.diagnostics),
        warningCount: result.diagnostics.filter((item) => item.severity === 'warning').length,
      }
    } catch (error: unknown) {
      if (requestSequence !== proposalSequence.value) return
      validation.value = {
        loading: false,
        error: error instanceof Error ? error.message : String(error),
        errorCount: 0,
        introducedErrorCount: 0,
        warningCount: 0,
      }
    }
  }

  async function open(message: AiChatMessage, run: AiChatRun): Promise<void> {
    if (proposal.value) {
      if (proposal.value.messageId === message.id) return
      throw new Error(t('components.aiAssistant.reviewInProgress'))
    }
    const extracted = extractAssistantEditProposal(message, run)
    if (!extracted) throw new Error(t('components.aiAssistant.noEditProposal'))
    proposalSequence.value += 1
    proposal.value = extracted
    proposalCurrentText.value = currentAssistantJianpuText.value
    hunks.value = buildAssistantEditHunks(extracted.baseText, extracted.proposedText)
    hasAppliedChanges.value = false
    initialSnapshot.value = workspaceSnapshot(
      extracted,
      proposalCurrentText.value,
      proposalCurrentText.value,
      extracted.baseHash,
    )
    await refreshStaleState()
    await validateReviewSubset()
  }

  function setHunkStatus(index: number, status: AssistantHunkStatus): void {
    const hunk = hunks.value[index]
    if (!hunk) return
    hunk.status = status
    void validateReviewSubset()
  }

  function applyTextToPage(
    batchId: string | null,
    pageIndex: number,
    text: string,
    dirty: boolean,
  ): void {
    if (batchId === null) {
      task.setAssistantJianpuText(text, dirty, currentAssistantJianpuText.value)
    } else {
      const nextBatchText = replaceJianpuSectionBody(
        task.currentBatchJianpuText,
        pageIndex,
        text,
        task.currentPage ?? {},
      )
      task.setAssistantJianpuText(nextBatchText, dirty, task.currentBatchJianpuText)
    }
    task.setBatchRenderPageFileIds([])
    task.setSvg('', [])
  }

  async function applyAccepted(): Promise<'applied' | 'remaining' | 'stale' | 'idle'> {
    const current = proposal.value
    if (!current || !canApplyAccepted.value) return 'idle'
    const currentText = currentAssistantJianpuText.value
    const currentHash = await hashJianpuText(currentText)
    if (!isCurrentTarget.value || currentHash !== current.baseHash) {
      proposalStale.value = true
      return 'stale'
    }

    const acceptedText = applyAssistantHunks(currentText, hunks.value, ['accepted'])
    const remainingTarget = applyAssistantHunks(
      currentText,
      hunks.value,
      ['accepted', 'pending'],
    )
    if (acceptedText === currentText) return 'idle'
    const snapshot = workspaceSnapshot(current, currentText, acceptedText, '')
    applyTextToPage(current.targetBatchId, current.targetPageIndex, acceptedText, true)
    const afterHash = await hashJianpuText(acceptedText)
    snapshot.afterHash = afterHash
    lastAppliedEdit.value = snapshot
    hasAppliedChanges.value = true

    if (remainingTarget === acceptedText) {
      clearReview()
      return 'applied'
    }

    proposal.value = {
      ...current,
      baseText: acceptedText,
      baseHash: afterHash,
      proposedText: remainingTarget,
    }
    proposalCurrentText.value = acceptedText
    hunks.value = buildAssistantEditHunks(acceptedText, remainingTarget)
    proposalStale.value = false
    await validateReviewSubset()
    return 'remaining'
  }

  async function keepAll(): Promise<'applied' | 'stale' | 'idle'> {
    for (const hunk of hunks.value) hunk.status = 'accepted'
    await validateReviewSubset()
    const result = await applyAccepted()
    return result === 'remaining' ? 'applied' : result
  }

  async function discardAll(): Promise<boolean> {
    const current = proposal.value
    if (!current) return false
    let restored = false
    if (hasAppliedChanges.value && initialSnapshot.value) {
      const snapshot = initialSnapshot.value
      if (
        !isCurrentTarget.value
        || await hashJianpuText(currentAssistantJianpuText.value) !== current.baseHash
      ) {
        proposalStale.value = true
        throw new Error(t('components.aiAssistant.undoStale'))
      }
      applyTextToPage(
        snapshot.batchId,
        snapshot.pageIndex,
        snapshot.beforeText,
        snapshot.beforeDirty,
      )
      task.setBatchRenderPageFileIds(snapshot.beforeRenderIds)
      task.setSvg(snapshot.beforeSvg, snapshot.beforeSvgIds)
      lastAppliedEdit.value = null
      restored = true
    }
    clearReview()
    return restored
  }

  async function undoLastEdit(): Promise<boolean> {
    const snapshot = lastAppliedEdit.value
    if (!snapshot) return false
    if (
      task.currentBatchId !== snapshot.batchId
      || (task.currentPage?.id ?? '') !== snapshot.pageId
      || await hashJianpuText(currentAssistantJianpuText.value) !== snapshot.afterHash
    ) {
      throw new Error(t('components.aiAssistant.undoStale'))
    }
    applyTextToPage(snapshot.batchId, snapshot.pageIndex, snapshot.beforeText, snapshot.beforeDirty)
    task.setBatchRenderPageFileIds(snapshot.beforeRenderIds)
    task.setSvg(snapshot.beforeSvg, snapshot.beforeSvgIds)
    lastAppliedEdit.value = null
    return true
  }

  watch(
    () => [
      task.currentBatchId,
      task.currentPage?.id,
      currentAssistantJianpuText.value,
    ],
    () => {
      if (proposal.value) void refreshStaleState()
    },
    { flush: 'post' },
  )

  return {
    proposal,
    proposalStale,
    validation,
    hunks,
    active,
    isCurrentTarget,
    acceptedHunkCount,
    resolvedHunkCount,
    addedLineCount,
    removedLineCount,
    canApplyAccepted,
    lastAppliedEdit,
    open,
    setHunkStatus,
    applyAccepted,
    keepAll,
    discardAll,
    undoLastEdit,
    refreshStaleState,
  }
})
