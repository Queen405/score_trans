import { reconcileTextAnchors } from './textAnchorTracking'
import { splitJianpuAndOcr } from './ocrText'
import type { TaskPageInput, TaskPageStatus } from '../models/workspace'
import type { HistoryPage } from '../models/types'
import type { HistoryPagePatchDetail } from './historyEvents'

/** 恢复后的文件检查无需长期持有另一份谱面、锚点和原始 MusicXML。 */
export function restoredFileRefs(page: HistoryPage) {
  return {
    id: page.id,
    input_file_name: page.input_file_name,
    input_file_id: page.input_file_id,
    source_document_file_id: page.source_document_file_id,
    musicxml_file_id: page.musicxml_file_id,
    svg_file_id: page.svg_file_id,
    overlay_file_id: page.overlay_file_id,
    source_map_file_id: page.source_map_file_id,
    omr_file_id: page.omr_file_id,
  }
}

export type RestoredFileRefs = ReturnType<typeof restoredFileRefs>

export function historyPagePatchFromPage(page: HistoryPage): HistoryPagePatchDetail {
  return {
    id: page.id,
    patch: {
      task_id: page.task_id,
      musicxml_file_id: page.musicxml_file_id,
      jianpu_text: page.jianpu_text,
      ocr_text: page.ocr_text,
      svg_file_id: page.svg_file_id,
      source_map_file_id: page.source_map_file_id,
      text_hash: page.text_hash,
      text_anchors: page.text_anchors,
      text_anchor_baseline_text: page.text_anchor_baseline_text,
      text_anchor_baseline_anchors: page.text_anchor_baseline_anchors,
      text_attachments: page.text_attachments,
      omr_file_id: page.omr_file_id,
      original_musicxml: page.original_musicxml,
      working_musicxml: page.working_musicxml,
      deleted_source_ids: page.deleted_source_ids,
      recognition_candidate_selections: page.recognition_candidate_selections,
      status: page.status,
      error_message: page.error_message,
    },
  }
}

export function isPreviewableHistoryFile(fileName: string): boolean {
  return /\.(pdf|png|jpe?g|tiff?|webp)$/i.test(fileName)
}

/** 恢复已保存的谱面与接收识别结果共用映射。原始附件、正文和锚点必须来自同一页。 */
export function historyPageContent(page: HistoryPage, jianpuText = page.jianpu_text) {
  const hasTextAnchorBaseline = page.text_anchor_baseline_text !== undefined
    && page.text_anchor_baseline_anchors !== undefined
  return {
    historyPageId: page.id,
    taskId: page.task_id || '',
    musicxmlFileId: page.musicxml_file_id,
    jianpuText,
    svgFileId: page.svg_file_id,
    overlayFileId: page.overlay_file_id || page.overlay_svg_file_id || '',
    sourceMapFileId: page.source_map_file_id ?? '',
    textHash: page.text_hash ?? '',
    textAnchors: page.text_anchors ?? [],
    textAnchorBaselineText: hasTextAnchorBaseline
      ? page.text_anchor_baseline_text
      : jianpuText,
    textAnchorBaselineAnchors: hasTextAnchorBaseline
      ? page.text_anchor_baseline_anchors
      : (page.text_anchors ?? []),
    textAttachments: page.text_attachments ?? [],
    status: page.status as TaskPageStatus,
    errorMessage: page.error_message,
    omrFileId: page.omr_file_id ?? '',
    originalMusicxml: page.original_musicxml ?? '',
    workingMusicxml: page.working_musicxml ?? '',
    deletedSourceIds: page.deleted_source_ids ?? [],
    recognitionCandidateSelections: page.recognition_candidate_selections ?? {},
  }
}

function sourcePageLinks(entry: HistoryPage) {
  const previewable = isPreviewableHistoryFile(entry.input_file_name)
  return {
    inputFileName: entry.input_file_name,
    inputFileId: entry.input_file_id,
    originalFileName: previewable ? entry.input_file_name : '',
    originalFileId: previewable ? entry.input_file_id : '',
    sourceDocumentFileId: entry.source_document_file_id ?? '',
    sourceDocumentName: entry.source_document_name ?? '',
    sourcePageIndex: entry.source_page_index ?? -1,
    sourceRotation: entry.source_rotation ?? 0,
  }
}

/** 历史中的源页坐标与排版后的页码独立。只给支持预览的输入建立原谱链接。 */
export function restoreSourcePage(entry: HistoryPage): TaskPageInput {
  const split = splitJianpuAndOcr(entry.jianpu_text || '')
  const content = historyPageContent(entry, split.jianpuText)
  if (content.textAnchorBaselineAnchors?.length && content.textAnchorBaselineText && content.textAnchorBaselineText !== split.jianpuText) {
    content.textAnchors = reconcileTextAnchors(
      content.textAnchorBaselineText, split.jianpuText, content.textAnchorBaselineAnchors, content.textAnchors,
    ).anchors
  }
  return {
    ...content,
    ...sourcePageLinks(entry),
    ocrText: entry.ocr_text || split.ocrText,
    svgFileIds: entry.svg_file_id ? [entry.svg_file_id] : [],
  }
}
