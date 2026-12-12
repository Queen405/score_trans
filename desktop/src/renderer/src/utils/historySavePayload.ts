import type { TaskPage } from '../models/workspace'
import type {
  HistoryBatchSaveRequest,
  HistoryCreateRequest,
  MusicXmlBatchPage,
  RenderPageOcrText,
} from '../models/types'
import type { JianpuLayoutConfig } from './jianpuLayout'
import { parseJianpuPageSections } from './jianpuPageSections'

export interface BatchPersistenceSnapshotInput {
  pages: TaskPage[]
  jianpuText: string
  renderPageFileIds: string[]
  renderPageOcrTexts: RenderPageOcrText[]
  renderOutputStale: boolean
  renderLayoutKey: string
  renderLayoutOverride: JianpuLayoutConfig | null
  source: 'save' | 'reset' | 'auto'
  pendingPageIds?: ReadonlySet<string>
  notationOptions?: ReadonlyMap<string, MusicXmlBatchPage['options']>
}

export type BatchPersistenceSnapshot =
  | {
    kind: 'update'
    historyBatchId: number
    request: HistoryBatchSaveRequest
  }
  | {
    kind: 'create'
    request: HistoryCreateRequest
  }

/** 一次保存只拆一次整谱。按页号取首个正文，未标号的页按源页顺序取。 */
function pageTextReader({ jianpuText, pages }: BatchPersistenceSnapshotInput) {
  let sections: ReturnType<typeof parseJianpuPageSections> | undefined
  const bodies = new Map<number, string>()
  return (index: number): string => {
    if (pages[index]?.manualJianpu) return jianpuText
    if (!sections) {
      sections = parseJianpuPageSections(jianpuText)
      for (const { pageIndex, body } of sections) {
        if (!bodies.has(pageIndex)) bodies.set(pageIndex, body)
      }
    }
    return bodies.get(index) ?? sections[index]?.body ?? pages[index]?.jianpuText ?? ''
  }
}

function renderState(input: BatchPersistenceSnapshotInput) {
  const renderPageFileIds = [...input.renderPageFileIds]
  return {
    render_page_file_ids: renderPageFileIds,
    render_page_ocr_texts: input.renderPageOcrTexts.map((item) => ({ ...item })),
    render_output_stale: input.renderOutputStale || renderPageFileIds.length === 0,
    render_layout_key: renderPageFileIds.length ? input.renderLayoutKey : '',
    render_layout_override: input.renderLayoutOverride
      ? { ...input.renderLayoutOverride }
      : null,
  }
}

export function buildBatchPersistenceSnapshot(
  input: BatchPersistenceSnapshotInput,
): BatchPersistenceSnapshot {
  if (!input.pages.length) throw new Error('Cannot save an empty batch')

  const hasAnyHistoryIdentity = input.pages.some(
    (page) => page.historyBatchId !== null || page.historyPageId !== null,
  )
  const hasCompleteHistoryIdentity = input.pages.every(
    (page) => page.historyBatchId !== null && page.historyPageId !== null,
  )
  const batchIds = new Set(
    input.pages
      .map((page) => page.historyBatchId)
      .filter((id): id is number => id !== null),
  )
  if (hasAnyHistoryIdentity && (!hasCompleteHistoryIdentity || batchIds.size !== 1)) {
    throw new Error('Batch pages have inconsistent history identity')
  }

  const pageTextAt = pageTextReader(input)
  const commonRenderState = renderState(input)
  if (hasCompleteHistoryIdentity) {
    const historyBatchId = input.pages[0]!.historyBatchId!
    return {
      kind: 'update',
      historyBatchId,
      request: {
        jianpu_text: input.jianpuText,
        pending_jianpu_page_ids: input.pendingPageIds && input.pages
          .filter((page) => input.pendingPageIds?.has(page.id))
          .map((page) => page.historyPageId!),
        source: input.source,
        pages: input.pages.map((page, index) => ({
          page_id: page.historyPageId!,
          task_id: page.taskId,
          musicxml_file_id: page.musicxmlFileId,
          notation_options: input.notationOptions?.get(page.id),
          jianpu_text: input.source === 'auto' || page.status === 'transcription_pending'
            || input.pendingPageIds?.has(page.id)
            ? page.jianpuText
            : pageTextAt(index),
          ocr_text: page.ocrText,
          text_attachments: page.textAttachments,
          svg_file_id: page.svgFileId,
          overlay_file_id: page.overlayFileId,
          source_map_file_id: page.sourceMapFileId,
          text_hash: page.textHash,
          text_anchors: page.textAnchors,
          text_anchor_baseline_text: page.textAnchorBaselineText,
          text_anchor_baseline_anchors: page.textAnchorBaselineAnchors,
          status: page.status,
          error_message: page.errorMessage,
          omr_file_id: page.omrFileId,
          original_musicxml: page.originalMusicxml || undefined,
          working_musicxml: page.workingMusicxml || undefined,
          deleted_source_ids: page.deletedSourceIds,
          recognition_candidate_selections: page.recognitionCandidateSelections,
        })),
        ...commonRenderState,
      },
    }
  }

  return {
    kind: 'create',
    request: {
      jianpu_text: input.jianpuText,
      ...(input.pages[0]?.manualJianpu ? { manual_jianpu_id: input.pages[0].batchId } : {}),
      pages: input.pages.map((page, index) => ({
        input_file_name: page.inputFileName,
        input_file_id: page.inputFileId,
        source_document_file_id: page.sourceDocumentFileId,
        source_document_name: page.sourceDocumentName,
        source_page_index: page.sourcePageIndex,
        source_rotation: page.sourceRotation,
        task_id: page.taskId,
        musicxml_file_id: page.musicxmlFileId,
        jianpu_text: pageTextAt(index),
        ocr_text: page.ocrText,
        text_attachments: page.textAttachments,
        svg_file_id: page.svgFileId,
        overlay_file_id: page.overlayFileId,
        source_map_file_id: page.sourceMapFileId,
        text_hash: page.textHash,
        text_anchors: page.textAnchors,
        text_anchor_baseline_text: page.textAnchorBaselineText,
        text_anchor_baseline_anchors: page.textAnchorBaselineAnchors,
        status: page.status,
        error_message: page.errorMessage,
        omr_file_id: page.omrFileId,
        original_musicxml: page.originalMusicxml,
        working_musicxml: page.workingMusicxml,
        deleted_source_ids: page.deletedSourceIds,
        recognition_candidate_selections: page.recognitionCandidateSelections,
      })),
      ...commonRenderState,
    },
  }
}
