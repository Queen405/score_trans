import type { AiTranscribeResponse, InstrumentProfile, PipelineResponse } from '../models/types'
import type { TaskPage } from '../models/workspace'

/** 识别结果的结构判别和展示字段。任务完成后先核验结果类型，再读取对应的谱面字段。 */
export type RecognitionMode = 'omr' | 'ai'

export interface RecognitionTarget {
  pageId: string
  inputFileName: string
  inputFileId: string
  instrumentProfile: InstrumentProfile
}

export interface PageResult {
  input_file_name: string
  input_file_id: string
  musicxml_file_id: string
  jianpu_text: string
  ocr_text: string
  svg_file_id: string
  overlay_svg_file_id: string
  overlay_file_id?: string
  source_map_file_id?: string
  text_hash?: string
  text_anchors?: PipelineResponse['text_anchors']
  text_anchor_baseline_text?: string
  text_anchor_baseline_anchors?: PipelineResponse['text_anchors']
  text_attachments?: PipelineResponse['text_attachments']
  status: string
  error_message: string
  omr_file_id?: string
  musicxml_text?: string
}

export function isPreviewable(fileName: string): boolean {
  return /\.(pdf|png|jpe?g|tiff?|webp)$/i.test(fileName)
}

export function instrumentProfileFromText(text: string): InstrumentProfile | null {
  const match = text.match(/^\s*instrument\s*=\s*(general|erhu|ruan|guzheng)\s*$/m)
  return (match?.[1] as InstrumentProfile | undefined) ?? null
}

// 同时检查结果种类和必要字段，避免把仅含 MusicXML 的识别任务当成完整转写。
export function isPipelineResponse(value: unknown): value is PipelineResponse {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  return record.kind === 'pipeline' && typeof record.musicxml_file_id === 'string'
    && typeof record.jianpu_text === 'string' && Array.isArray(record.render_pages)
    && record.render_pages.length > 0
    && record.render_pages.every(page => typeof page?.svg_file_id === 'string' && page.svg_file_id.length > 0)
    && record.svg_file_id === record.render_pages[0].svg_file_id
}

export function isAiTranscribeResponse(value: unknown): value is AiTranscribeResponse {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  return record.kind === 'transcription' && typeof record.merged_jianpu_text === 'string'
    && Array.isArray(record.pages)
}

export function returnedPipelineOcrText(result: PipelineResponse): string {
  return result.ocr_text || result.render_pages.find((page) => page.ocr_text)?.ocr_text || ''
}

export function historyBatchIdForPages(batchPages: TaskPage[]): number | null {
  return batchPages.find((page) => page.historyBatchId != null)?.historyBatchId ?? null
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
