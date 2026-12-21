import type { TaskPage } from '../../models/workspace'
import type { MusicXmlBatchConvertResponse, PipelineResponse } from '../../models/types'
import { distinctMessages } from '../../i18n/notice'
import { renderResponsePageIds } from '../../utils/batchRender'
import { splitJianpuAndOcr } from '../../utils/ocrText'
import { hashJianpuText } from '../../utils/jianpuTextState'
import { ensureRecognizedPageTempoHeader } from '../../utils/jianpuPageSections'
import { reconcileTextAnchors } from '../../utils/textAnchorTracking'
import { isPreviewable, movementWarnings, returnedPipelineOcrText, sourceOverlayId } from '../../utils/recognitionResults'

type Converted = MusicXmlBatchConvertResponse['pages'][number]

function recognitionFiles(page: TaskPage, result: PipelineResponse): Partial<TaskPage> {
  const previewable = isPreviewable(page.inputFileName)
  const xml = result.musicxml_text ?? ''
  return {
    musicxmlFileId: result.musicxml_file_id,
    musicxmlText: '',
    originalMusicxml: xml,
    workingMusicxml: xml,
    overlayFileId: sourceOverlayId(result),
    sourceMapFileId: result.source_map_file_id ?? '',
    omrFileId: result.omr_file_id ?? '',
    deletedSourceIds: [],
    recognitionCandidateSelections: {},
    textAttachments: result.text_attachments ?? [],
    ocrText: returnedPipelineOcrText(result) || splitJianpuAndOcr(result.jianpu_text).ocrText,
    originalFileName: previewable ? page.inputFileName : '',
    originalFileId: previewable ? page.inputFileId : '',
  }
}

async function transcribedText(doc: Converted, first: boolean) {
  const text = ensureRecognizedPageTempoHeader(doc.jianpu_text, first ? 0 : 1)
  const sourceAnchors = doc.text_anchors ?? []
  const alignment = reconcileTextAnchors(doc.jianpu_text, text, sourceAnchors)
  const anchors = alignment.reconciled
    ? alignment.anchors
    : sourceAnchors.map((anchor) => ({ ...anchor, valid: false }))
  const textHash = text === doc.jianpu_text && doc.text_hash ? doc.text_hash : await hashJianpuText(text)
  return { text, textHash, anchors }
}

function compatiblePreview(
  page: TaskPage, result: PipelineResponse | undefined, doc: Converted,
  { text, textHash }: Awaited<ReturnType<typeof transcribedText>>,
): string[] {
  if (!result) return page.jianpuText === text && page.textHash === textHash ? page.svgFileIds : []
  const recognized = splitJianpuAndOcr(result.jianpu_text).jianpuText
  return recognized.trim() === doc.jianpu_text.trim() ? renderResponsePageIds(result.render_pages) : []
}

function combinedWarnings(page: TaskPage, doc: Converted, result?: PipelineResponse) {
  // 重新转写沿用本次识别的谱表判断，重新识别则以新结果为准。
  const omr = result ? result.warnings ?? [] : movementWarnings(page.errorMessage)
  return distinctMessages([...omr, ...(doc.warnings ?? [])])
}

export async function transcribePage(
  page: TaskPage, doc: Converted, result: PipelineResponse | undefined, first: boolean, retain: boolean,
): Promise<TaskPage> {
  const aligned = await transcribedText(doc, first)
  const { text, textHash, anchors } = aligned
  const warnings = combinedWarnings(page, doc, result)
  const svgFileIds = first && !retain ? compatiblePreview(page, result, doc, aligned) : []
  const completed = !!result || page.status === 'transcription_pending'
  return {
    ...page,
    ...(result ? recognitionFiles(page, result) : {}),
    ...(completed ? {
      taskId: '', status: 'completed' as const, progressPercent: 100,
      progressMessage: { key: 'recognize.progress.done' },
    } : {}),
    jianpuText: text,
    jianpuDirty: false,
    textHash,
    textAnchors: anchors,
    textAnchorBaselineText: text,
    textAnchorBaselineAnchors: anchors,
    svgFileId: svgFileIds[0] ?? '',
    svgFileIds,
    errorMessage: warnings.length || completed ? warnings : page.errorMessage,
  }
}
