import { computed, ref, watch, nextTick } from 'vue'
import { measureRows } from '../utils/measureVoices'
import { useWorkspaceStore } from '../stores/workspace'
import { type JianpuLayoutConfig } from '../utils/jianpuLayout'
import { renderApi, type MeasureEditBox } from '../api/render'
import {
  isPitchOnlyMeasureEdit,
  measureBoxKey,
  rebaseMeasureBox,
  sameRenderFiles,
  saveMeasureJournal,
  type MeasureJournal,
} from '../utils/measureEdits'
import type { BatchMeasurePreviewResponse } from '../models/contracts'
import type { PublicationMeasureEdit, RenderPageMeasureBox } from '../models/types'
import { parseJianpuPageSections, jianpuPageSectionBodyOffset } from '../utils/jianpuPageSections'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import type { Ref } from 'vue'

function measureInput(box: MeasureEditBox, layout: JianpuLayoutConfig, draft: string) {
  return {
    draft, key: box.key, beats: box.beats, beat_type: box.beat_type,
    break_beams_at_beat: layout.jianpu_break_beams_at_beat,
    jianpu_note_font: layout.jianpu_note_font,
    jianpu_note_weight: layout.jianpu_note_weight,
  }
}

function appliedNotation(box: MeasureEditBox) {
  return {
    applied_key: box.display_key,
    applied_voices: box.display_voices,
    applied_accidentals: box.display_accidentals,
  }
}

// A measure box's source range is relative to the source page body that
// produced it, and one output page can span several source pages. Resolve the
// body offset per box from its own source_page_index before splicing.
function resolveMeasureFullRange(
  box: RenderPageMeasureBox, text: string,
): { start: number; end: number } | null {
  if (box.source_start == null || box.source_end == null) return null
  const sections = parseJianpuPageSections(text)
  if (!sections.length) return null
  const order = sections.findIndex((section) => section.pageIndex === box.source_page_index)
  if (order < 0) return null
  const base = jianpuPageSectionBodyOffset(text, sections, order)
  const start = base + box.source_start
  const end = base + box.source_end
  if (start < 0 || end > text.length || start > end) return null
  return { start, end }
}

interface MeasureJournalOptions {
  jianpuText: Ref<string>
  finalSvgFileIds: Ref<string[]>
  playbackPosition: Ref<{ tick: number; onsetTick: number; ppq: number }>
  finalSvgFileId: Readonly<Ref<string>>
  isViewingFinal: Ref<boolean>
  currentLayoutConfig: Readonly<Ref<JianpuLayoutConfig>>
  currentHistoryBatchId: () => number | null
}

