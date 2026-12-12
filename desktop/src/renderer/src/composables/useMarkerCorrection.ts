import { computed, ref, watch, nextTick } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { type JianpuLayoutConfig } from '../utils/jianpuLayout'
import { useLogStore } from '../stores/log'
import { correctApi } from '../api/correct'
import { historyApi } from '../api/history'
import { requireData } from '../api/client'
import type { CorrectableEntityDTO, SheetEntitiesDTO } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { precedingMusicXmlPages } from '../utils/musicXmlBatch'
import { replaceJianpuSectionBody } from '../utils/jianpuPageSections'
import { hashJianpuText, hasJianpuTextEdits, preserveEditedJianpuText } from '../utils/jianpuTextState'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import { candidateMatchesTag } from '../utils/shapeDescriptor'
import { transposeOctave } from '../utils/jianpuTranspose'
import { createWorkspacePersistence } from '../utils/workspacePersistence'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import type { Ref } from 'vue'

interface MarkerCorrectionOptions {
  selectedSourceId: Ref<string>
  handleOriginalSourceClick: (sourceId: string) => Promise<void>
  currentPageJianpuText: (text?: string) => string
  jianpuText: Ref<string>
  currentBatchLocalIndex: Readonly<Ref<number>>
  currentLayoutConfig: Readonly<Ref<JianpuLayoutConfig>>
  workspacePersistence: ReturnType<typeof createWorkspacePersistence>
  setFinalSvgFileIds: (ids: string[]) => void
  jianpuEditorRef: Readonly<Ref<{ getSelectionRange: () => { start: number; end: number } | null; selectRange: (start: number, end: number, options?: { flash?: boolean }) => boolean } | null>>
}


