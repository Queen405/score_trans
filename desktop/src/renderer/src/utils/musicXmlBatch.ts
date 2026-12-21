import type { HistoryBatch, MusicXmlBatchPage, PipelineResponse } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { parseJianpuPageSections } from './jianpuPageSections'

export interface ReadyMusicXmlPage {
  taskId: string
  result: PipelineResponse
}

function pageBodies(pages: readonly TaskPage[], text: string): string[] {
  const sections = new Map(parseJianpuPageSections(text).map((s) => [s.pageIndex, s.body]))
  return pages.map((page, index) => sections.get(index)
    ?? (page.status === 'transcription_pending' ? '' : page.jianpuText))
}

export function clearedTranscriptionPageIds(pages: readonly TaskPage[], before: string, after: string): string[] {
  if (!pages.some((page) => page.status === 'transcription_pending')) return []
  const beforeBodies = pageBodies(pages, before)
  const afterBodies = pageBodies(pages, after)
  return pages.flatMap((page, index) => (
    page.status === 'transcription_pending' && beforeBodies[index]?.trim() && !afterBodies[index]?.trim()
      ? [page.id] : []
  ))
}

function xmlSource(page: TaskPage) {
  return {
    musicxml_file_id: page.musicxmlFileId || undefined,
    working_musicxml: page.workingMusicxml || undefined,
  }
}

function contextPage(page: TaskPage, text: string): MusicXmlBatchPage {
  return page.status === 'completed' && text.trim()
    ? { page_id: page.id, kind: 'text', jianpu_text: text, ...xmlSource(page) }
    : { page_id: page.id, kind: 'gap' }
}

export function precedingMusicXmlPages(pages: readonly TaskPage[], text: string, index: number): MusicXmlBatchPage[] {
  const bodies = pageBodies(pages, text)
  return pages.slice(0, index).map((page, offset) => contextPage(page, bodies[offset]!))
}

function sameBody(left: string, right: string): boolean {
  return left.replace(/\r\n?/g, '\n').trim() === right.replace(/\r\n?/g, '\n').trim()
}

// 后完成的源页可能带有完整乐器名，让未编辑的前页也参与分谱对齐。
function hasPartNames(pages: readonly TaskPage[], ready: ReadonlyMap<string, ReadyMusicXmlPage>): boolean {
  return pages.some(page => {
    const attachments = ready.get(page.id)?.result.text_attachments ?? page.textAttachments
    return attachments?.some(item => item.role === 'instrument' && item.id.startsWith('part-name:'))
  })
}

export function planMusicXmlBatch(
  pages: readonly TaskPage[],
  text: string,
  ready: ReadonlyMap<string, ReadyMusicXmlPage>,
  savedOptions: ReadonlyMap<string, MusicXmlBatchPage['options']> = new Map(),
  pendingPageIds: ReadonlySet<string> = new Set(),
) {
  const activeBodies = pageBodies(pages, text)
  const retainedIds = new Set<string>()
  let upstreamChanged = hasPartNames(pages, ready)
  const inputs = pages.map((page, index): MusicXmlBatchPage => {
    const current = activeBodies[index]!
    const completed = ready.get(page.id)
    const baseline = page.textAnchorBaselineText || page.jianpuText
    const edited = page.jianpuDirty || !sameBody(current, baseline)
    if (page.status === 'transcription_pending' && !completed) {
      const retain = pendingPageIds.has(page.id) || page.jianpuDirty || (!!current.trim() && edited)
      if (retain) retainedIds.add(page.id)
      upstreamChanged = true
      return {
        page_id: page.id, kind: 'musicxml', ...xmlSource(page),
        options: savedOptions.get(page.id), jianpu_text: retain ? current || undefined : undefined,
        ...(page.textAttachments?.length ? { text_attachments: page.textAttachments } : {}),
      }
    }
    if (completed) {
      if (edited) retainedIds.add(page.id)
      upstreamChanged = true
      return {
        page_id: page.id,
        kind: 'musicxml',
        musicxml_file_id: completed.result.musicxml_file_id,
        working_musicxml: completed.result.musicxml_text || undefined,
        jianpu_text: edited ? current : undefined,
        options: completed.result.notation_options ?? undefined,
        ...(completed.result.text_attachments?.length
          ? { text_attachments: completed.result.text_attachments } : {}),
      }
    }
    if (page.status !== 'completed') upstreamChanged = true
    if (upstreamChanged && page.status === 'completed' && !edited
        && page.textAnchorBaselineText && (page.workingMusicxml || page.musicxmlFileId)) {
      return {
        page_id: page.id, kind: 'musicxml', options: savedOptions.get(page.id), ...xmlSource(page),
        ...(page.textAttachments?.length ? { text_attachments: page.textAttachments } : {}),
      }
    }
    return contextPage(page, current)
  })
  return { inputs, activeBodies, retainedIds }
}

export function readyMusicXmlBatch(
  pages: readonly TaskPage[], ready: ReadonlyMap<string, ReadyMusicXmlPage>,
): Map<string, ReadyMusicXmlPage> | null {
  const settled = new Map<string, ReadyMusicXmlPage>()
  for (const page of pages) {
    const completion = ready.get(page.id)
    if (page.status === 'failed' && page.taskId) return null
    if (page.status === 'processing' || page.status === 'pending') {
      if (!completion || page.taskId !== completion.taskId) return null
      settled.set(page.id, completion)
    }
  }
  return settled.size ? settled : null
}

export function sameMusicXmlBatchSources(before: readonly TaskPage[], after: readonly TaskPage[]): boolean {
  return before.length === after.length && before.every((page, index) => {
    const current = after[index]!
    return page.id === current.id && page.historyPageId === current.historyPageId
      && page.taskId === current.taskId && page.status === current.status
      && page.sourceRotation === current.sourceRotation && page.inputFileId === current.inputFileId
      && page.musicxmlFileId === current.musicxmlFileId && page.workingMusicxml === current.workingMusicxml
      && page.jianpuText === current.jianpuText && page.textHash === current.textHash
  })
}

export function musicXmlBatchExpectation(batch: HistoryBatch) {
  return {
    jianpu_text: batch.jianpu_text ?? '',
    pending_jianpu_page_ids: batch.pending_jianpu_page_ids ?? [],
    pages: batch.pages.map((page) => {
      if (!page.working_musicxml_sha256) throw new Error('历史页缺少工作 MusicXML 摘要')
      return {
        page_id: page.id,
        task_id: page.task_id,
        musicxml_file_id: page.musicxml_file_id,
        working_musicxml_sha256: page.working_musicxml_sha256,
        jianpu_text: page.jianpu_text,
        text_hash: page.text_hash ?? '',
        status: page.status,
        source_rotation: page.source_rotation ?? 0,
      }
    }),
  }
}