/** 小节编辑基于原始 SVG 和源页区间。确认时只登记覆盖记录，整曲重排后才释放基准。 */
export function useMeasureJournal({
  jianpuText, finalSvgFileIds, playbackPosition, finalSvgFileId, isViewingFinal,
  currentLayoutConfig, currentHistoryBatchId,
}: MeasureJournalOptions) {
  const store = useWorkspaceStore()
  const message = useMessage()

  const inlineMeasureEditText = ref<string | null>(null)
  const measureIndexUnavailable = ref(false)
  const measureIndex = ref<{ fileId: string; boxes: MeasureEditBox[] }>({ fileId: '', boxes: [] })
  const cachedMeasureIndexes = new Map<string, MeasureEditBox[]>()
  const measureJournal = ref<MeasureJournal | null>(null)
  const activeMeasureJournal = computed(() => {
    const journal = measureJournal.value
    return journal?.changes.length && journal.text === jianpuText.value
      && sameRenderFiles(journal.fileIds, finalSvgFileIds.value) ? journal : null
  })
  const renderPlaybackPosition = computed(() => !store.currentBatchRenderOutputStale
    || activeMeasureJournal.value?.changes.every(({ original, text }) => isPitchOnlyMeasureEdit(original, text))
    ? playbackPosition.value
    : { tick: -1, onsetTick: -1, ppq: 480 })
  const currentRenderMeasureBoxes = computed(() => measureIndex.value.fileId === finalSvgFileId.value
    ? measureIndex.value.boxes.map((box) => rebaseMeasureBox(box, measureJournal.value?.changes ?? []))
    : [])
  const restoredMeasurePreviews = new Map<string, string>()
  const previewRevision = ref(0)
  const visibleMeasureEdits = computed(() => {
    void previewRevision.value
    return measureJournal.value?.changes.filter((change) => change.fileId === finalSvgFileId.value)
      .map((change) => ({ ...change, previewSvg: change.previewSvg || restoredMeasurePreviews.get(previewKey(change.fileId, change.box, change.text)) || '' })) ?? []
  })
  watch([isViewingFinal, finalSvgFileId, measureJournal], async ([viewing, fileId, journal], _, onCleanup) => {
    if (!viewing || !journal || !fileId) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    for (const change of journal.changes) {
      if (controller.signal.aborted) return
      const key = previewKey(change.fileId, change.box, change.text)
      if (change.fileId !== fileId || change.previewSvg || !change.text.trim() || restoredMeasurePreviews.has(key)) continue
      const result = await renderApi.batchMeasurePreview({
        ...appliedNotation(change.box),
        voice_rows: change.voiceRows,
        ...measureInput(change.box, currentLayoutConfig.value, change.text),
      }, controller.signal)
      if (!controller.signal.aborted && result.data?.svg) restoredMeasurePreviews.set(key, result.data.svg)
    }
    if (!controller.signal.aborted) previewRevision.value++
  })

  function sameMeasure(a: RenderPageMeasureBox, b: RenderPageMeasureBox): boolean {
    return a.part_index === b.part_index && a.index === b.index
      && a.source_page_index === b.source_page_index
  }

  function resolveMeasureEdit(edit: PublicationMeasureEdit): string | null {
    const box = currentRenderMeasureBoxes.value.find((item) =>
      sameMeasure(item, edit.box)
      && item.source_start === edit.box.source_start
      && item.source_end === edit.box.source_end,
    )
    const range = box && resolveMeasureFullRange(box, jianpuText.value)
    const text = jianpuText.value
    if (!range || text.slice(range.start, range.end) !== edit.original) return null
    return text.slice(0, range.start) + edit.draft + text.slice(range.end)
  }

  function previewKey(fileId: string, box: MeasureEditBox, draft: string): string {
    return JSON.stringify([
      fileId, measureBoxKey(box), currentLayoutConfig.value.jianpu_break_beams_at_beat,
      currentLayoutConfig.value.jianpu_note_font, currentLayoutConfig.value.jianpu_note_weight, draft,
    ])
  }

  let lastMeasurePreview: { key: string; result: BatchMeasurePreviewResponse } | null = null

  async function previewMeasureEdit(
    edit: PublicationMeasureEdit,
    signal?: AbortSignal, applied = false,
  ): Promise<BatchMeasurePreviewResponse | null> {
    const box = measureIndex.value.boxes.find((item) => sameMeasure(item, edit.box))
    if (!box || measureIndex.value.fileId !== finalSvgFileId.value) return null
    if (/^\s*\/\/\s*@(page|part)\b/m.test(edit.draft)) {
      return { error: t('convert.editor.measureSectionMarker') }
    }
    const rows = measureRows(measureIndex.value.boxes, box)
    const notation = applied ? appliedNotation(box) : rows.length > 1 ? { applied_voices: box.display_voices } : undefined
    const key = JSON.stringify([previewKey(finalSvgFileId.value, box, edit.draft), notation])
    if (lastMeasurePreview?.key === key) return lastMeasurePreview.result
    const response = await renderApi.batchMeasurePreview({
      ...notation,
      voice_rows: rows.length,
      ...measureInput(box, currentLayoutConfig.value, edit.draft),
    }, signal)
    if (response.data && !signal?.aborted) lastMeasurePreview = { key, result: response.data }
    return response.data ?? null
  }

  function persistMeasureJournal(): void {
    const historyId = currentHistoryBatchId()
    if (historyId) saveMeasureJournal(historyId, measureJournal.value)
  }

  function clearMeasureJournal(): void {
    measureJournal.value = null
    persistMeasureJournal()
  }

  function recordMeasureChange(
    payload: PublicationMeasureEdit, box: MeasureEditBox, text: string, voiceRows: number,
    preview: BatchMeasurePreviewResponse,
  ): void {
    const fileId = finalSvgFileId.value
    const previous = measureJournal.value
    const existing = previous?.changes.find((change) => sameMeasure(change.box, box))
    const original = existing?.original ?? payload.original
    const changes = previous?.changes.filter((change) => !sameMeasure(change.box, box)) ?? []
    if (payload.draft !== original) {
      changes.push({ fileId, box, voiceRows, original, text: payload.draft, previewSvg: preview.svg ?? '' })
      if ((preview.voice_rows ?? 1) > voiceRows) message.info(t('convert.editor.measureExtraVoices'))
    }
    const baselineText = previous?.baselineText ?? jianpuText.value
    measureJournal.value = changes.length ? { fileIds: [...finalSvgFileIds.value], baselineText, text, changes } : null
    store.setBatchRenderOutputStale(text !== baselineText)
  }

  async function handleMeasureCommit(payload: PublicationMeasureEdit & {
    onSettled?: (accepted: boolean) => void
  }): Promise<void> {
    const text = resolveMeasureEdit(payload)
    const rows = measureRows(measureIndex.value.boxes, payload.box)
    const box = measureIndex.value.boxes.find(item => sameMeasure(item, rows[0]!))
    if (text === null || !box || !isViewingFinal.value) {
      payload.onSettled?.(false)
      return
    }
    const fileId = finalSvgFileId.value
    const workspaceId = store.currentBatchId
    const previousText = jianpuText.value
    let accepted = false
    try {
      const preview = await previewMeasureEdit(payload, undefined, true)
      if (workspaceId !== store.currentBatchId || previousText !== jianpuText.value || fileId !== finalSvgFileId.value) return
      if (!preview || preview.error) {
        message.warning(preview?.error || t('convert.editor.measurePreviewFailed'))
        return
      }
      recordMeasureChange(payload, box, text, rows.length, preview)
      inlineMeasureEditText.value = text
      jianpuText.value = text
      await nextTick()
      persistMeasureJournal()
      accepted = true
    } finally {
      payload.onSettled?.(accepted)
    }
  }

  return {
    inlineMeasureEditText, measureIndexUnavailable, measureIndex, cachedMeasureIndexes,
    measureJournal, activeMeasureJournal, renderPlaybackPosition,
    currentRenderMeasureBoxes, restoredMeasurePreviews, visibleMeasureEdits, sameMeasure,
    previewMeasureEdit, clearMeasureJournal, handleMeasureCommit,
  }
}