/** 候选选择和删除共用一次编辑会话。切换源页时中止旧请求，提交时保留用户对正文的并行编辑。 */
export function useMarkerCorrection({
  selectedSourceId, handleOriginalSourceClick, currentPageJianpuText, jianpuText,
  currentBatchLocalIndex, currentLayoutConfig, workspacePersistence, setFinalSvgFileIds,
  jianpuEditorRef,
}: MarkerCorrectionOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const log = useLogStore()

  const editMode = ref(false)
  const deletedEntityIds = ref<Set<string>>(new Set())
  const candidateSelections = ref<Record<string, string>>({})
  const effectiveCandidateSelections = computed(() => {
    const selections: Record<string, string> = {}
    for (const [sourceId, shape] of Object.entries(candidateSelections.value)) {
      // 删除优先于候选：保留本地选择以便恢复时继续使用，但不要在一次请求中
      // 同时发送删除和候选，后端会将该 glyph 重新插入 MusicXML。
      if (deletedEntityIds.value.has(sourceId)) continue
      const entity = correctableEntities.value.find((item) => item.source_id === sourceId)
      const glyph = correctableSheet.value?.suspicious_glyphs?.find((item) => item.glyph_id === sourceId)
      const candidate = entity?.candidates?.find((item) => item.shape === shape)
        ?? glyph?.candidates?.find((item) => item.shape === shape)
      if (candidate && (entity || glyph)) {
        selections[sourceId] = shape
      }
    }
    return selections
  })
  const selectedGlyphId = ref('')
  const selectedGlyph = computed(() => correctableSheet.value?.suspicious_glyphs?.find(
    (glyph) => glyph.glyph_id === selectedGlyphId.value,
  ))
  const selectedEntityCandidates = computed(() => {
    const entity = selectedEntity.value
    if (!entity) return []
    return (entity.candidates ?? [])
      .filter((candidate) => candidateMatchesTag(candidate.shape, entity.tag, entity.shape))
      .slice(0, 5)
  })
  const selectedGlyphCandidates = computed(() => {
    const glyph = selectedGlyph.value
    if (!glyph) return []
    return (glyph.candidates ?? [])
      .filter((candidate) => candidateMatchesTag(candidate.shape, glyph.tag, glyph.shape))
      .slice(0, 5)
  })
  const appliedDeletedSourceIds = computed(() => store.currentPage?.deletedSourceIds ?? [])
  const correctableSheet = ref<SheetEntitiesDTO | null>(null)
  const correctableEntities = computed<CorrectableEntityDTO[]>(
    () => correctableSheet.value?.entities ?? [],
  )
  const selectedEntity = computed(() => correctableEntities.value.find(
    (entity) => entity.source_id === selectedSourceId.value,
  ))
  const selectedCandidateShape = computed(() => selectedEntity.value
    ? candidateSelections.value[selectedEntity.value.source_id] ?? selectedEntity.value.shape
    : selectedGlyph.value
      ? candidateSelections.value[selectedGlyph.value.glyph_id] ?? ''
      : '')
  const selectedEntityDisplayGrade = computed(() => {
    const selectedShape = selectedCandidateShape.value
    return selectedEntity.value?.candidates?.find((candidate) => candidate.shape === selectedShape)?.score
      ?? selectedEntity.value?.grade
      ?? selectedGlyph.value?.candidates?.find((candidate) => candidate.shape === selectedShape)?.score
      ?? selectedGlyph.value?.grade
      ?? 0
  })
  const applying = ref(false)
  const loadingEntities = ref(false)
  let entityLoadController: AbortController | null = null

  const canEditMarkers = computed(() => (
    !!store.omrFileId
    && !!store.sourceMapFileId
    && !!store.originalMusicxml
    && /\.(png|jpe?g|tiff?|webp)$/i.test(store.originalFileName)
  ))
  const canLoadMarkerData = computed(() => !!store.omrFileId && !!store.sourceMapFileId)
  const canOpenMarkerEditor = computed(() => (
    !!store.originalFileId
    && /\.(png|jpe?g|tiff?|webp)$/i.test(store.originalFileName)
  ))
  watch(() => store.currentPage?.id ?? '', () => {
    entityLoadController?.abort()
    entityLoadController = null
    loadingEntities.value = false
    editMode.value = false
    correctableSheet.value = null
    deletedEntityIds.value = new Set(store.currentPage?.deletedSourceIds ?? [])
  }, { immediate: true })

  async function enterEditMode() {
    if (!canLoadMarkerData.value) {
      message.warning(t('convert.marker.missingSourceData'))
      return
    }
    editMode.value = true
    if (correctableSheet.value && store.originalMusicxml) return

    const controller = new AbortController()
    entityLoadController = controller
    loadingEntities.value = true
    try {
      await ensureCurrentMusicXml(controller)
      if (!controller.signal.aborted && !correctableSheet.value) await loadEntities(controller)
    } catch (error: unknown) {
      if (!controller.signal.aborted) {
        editMode.value = false
        message.error(error instanceof Error ? error.message : String(error))
      }
    } finally {
      if (entityLoadController === controller) {
        entityLoadController = null
        loadingEntities.value = false
      }
    }
  }

  function cancelEditMode() {
    entityLoadController?.abort()
    entityLoadController = null
    loadingEntities.value = false
    editMode.value = false
    // 取消 = 放弃本次所有暂存：删除集合与候选选择都回到已应用基线
    deletedEntityIds.value = new Set(store.currentPage?.deletedSourceIds ?? [])
    candidateSelections.value = { ...(store.currentPage?.recognitionCandidateSelections ?? {}) }
  }

  async function ensureCurrentMusicXml(controller?: AbortController): Promise<void> {
    const page = store.currentPage
    if (!page || page.originalMusicxml || !page.historyPageId) return
    const signal = controller?.signal
    const detail = await requireData(historyApi.getPage(page.historyPageId, signal))
    if (signal?.aborted || store.currentPage?.id !== page.id) return
    store.patchPageById(page.id, {
      originalMusicxml: detail.original_musicxml ?? '',
      workingMusicxml: detail.working_musicxml ?? '',
    })
  }

  async function loadEntities(controller: AbortController): Promise<void> {
    const pageId = store.currentPage?.id
    const omrFileId = store.omrFileId
    const sourceMapFileId = store.sourceMapFileId
    if (!pageId || !omrFileId || !sourceMapFileId) return
    const { data, error } = await correctApi.getEntities(
      omrFileId,
      sourceMapFileId,
      controller.signal,
    )
    if (controller.signal.aborted || store.currentPage?.id !== pageId) return
    if (error) {
      editMode.value = false
      message.error(error.message)
      return
    }
    const sheets = data.sheets ?? []
    if (sheets.length !== 1) {
      editMode.value = false
      message.warning(sheets.length ? t('convert.marker.multiPageOmr') : t('convert.marker.noSafeMark'))
      return
    }
    correctableSheet.value = sheets[0] ?? null
    candidateSelections.value = { ...(store.currentPage?.recognitionCandidateSelections ?? {}) }
  }

  /**
   * 选择候选只写入本地暂存：五线谱上用覆盖层即时预览，
   * 简谱与 MusicXML 必须等用户点「应用」才会变。
   */
  function selectCandidate(sourceId: string, shape: string): void {
    if (applying.value) return
    const isCurrentEntity = selectedEntity.value?.source_id === sourceId
    const isCurrentGlyph = selectedGlyph.value?.glyph_id === sourceId
    // 未识别 glyph 使用独立的候选集合。之前这里始终查找
    // selectedEntityCandidates，导致 glyph 面板里的按钮看得见但点击后
    // candidate 为 undefined，函数直接返回，选择既不会暂存也不会写回。
    const candidate = (isCurrentEntity
      ? selectedEntityCandidates.value
      : isCurrentGlyph
        ? selectedGlyphCandidates.value
        : []
    ).find((item) => item.shape === shape)
    if (!candidate || (!isCurrentEntity && !isCurrentGlyph)) return
    if (candidateSelections.value[sourceId] === shape) return
    candidateSelections.value = { ...candidateSelections.value, [sourceId]: shape }
    // 选中候选意味着这个标记要保留，顺带撤销它待删除的状态。
    if (deletedEntityIds.value.has(sourceId)) {
      const next = new Set(deletedEntityIds.value)
      next.delete(sourceId)
      deletedEntityIds.value = next
    }
  }

  /** 未识别字形应用后会成为乐谱里的真实音符：点击它定位到简谱对应位置。 */
  async function locateGlyphInJianpu(glyphId: string): Promise<void> {
    // 插入音符的来源被解析成 glyph 自身的 id（s1:g7），旧数据则可能是 MusicXML 元素 id（st__n-s1-g7）
    const keys = [glyphId, `st__n-${glyphId.replace(/:/g, '-')}`]
    const anchor = store.textAnchors.find(
      (item) => keys.some((key) => item.source_id === key || item.source_id.startsWith(`${key}__`)),
    )
    if (!anchor) {
      message.info(t('convert.marker.glyphNotApplied'))
      return
    }
    await handleOriginalSourceClick(anchor.source_id)
    // 定位会清空 selectedGlyphId，这里补回来，让符号保持选中框
    selectedGlyphId.value = glyphId
  }

  /** 右键选择待编辑 glyph；普通预览模式点击已应用 glyph 时定位简谱。 */
  function selectSuspiciousGlyph(glyphId: string, openEditor = true): void {
    selectedGlyphId.value = glyphId
    selectedSourceId.value = ''
    if (!editMode.value) {
      void locateGlyphInJianpu(glyphId)
      return
    }
    if (openEditor) return
  }

  function toggleEntityDelete(sourceId: string) {
    const next = new Set(deletedEntityIds.value)
    if (next.has(sourceId)) {
      next.delete(sourceId)
    } else {
      next.add(sourceId)
    }
    deletedEntityIds.value = next
  }

  /** 「已编辑」= 删除状态或识别形状相对已应用基线发生了变化。 */
  const editedCount = computed(() => {
    const baseDeleted = new Set(store.currentPage?.deletedSourceIds ?? [])
    const baseSelections = store.currentPage?.recognitionCandidateSelections ?? {}
    const ids = new Set<string>([
      ...deletedEntityIds.value,
      ...baseDeleted,
      ...Object.keys(effectiveCandidateSelections.value),
      ...Object.keys(baseSelections),
    ])
    let count = 0
    for (const id of ids) {
      const deletedChanged = deletedEntityIds.value.has(id) !== baseDeleted.has(id)
      const selectionChanged = (effectiveCandidateSelections.value[id] ?? '')
        !== (baseSelections[id] ?? '')
      if (deletedChanged || selectionChanged) count += 1
    }
    return count
  })

  async function applyCorrections(options: {
    keepEditing?: boolean
    silent?: boolean
  } = {}): Promise<boolean> {
    const page = store.currentPage
    if (!page) return false
    if (!canEditMarkers.value) {
      message.warning(t('convert.marker.missingMusicxml'))
      return false
    }
    const unresolvedCandidateIds = Object.keys(candidateSelections.value).filter(
      (sourceId) => !deletedEntityIds.value.has(sourceId)
        && !(sourceId in effectiveCandidateSelections.value),
    )
    if (unresolvedCandidateIds.length > 0) {
      message.warning(t('convert.marker.candidatesNotReady'))
      return false
    }
    const baseline = new Set(page.deletedSourceIds ?? [])
    const current = deletedEntityIds.value
    const baselineSelections = page.recognitionCandidateSelections ?? {}
    const selectedChanges = Object.keys(effectiveCandidateSelections.value).some(
      (id) => effectiveCandidateSelections.value[id] !== baselineSelections[id],
    ) || Object.keys(baselineSelections).some((id) => !effectiveCandidateSelections.value[id])
    const hasPendingChange = selectedChanges ||
      [...current].some((id) => !baseline.has(id)) ||
      [...baseline].some((id) => !current.has(id))
    if (!hasPendingChange) {
      if (!options.silent) message.info(t('convert.marker.noChanges'))
      return false
    }
    const deletedSourceIds = [...current]
    const candidateSelectionPayload = { ...effectiveCandidateSelections.value }
    const editedPageText = currentPageJianpuText()
    applying.value = true
    try {
      const preserveEditedText = await hasJianpuTextEdits(
        editedPageText,
        page.textAnchorBaselineText,
        page.textHash,
        page.jianpuDirty,
      )
      const data = await requireData(correctApi.apply({
        original_musicxml: page.originalMusicxml,
        preceding_pages: precedingMusicXmlPages(
          store.currentBatchPages, jianpuText.value, Math.max(0, currentBatchLocalIndex.value),
        ),
        deleted_source_ids: deletedSourceIds,
        candidate_selections: candidateSelectionPayload,
        omr_file_id: page.omrFileId,
        source_map_file_id: page.sourceMapFileId,
        text_attachments: page.textAttachments,
        options: {
          target_key: settings.targetKey,
          accidental_mode: settings.accidentalMode,
          polyphony_mode: settings.polyphonyMode,
          instrument_profile: 'general',
          title: page.textAttachments.find((item) => item.role === 'title')?.text || undefined,
          show_measure_numbers: settings.showMeasureNumbers,
          measure_number_mode: settings.measureNumberMode,
          ...currentLayoutConfig.value,
        },
      }))
      if (store.currentPage?.id !== page.id) {
        message.warning(t('convert.marker.pageSwitched'))
        return false
      }
      const svgFileIds = data.svg_file_ids ?? []
      const corrected = splitJianpuAndOcr(data.jianpu_text)
      const alignment = reconcileTextAnchors(
        data.jianpu_text,
        corrected.jianpuText,
        data.text_anchors ?? [],
      )
      const textAnchorBaselineAnchors = alignment.reconciled
        ? alignment.anchors
        : (data.text_anchors ?? []).map((anchor) => ({ ...anchor, valid: false }))
      const textHash = await hashJianpuText(corrected.jianpuText)
      const nextPageText = preserveEditedJianpuText(
        editedPageText,
        corrected.jianpuText,
        preserveEditedText,
        page.textAnchorBaselineText,
      )
      const nextTextAnchors = reconcileTextAnchors(
        corrected.jianpuText,
        nextPageText,
        textAnchorBaselineAnchors,
        page.textAnchors,
      ).anchors
      const nextBatchText = replaceJianpuSectionBody(
        jianpuText.value,
        Math.max(0, currentBatchLocalIndex.value),
        nextPageText,
        { inputFileName: page.inputFileName },
      )
      const retainedDeletedCandidates = Object.fromEntries(
        deletedSourceIds.flatMap((sourceId) => {
          const shape = candidateSelections.value[sourceId]
          return shape ? [[sourceId, shape]] : []
        }),
      )
      const appliedCandidateSelections = data.applied_candidate_selections ?? {}
      const unappliedCandidateSelections = Object.fromEntries(
        Object.entries(candidateSelectionPayload).filter(([sourceId]) => (
          !(sourceId in appliedCandidateSelections) && !deletedSourceIds.includes(sourceId)
        )),
      )
      const unappliedCount = Object.keys(unappliedCandidateSelections).length
      // 删除时不把候选写入 MusicXML，但保留用户选项；之后恢复标记即可恢复候选。
      // 历史基线只记录真正写入的候选，未应用项仅保留在本次编辑会话中供重试。
      const savedCandidateSelections = {
        ...appliedCandidateSelections,
        ...retainedDeletedCandidates,
      }
      const nextSvgFileIds = preserveEditedText ? [] : svgFileIds
      const pagePatch: Partial<TaskPage> = {
        workingMusicxml: data.working_musicxml,
        jianpuText: nextPageText,
        jianpuDirty: preserveEditedText,
        deletedSourceIds,
        recognitionCandidateSelections: savedCandidateSelections,
        textAnchors: nextTextAnchors,
        textAnchorBaselineText: corrected.jianpuText,
        textAnchorBaselineAnchors,
        // Hash the same canonical text used by the baseline anchors so restored
        // manual edits are compared against one consistent reference.
        textHash,
        svgFileId: nextSvgFileIds[0] ?? '',
        svgFileIds: nextSvgFileIds,
      }
      await workspacePersistence.saveBatch(store, page.batchId, 'save', {
        pages: store.currentBatchPages.map((entry) =>
          entry.id === page.id ? { ...entry, ...pagePatch } : entry,
        ),
        jianpuText: nextBatchText,
        renderPageFileIds: [],
        renderOutputStale: true,
        renderLayoutKey: '',
      })
      store.patchPageById(page.id, pagePatch)
      candidateSelections.value = {
        ...savedCandidateSelections,
        ...unappliedCandidateSelections,
      }
      store.setBatchJianpuText(nextBatchText, false)
      store.setBatchRenderPageFileIds([])
      setFinalSvgFileIds([])
      const correctionWarnings = data.warnings ?? []
      for (const warning of correctionWarnings) {
        log.addLog(warning, 'warn')
      }
      if (unappliedCount > 0) {
        editMode.value = true
        if (!options.silent) {
          message.warning(t('convert.marker.applyPartial', { count: unappliedCount }))
        }
        return false
      }
      if (!options.silent) message.success(t('convert.marker.applied'))
      if (!options.keepEditing) editMode.value = false
      return true
    } catch (e: unknown) {
      const detail = e instanceof Error ? e.message : String(e)
      log.addError(t('convert.marker.applyFailed', { detail }))
      message.error(detail)
      return false
    } finally {
      applying.value = false
    }
  }

  function transposeOctaveShift(direction: 1 | -1): void {
    if (!store.currentBatchId) return
    const sel = jianpuEditorRef.value?.getSelectionRange()
    const hasRange = !!sel && sel.end > sel.start
    let next: string
    let reveal: { start: number; end: number } | null = null
    if (hasRange) {
      const sub = jianpuText.value.slice(sel!.start, sel!.end)
      const transposed = transposeOctave(sub, direction)
      next =
        jianpuText.value.slice(0, sel!.start)
        + transposed
        + jianpuText.value.slice(sel!.end)
      reveal = { start: sel!.start, end: sel!.start + transposed.length }
    } else {
      next = transposeOctave(jianpuText.value, direction)
    }
    if (next === jianpuText.value) return
    jianpuText.value = next
    if (reveal) {
      nextTick(() =>
        jianpuEditorRef.value?.selectRange(reveal.start, reveal.end, { flash: false }),
      )
    }
    message.success(direction > 0 ? t('convert.editor.octaveUpDone') : t('convert.editor.octaveDownDone'))
  }

  return {
    editMode, deletedEntityIds, candidateSelections, effectiveCandidateSelections,
    selectedGlyphId, selectedGlyph, selectedEntityCandidates, selectedGlyphCandidates,
    appliedDeletedSourceIds, correctableSheet, correctableEntities, selectedEntity,
    selectedCandidateShape, selectedEntityDisplayGrade, applying, loadingEntities,
    canEditMarkers, canOpenMarkerEditor, enterEditMode, cancelEditMode,
    ensureCurrentMusicXml, selectCandidate, selectSuspiciousGlyph, toggleEntityDelete,
    editedCount, applyCorrections, transposeOctaveShift,
  }
}
