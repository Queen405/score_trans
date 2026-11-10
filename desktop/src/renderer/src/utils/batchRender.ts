import type {
  BatchRenderPageRequest,
  RenderedSvgPage,
  RenderPageOcrText,
  SourceTextAttachment,
  TextAnchor,
} from '../models/types'
import { parseJianpuPageSections } from './jianpuPageSections'

export interface BatchRenderSourcePage {
  inputFileName: string
  inputFileId: string
  originalFileId: string
  musicxmlFileId: string
  jianpuText: string
  ocrText: string
  sourceMapFileId: string
  textAttachments: SourceTextAttachment[]
  textAnchors?: TextAnchor[]
}

export interface BatchRenderBuildOptions {
  jianpuText?: string
  title?: string
  // Used only when neither Jianpu text nor source OCR supplies a title.
  fallbackTitle?: string
  combineJianpuText?: boolean
}

export function buildBatchRenderRequests(
  pages: BatchRenderSourcePage[],
  options: BatchRenderBuildOptions = {},
): BatchRenderPageRequest[] {
  const text = options.jianpuText?.trim() ? options.jianpuText : ''
  if (!text) return buildSourcePageRenderRequests(pages, options.title, options.fallbackTitle)

  if (options.combineJianpuText) {
    return [
      compactRequest({
        jianpu_text: text,
        include_ocr_text: false,
        title: options.title
          || titleFromJianpuText(text)
          || pages.map((page) => sourceTitle(page)).find(Boolean)
          || options.fallbackTitle,
      }),
    ]
  }

  return parseJianpuPageSections(text)
    .map((section, order) => {
      const page = pages[section.pageIndex] ?? pages[order]
      const sourcePageIndex = pages[section.pageIndex] ? section.pageIndex : order
      const sourceImageId = page?.originalFileId || page?.inputFileId || undefined
      if (section.body.trim()) {
        return compactRequest({
          input_file_name: section.inputFileName || page?.inputFileName,
          jianpu_text: section.body,
          page_image_file_id: sourceImageId,
          source_map_file_id: page?.sourceMapFileId || undefined,
          source_page_index: sourcePageIndex,
          ocr_text: page?.ocrText || undefined,
          text_attachments: page?.textAttachments ?? [],
          text_anchors: page?.textAnchors ?? [],
          include_ocr_text: false,
          title: options.title
            || titleFromJianpuText(section.body)
            || sourceTitle(page),
        })
      }
      if (page?.musicxmlFileId) {
        return compactRequest({
          input_file_name: section.inputFileName || page.inputFileName,
          musicxml_file_id: page.musicxmlFileId,
          page_image_file_id: sourceImageId,
          source_map_file_id: page.sourceMapFileId || undefined,
          source_page_index: sourcePageIndex,
          ocr_text: page.ocrText || undefined,
          text_attachments: page.textAttachments,
          text_anchors: page.textAnchors ?? [],
          include_ocr_text: false,
          title: options.title || sourceTitle(page) || options.fallbackTitle,
        })
      }
      return null
    })
    .filter((page): page is BatchRenderPageRequest => page !== null)
}

export function buildSourcePageRenderRequests(
  pages: BatchRenderSourcePage[],
  title?: string,
  fallbackTitle?: string,
): BatchRenderPageRequest[] {
  return pages
    .map((page, sourcePageIndex) => {
      const sourceImageId = page.originalFileId || page.inputFileId || undefined
      const common = {
        input_file_name: page.inputFileName,
        page_image_file_id: sourceImageId,
        source_map_file_id: page.sourceMapFileId || undefined,
        source_page_index: sourcePageIndex,
        ocr_text: page.ocrText || undefined,
        text_attachments: page.textAttachments,
        text_anchors: page.textAnchors ?? [],
        include_ocr_text: false,
        title: title || titleFromJianpuText(page.jianpuText) || sourceTitle(page),
      }
      if (page.jianpuText.trim()) {
        return compactRequest({
          ...common,
          title: common.title || titleFromJianpuText(page.jianpuText) || fallbackTitle,
          jianpu_text: page.jianpuText,
        })
      }
      if (page.musicxmlFileId) {
        return compactRequest({ ...common, musicxml_file_id: page.musicxmlFileId })
      }
      return null
    })
    .filter((page): page is BatchRenderPageRequest => page !== null)
}

function titleFromJianpuText(text: string): string | undefined {
  for (const line of text.replace(/^\ufeff/, '').split(/\r\n?|\n/)) {
    const match = line.match(/^\s*title\s*=\s*(.*?)\s*$/i)
    if (match?.[1]) return match[1]
  }
  return undefined
}

function sourceTitle(page: BatchRenderSourcePage | undefined): string | undefined {
  return page?.textAttachments?.find((item) => item.role === 'title' && item.text.trim())?.text.trim()
}

export function renderResponsePageIds(
  pages: RenderedSvgPage[] | null | undefined,
  fallback: string,
): string[] {
  const ids = (pages ?? []).map((page) => page.svg_file_id).filter(Boolean)
  return ids.length ? ids : (fallback ? [fallback] : [])
}

export function renderResponsePageOcrTexts(
  pages: RenderedSvgPage[] | null | undefined,
): RenderPageOcrText[] {
  return (pages ?? []).map((page) => ({
    page_index: page.page_index,
    ocr_text: page.ocr_text || '',
  }))
}

export function renderPageOcrTextsForRequest(
  entries: RenderPageOcrText[],
  dirty: boolean,
): RenderPageOcrText[] {
  return dirty ? entries : entries.filter((item) => item.ocr_text.trim())
}

function compactRequest(request: BatchRenderPageRequest): BatchRenderPageRequest {
  return Object.fromEntries(
    Object.entries(request).filter(([, value]) => value !== undefined),
  ) as BatchRenderPageRequest
}
