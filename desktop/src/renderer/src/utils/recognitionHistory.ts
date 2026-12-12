import type { LocalizedMessage } from '../i18n/notice'
export type RecognitionHistoryStatus =
  | 'pending'
  | 'processing'
  | 'completed'
  | 'failed'
  | 'unrecognized'

export interface RecognitionHistoryPageSource {
  id: string
  inputFileName: string
  inputFileId: string
  originalFileId?: string
  sourceDocumentFileId?: string
  sourceDocumentName?: string
  sourcePageIndex?: number
  sourceRotation?: 0 | 90 | 180 | 270
  musicxmlFileId?: string
  jianpuText?: string
  ocrText?: string
  svgFileId?: string
}

export interface HistoryPageCreateSnapshot {
  input_file_name: string
  input_file_id: string
  source_document_file_id: string
  source_document_name: string
  source_page_index: number
  source_rotation: 0 | 90 | 180 | 270
  musicxml_file_id: string
  jianpu_text: string
  ocr_text: string
  svg_file_id: string
  status: RecognitionHistoryStatus
  error_message: LocalizedMessage[]
}

export interface HistoryBatchSnapshot {
  pageIds: string[]
  pages: HistoryPageCreateSnapshot[]
}

export interface RecognitionBatchPageIdentity {
  id: string
  batchId: string
  historyPageId?: number | null
}

export function buildHistoryBatchSnapshot(
  pages: RecognitionHistoryPageSource[],
  selectedPageIds: ReadonlySet<string>,
): HistoryBatchSnapshot {
  return {
    pageIds: pages.map((page) => page.id),
    pages: pages.map((page) => ({
      input_file_name: page.inputFileName,
      input_file_id: page.originalFileId || page.inputFileId,
      source_document_file_id: page.sourceDocumentFileId ?? '',
      source_document_name: page.sourceDocumentName ?? '',
      source_page_index: page.sourcePageIndex ?? -1,
      source_rotation: page.sourceRotation ?? 0,
      musicxml_file_id: page.musicxmlFileId ?? '',
      jianpu_text: page.jianpuText ?? '',
      ocr_text: page.ocrText ?? '',
      svg_file_id: page.svgFileId ?? '',
      status: selectedPageIds.has(page.id) ? 'processing' : 'unrecognized',
      error_message: [],
    })),
  }
}

export function recognitionBatchPagesForPage<T extends RecognitionBatchPageIdentity>(
  pages: readonly T[],
  pageId: string,
  historyPageId: number | null = null,
): T[] {
  const page = pages.find((entry) => entry.id === pageId)
    ?? (
      historyPageId === null
        ? undefined
        : pages.find((entry) => entry.historyPageId === historyPageId)
    )
  if (!page) return []
  if (!page.batchId) return [page]
  return pages.filter((entry) => entry.batchId === page.batchId)
}

export function isRecognitionBatchReadyForRender(statuses: readonly string[]): boolean {
  return statuses.includes('completed')
    && statuses.every((status) => status === 'completed' || status === 'unrecognized')
}
