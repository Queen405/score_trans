import type { MeasureEditBox } from '../api/render'

export interface MeasureChange {
  fileId: string
  box: MeasureEditBox
  original: string
  text: string
  voiceRows?: number
  previewSvg: string
}

export interface MeasureJournal {
  fileIds: string[]
  baselineText: string
  text: string
  changes: MeasureChange[]
}

export function measureBoxKey(box: Pick<MeasureEditBox, 'part_index' | 'index'>): string {
  return `${box.part_index}:${box.index}`
}

function sameOriginalMeasure(source: MeasureEditBox, box: MeasureEditBox): boolean {
  return source.index === box.index && source.source_start === box.source_start && source.source_end === box.source_end
}

export function sameRenderFiles(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((id, index) => id === b[index])
}

export function isPitchOnlyMeasureEdit(original: string, draft: string): boolean {
  return /^[\s0-7qshw'.,|]+$/i.test(original)
    && original.replace(/[1-7]/g, '#') === draft.replace(/[1-7]/g, '#')
}

export function rebaseMeasureBox(box: MeasureEditBox, changes: readonly MeasureChange[]): MeasureEditBox {
  const start = box.source_start
  const end = box.source_end
  if (start == null || end == null || box.source_page_index == null) return box
  let offset = 0
  let length = end - start
  for (const change of changes) {
    const source = change.box
    if (source.source_page_index !== box.source_page_index || source.source_start == null || source.source_end == null) continue
    if (sameOriginalMeasure(source, box)) {
      length = change.text.length
    } else if (source.source_end <= start) {
      offset += change.text.length - change.original.length
    } else if (source.source_start < end) {
      return { ...box, source_start: null, source_end: null }
    }
  }
  return { ...box, source_start: start + offset, source_end: start + offset + length }
}

type JournalVersion = 'pending' | 'saved'

function storageKey(historyId: number, version: JournalVersion): string {
  const key = `score-trans.measure-edits.v1:${historyId}`
  return version === 'saved' ? `${key}:saved` : key
}

export function readMeasureJournal(historyId: number, fileIds: readonly string[], text: string): MeasureJournal | null {
  for (const version of ['pending', 'saved'] as const) {
    try {
      const value = JSON.parse(localStorage.getItem(storageKey(historyId, version)) ?? 'null') as MeasureJournal | null
      if (value?.text === text && Array.isArray(value.fileIds) && sameRenderFiles(value.fileIds, fileIds)
        && Array.isArray(value.changes)) return value
    } catch {
      // A malformed local record does not prevent restoring the other version.
    }
  }
  return null
}

export function saveMeasureJournal(
  historyId: number, journal: MeasureJournal | null, version: JournalVersion = 'pending',
): void {
  try {
    const key = storageKey(historyId, version)
    if (journal?.changes.length) {
      const sourceEdits = journal.changes.map((change) => ({ ...change, previewSvg: '' }))
      localStorage.setItem(key, JSON.stringify({ ...journal, changes: sourceEdits }))
    } else localStorage.removeItem(key)
  } catch {
    // The current source is saved by the history flow even without local preview storage.
  }
}
