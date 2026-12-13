import type { LocalizedMessage } from '../i18n/notice'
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

export function sourceOverlayId(page: { overlay_file_id?: string | null; overlay_svg_file_id?: string | null }): string {
  return page.overlay_file_id || page.overlay_svg_file_id || ''
}

export function returnedPipelineOcrText(result: PipelineResponse): string {
  return result.ocr_text || result.render_pages.find((page) => page.ocr_text)?.ocr_text || ''
}

export function historyBatchIdForPages(batchPages: TaskPage[]): number | null {
  return batchPages.find((page) => page.historyBatchId != null)?.historyBatchId ?? null
}

export function movementWarnings(items: LocalizedMessage[] = []): LocalizedMessage[] {
  return items.filter(({ key }) => key.startsWith('warning.movement'))
}

/** 校对提示不改变保存状态，已完成的页仍能参与批量排版。 */
export function recognitionStatus(page: Pick<TaskPage, 'status' | 'errorMessage'>): string {
  return page.status === 'completed' && movementWarnings(page.errorMessage).length ? 'review' : page.status
}
