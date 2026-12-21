import type { TextAttachmentUpdate } from '../models/workspace'
import { useWorkspaceStore } from '../stores/workspace'
import type { WorkspacePersistence } from './persistence/coordinator'
import type { useMeasureJournal } from './useMeasureJournal'
import type { usePublicationState } from './usePublicationState'
import type { Ref } from 'vue'
import { computed } from 'vue'
import type { useOutputErrors } from './useOutputErrors'
import { usePageReset } from './usePageReset'
import { useWorkspaceSaving } from './useWorkspaceSaving'
import { useRecognitionMerge } from './useRecognitionMerge'

export interface WorkspaceCommandsOptions {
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

export type { RecognitionDiffState } from './useRecognitionMerge'

/** 保存、还原和合并只对发起操作时的批次生效。切换前先提交草稿，再决定是否替换当前工作区。 */
export function useWorkspaceCommands(options: WorkspaceCommandsOptions) {
  const merge = useRecognitionMerge(options)
  const reset = usePageReset(options, merge.recognition)
  const recognitionDiff = computed(() => reset.pendingReset.value ?? merge.recognition.value)

  function applyRecognitionDiffText(text: string, proposed: string) {
    if (reset.pendingReset.value) return reset.decideReset(text, proposed)
    return merge.apply(text, proposed)
  }

  function acceptPendingRecognitionResults() {
    const proposed = recognitionDiff.value?.proposed
    if (proposed === undefined || merge.blocked.value) return
    return applyRecognitionDiffText(proposed, proposed)
  }

  function rejectPendingRecognitionResults() {
    if (reset.pendingReset.value) reset.rejectReset()
    else merge.reject()
  }

  return {
    recognitionDiff, pendingReset: reset.pendingReset, resetAll: reset.resetAll,
    acceptPendingRecognitionResults, applyRecognitionDiffText, rejectPendingRecognitionResults,
    ...useWorkspaceSaving(options), ...useAttachmentEdits(options.publication),
  }
}

function useAttachmentEdits(publication: WorkspaceCommandsOptions['publication']) {
  const store = useWorkspaceStore()
  const { ocrEditedRenderIds, finalSvgFileIds, finalRenderPageIndex } = publication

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

  return { handleOcrTextUpdate, handleTextAttachmentUpdate }
}
