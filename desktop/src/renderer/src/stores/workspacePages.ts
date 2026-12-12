import type { TaskPage, TaskPageInput } from '../models/workspace'
import type { SourceTextAttachment, TextAnchor } from '../models/types'

export function createPage(seed?: Partial<TaskPage>): TaskPage {
  const random = Math.random().toString(36).slice(2, 8)
  return {
    id: `${Date.now().toString(36)}-${random}`,
    batchId: '',
    batchLabel: '',
    batchSealed: false,
    historyPageId: null,
    historyBatchId: null,
    taskId: '',
    inputFileName: '',
    inputFileId: '',
    sourceDocumentFileId: '',
    sourceDocumentName: '',
    sourcePageIndex: -1,
    sourceRotation: 0,
    originalFileName: '',
    originalFileId: '',
    musicxmlFileId: '',
    musicxmlText: '',
    jianpuText: '',
    ocrText: '',
    jianpuDirty: false,
    svgFileId: '',
    svgFileIds: [],
    overlayFileId: '',
    sourceMapFileId: '',
    textAnchors: [],
    textAnchorBaselineText: '',
    textAnchorBaselineAnchors: [],
    textAttachments: [],
    textHash: '',
    status: 'pending',
    progressPercent: 0,
    progressMessage: null,
    errorMessage: [],
    omrFileId: '',
    originalMusicxml: '',
    workingMusicxml: '',
    deletedSourceIds: [],
    recognitionCandidateSelections: {},
    ...seed,
  }
}

function cloneTextAttachments(items: SourceTextAttachment[]): SourceTextAttachment[] {
  return items.map((item) => ({
    ...item,
    source_bbox: item.source_bbox ? { ...item.source_bbox } : item.source_bbox,
    anchor: { ...item.anchor },
  }))
}

function cloneTextAnchors(items: TextAnchor[]): TextAnchor[] {
  return items.map((anchor) => ({ ...anchor }))
}


/** 还原源页时复制所有可编辑数组，防止一个工作区的修改写回另一份预览。 */
export function restorePage(p: TaskPageInput, identity: Partial<TaskPage>): TaskPage {
  return createPage({
    ...identity,
    manualJianpu: p.manualJianpu,
    inputFileName: p.inputFileName,
    historyPageId: p.historyPageId ?? null,
    historyBatchId: p.historyBatchId ?? null,
    taskId: p.taskId ?? '',
    inputFileId: p.inputFileId,
    sourceDocumentFileId: p.sourceDocumentFileId ?? '',
    sourceDocumentName: p.sourceDocumentName ?? '',
    sourcePageIndex: p.sourcePageIndex ?? -1,
    sourceRotation: p.sourceRotation ?? 0,
    originalFileName: p.originalFileName ?? '',
    originalFileId: p.originalFileId ?? '',
    musicxmlFileId: p.musicxmlFileId ?? '',
    musicxmlText: p.musicxmlText ?? '',
    jianpuText: p.jianpuText ?? '',
    ocrText: p.ocrText ?? '',
    jianpuDirty: p.jianpuDirty ?? false,
    svgFileId: p.svgFileId ?? '',
    svgFileIds: p.svgFileIds ?? (p.svgFileId ? [p.svgFileId] : []),
    overlayFileId: p.overlayFileId ?? '',
    sourceMapFileId: p.sourceMapFileId ?? '',
    textAnchors: cloneTextAnchors(p.textAnchors ?? []),
    textAnchorBaselineText: p.textAnchorBaselineText ?? p.jianpuText ?? '',
    textAnchorBaselineAnchors: cloneTextAnchors(
      p.textAnchorBaselineAnchors ?? p.textAnchors ?? [],
    ),
    textAttachments: cloneTextAttachments(p.textAttachments ?? []),
    textHash: p.textHash ?? '',
    status: p.status ?? 'completed',
    taskProgressStatus: p.taskProgressStatus,
    progressPercent: p.progressPercent ?? 0,
    progressMessage: p.progressMessage ?? null,
    errorMessage: p.errorMessage ?? [],
    omrFileId: p.omrFileId ?? '',
    originalMusicxml: p.originalMusicxml ?? '',
    workingMusicxml: p.workingMusicxml ?? '',
    deletedSourceIds: [...(p.deletedSourceIds ?? [])],
    recognitionCandidateSelections: { ...(p.recognitionCandidateSelections ?? {}) },
  })
}
