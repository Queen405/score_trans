import type {
  AiWorkbenchContext,
  SyntaxDiagnostic,
} from '../models/types'
import type { LocaleCode } from '../i18n'
import { hashJianpuText } from './jianpuTextState'
import {
  jianpuPageSectionBodyOffset,
  parseJianpuPageSections,
} from './jianpuPageSections'

interface EditorRange {
  start: number
  end: number
}

interface AssistantContextInput {
  attached: boolean
  batchId: string | null
  batchText: string
  pageId: string
  pageIndex: number
  pageName: string
  jianpuText: string
  selection: EditorRange | null
  diagnostics: SyntaxDiagnostic[]
  locale: LocaleCode
  originalFileId?: string
  musicxmlFileId?: string
  renderFileId?: string
}

export async function buildAssistantContext(
  input: AssistantContextInput,
): Promise<AiWorkbenchContext> {
  if (!input.attached) {
    return { jianpu_text: '', text_hash: '', locale: input.locale, page_index: 0 }
  }

  const bodyOffset = input.batchId === null
    ? 0
    : currentPageBodyOffset(input.batchText, input.pageIndex)
  const selection = input.selection
    ? localizeRange(input.selection, bodyOffset, input.jianpuText.length)
    : null
  const diagnostics = input.diagnostics.flatMap((diagnostic) => {
    const range = localizeRange(diagnostic, bodyOffset, input.jianpuText.length)
    if (!range) return []
    return [{ ...diagnostic, start: range.start, end: range.end }]
  }).slice(0, 100)

  return {
    batch_id: input.batchId,
    page_id: input.pageId,
    page_index: Math.max(0, input.pageIndex),
    page_name: input.pageName,
    jianpu_text: input.jianpuText,
    text_hash: await hashJianpuText(input.jianpuText),
    selection: selection ?? undefined,
    diagnostics,
    locale: input.locale,
    original_file_id: input.originalFileId,
    musicxml_file_id: input.musicxmlFileId,
    render_file_id: input.renderFileId,
  }
}

function currentPageBodyOffset(batchText: string, pageIndex: number): number {
  const sections = parseJianpuPageSections(batchText)
  const normalizedIndex = Math.max(0, pageIndex)
  const sectionOrder = sections.findIndex((item) => item.pageIndex === normalizedIndex)
  const resolvedOrder = sectionOrder >= 0
    ? sectionOrder
    : Math.min(normalizedIndex, Math.max(0, sections.length - 1))
  return jianpuPageSectionBodyOffset(batchText, sections, resolvedOrder)
}

function localizeRange(
  range: EditorRange,
  bodyOffset: number,
  bodyLength: number,
): EditorRange | null {
  const bodyEnd = bodyOffset + bodyLength
  if (range.end < bodyOffset || range.start > bodyEnd) return null
  return {
    start: Math.max(0, range.start - bodyOffset),
    end: Math.min(bodyLength, range.end - bodyOffset),
  }
}
