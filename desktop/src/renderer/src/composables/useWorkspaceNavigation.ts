import { computed, ref, watch, onUnmounted, nextTick } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSyntaxDiagnosticsStore } from '../stores/syntaxDiagnostics'
import { filesApi } from '../api/files'
import { renderApi, type MeasureEditBox, type PageNavigation } from '../api/render'
import { diagnosticMeasure, diagnosticMeasureSource } from '../utils/diagnosticMeasure'
import { rebaseMeasureBox } from '../utils/measureEdits'
import type { SyntaxDiagnostic } from '../models/types'
import PublicationPreview from '../components/PublicationPreview.vue'
import { saveRenderPageIndex } from './useViewPersistence'
import { parseJianpuPageSections, jianpuPageSectionBodyOffset } from '../utils/jianpuPageSections'
import { playbackPage, type PlaybackRange } from '../utils/playbackNavigation'
import { pageScopedEditorAnchors, sourceAnchorRange } from '../utils/sourceAnchorSelection'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import { useMeasureJournal } from './useMeasureJournal'
import { usePublicationState } from './usePublicationState'
import type { Ref } from 'vue'

interface WorkspaceNavigationOptions {
  publication: ReturnType<typeof usePublicationState>
  journal: ReturnType<typeof useMeasureJournal>
  jianpuText: Ref<string>
  jianpuEditorRef: Readonly<Ref<{selectRange: (start: number, end: number, options?: {flash?: boolean; selectText?: boolean}) => boolean} | null>>
  hasPendingMeasureEdit: () => boolean
  canRenderCurrentScore: Readonly<Ref<boolean>>
  generateFinalPreview: () => Promise<boolean>
  svgPreviewRef: Readonly<Ref<InstanceType<typeof PublicationPreview> | null>>
  canDisplayFinalRender: Readonly<Ref<boolean>>
  hasFreshRenderCache: () => boolean
  flushPendingEdits: (mode?: 'save' | 'preview' | 'persist') => Promise<boolean>
  selectedSourceId: Ref<string>
  selectedGlyphId: Ref<string>
  editMode: Ref<boolean>
  currentBatchLocalIndex: Readonly<Ref<number>>
  currentNoteIndex: Ref<number>
  errorLine: Ref<number>
  flashCurrentPageSection: (source: string) => void
  playbackPosition: Ref<{tick: number; onsetTick: number; ppq: number}>
}

/** 原谱按来源页定位，排版谱按渲染页定位。每次换谱取消旧索引请求，避免晚到的结果移动当前视口。 */
export function useWorkspaceNavigation({
  publication, journal, jianpuText, jianpuEditorRef, hasPendingMeasureEdit,
  canRenderCurrentScore, generateFinalPreview, svgPreviewRef, canDisplayFinalRender,
  hasFreshRenderCache, flushPendingEdits, selectedSourceId, selectedGlyphId, editMode,
  currentBatchLocalIndex, currentNoteIndex, errorLine, flashCurrentPageSection,
  playbackPosition,
}: WorkspaceNavigationOptions) {
  const store = useWorkspaceStore()
  const syntaxStore = useSyntaxDiagnosticsStore()
  const message = useMessage()
  const { isViewingFinal, finalSvgFileId, layoutEditorOpen, isRenderingFinal, finalSvgFileIds, finalRenderPageIndex, missingRenderIds, setFinalSvgFileIds, currentPageSvgIds, visibleRenderMissing } = publication
  const { activeMeasureJournal, renderPlaybackPosition, measureJournal, cachedMeasureIndexes, measureIndexUnavailable, measureIndex } = journal

  const originalPreviewRef = ref<InstanceType<typeof import('../components/WorkspaceOriginalPane.vue').default> | null>(null)
  let jianpuToOriginalNavigationDepth = 0
  let preserveEditorForSourcePageId: string | null = null

  const renderSourcePageLookup = ref<Record<string, number>>({})
  let renderLookupReady: Promise<boolean> | undefined
  let navigationController: AbortController | null = null
  const renderPlaybackRanges = ref<Array<PlaybackRange | null>>([])
  const clickableSourceIds = computed(() => {
    if (isViewingFinal.value && !finalSvgFileId.value) return []
    return [...new Set(
      store.textAnchors
        .filter((anchor) => anchor.valid !== false)
        .map((anchor) => anchor.source_id),
    )]
  })
  const mappedSourceIds = computed(() => {
    if (isViewingFinal.value && !finalSvgFileId.value) return []
    return [...new Set(
      (store.currentPage?.textAnchorBaselineAnchors ?? [])
        .map((anchor) => anchor.source_id),
    )]
  })
  const editorSourceAnchors = computed(() => {
    const text = jianpuText.value
    const sections = parseJianpuPageSections(text)
    const pages = store.currentBatchPages
    return pageScopedEditorAnchors(sections.flatMap((section, order) => {
      const sourcePageIndex = pages[section.pageIndex] ? section.pageIndex : order
      const page = pages[sourcePageIndex]
      if (!page) return []
      return [{
        pageIndex: sourcePageIndex,
        bodyOffset: jianpuPageSectionBodyOffset(text, sections, order),
        anchors: page.textAnchors,
      }]
    }))
  })
  let diagnosticLocateController: AbortController | null = null

  watch(() => syntaxStore.selectionVersion, () => {
    diagnosticLocateController?.abort()
    const diagnostic = syntaxStore.activeId
      ? syntaxStore.diagnostics.find((item) => item.id === syntaxStore.activeId)
      : undefined
    if (diagnostic && syntaxStore.validatedText === jianpuText.value) {
      void selectSyntaxDiagnostic(diagnostic, { selectText: false })
    }
  })

  async function selectSyntaxDiagnostic(diagnostic: SyntaxDiagnostic, options: { selectText?: boolean } = {}): Promise<void> {
    diagnosticLocateController?.abort()
    if (!isViewingFinal.value) {
      jianpuEditorRef.value?.selectRange(diagnostic.start, diagnostic.end, options)
      return
    }
    if (!diagnostic.measure || layoutEditorOpen.value || !store.currentBatchId) return
    if (hasPendingMeasureEdit()) {
      message.info(t('convert.editor.finishMeasureBeforeDiagnostic'))
      return
    }
    const controller = new AbortController()
    const { signal } = controller
    diagnosticLocateController = controller
    const batchId = store.currentBatchId
    const text = jianpuText.value
    const stillCurrent = () => !signal.aborted && isViewingFinal.value && !layoutEditorOpen.value
      && store.currentBatchId === batchId && jianpuText.value === text
    function canNavigate(): boolean {
      if (!stillCurrent()) return false
      if (!hasPendingMeasureEdit()) return true
      message.info(t('convert.editor.finishMeasureBeforeDiagnostic'))
      return false
    }

    try {
      const alreadyRendering = isRenderingFinal.value
      await waitForFinalPreview(signal)
      if (!canNavigate()) return
      let target = await findRenderedDiagnostic(diagnostic, signal)
      if (!canNavigate()) return
      if (!target && !alreadyRendering && canRenderCurrentScore.value && !store.isBusy) {
        if (!(await generateFinalPreview())) return
        if (!canNavigate()) return
        target = await findRenderedDiagnostic(diagnostic, signal)
      }
      if (!canNavigate()) return
      if (target && finalSvgFileIds.value[target.pageIndex] === target.fileId) {
        finalRenderPageIndex.value = target.pageIndex
        await nextTick()
        if (canNavigate() && await svgPreviewRef.value?.highlightDiagnosticMeasure(
          target.fileId, target.box, diagnostic.severity ?? 'error', signal,
        )) return
      }
      if (stillCurrent() && !hasPendingMeasureEdit()) message.info(t('convert.editor.diagnosticMeasureUnavailable'))
    } finally {
      if (diagnosticLocateController === controller) diagnosticLocateController = null
    }
  }

  function waitForFinalPreview(signal: AbortSignal): Promise<void> {
    if (!isRenderingFinal.value || signal.aborted) return Promise.resolve()
    return new Promise((resolve) => {
      const done = () => {
        stop()
        signal.removeEventListener('abort', done)
        resolve()
      }
      const stop = watch(isRenderingFinal, rendering => { if (!rendering) done() })
      signal.addEventListener('abort', done, { once: true })
    })
  }

  async function findRenderedDiagnostic(diagnostic: SyntaxDiagnostic, signal: AbortSignal) {
    if (!canDisplayFinalRender.value || (!hasFreshRenderCache() && !activeMeasureJournal.value)) return null
    const ids = finalSvgFileIds.value
    const baseline = activeMeasureJournal.value
    const current = finalRenderPageIndex.value
    const pageIndexes = ids.map((_, index) => index).filter(index => index !== current)
    const source = diagnosticMeasureSource(jianpuText.value, store.currentBatchPages.length)
    const range = { measure: diagnostic.measure, start: source.offset(diagnostic.start), end: source.offset(diagnostic.end) }
    async function findOnPage(pageIndex: number) {
      const fileId = ids[pageIndex]
      if (!fileId || missingRenderIds.value.has(fileId) || signal.aborted) return null
      const boxes = await readMeasureIndex(fileId, signal)
      if (signal.aborted || ids !== finalSvgFileIds.value) return null
      const box = diagnosticMeasure(range, boxes.map(box => rebaseMeasureBox(box, baseline?.changes ?? [])), source.range)
      return box ? { box, fileId, pageIndex } : null
    }
    const onCurrent = await findOnPage(current)
    if (onCurrent) return onCurrent
    for (let index = 0; index < pageIndexes.length && !signal.aborted; index += 4) {
      const matches = await Promise.all(pageIndexes.slice(index, index + 4).map(findOnPage))
      const target = matches.find(result => result !== null)
      if (target) return target
    }
    return null
  }

  async function handleOriginalSourceClick(sourceId: string): Promise<void> {
    if (jianpuToOriginalNavigationDepth > 0) return
    if (isViewingFinal.value && svgPreviewRef.value?.hasPendingMeasureEdit() && !(await flushPendingEdits())) return
    selectedSourceId.value = sourceId
    selectedGlyphId.value = ''
    if (editMode.value) return
    const candidates = store.textAnchors.filter((anchor) => anchor.source_id === sourceId)
    const sections = parseJianpuPageSections(jianpuText.value)
    const localIndex = Math.max(0, currentBatchLocalIndex.value)
    const currentSection = sections.find((item) => item.pageIndex === localIndex)
      ?? sections[localIndex]
    const range = sourceAnchorRange(
      candidates,
      currentSection?.body ?? store.currentPage?.jianpuText ?? '',
    )
    if (!range) {
      message.warning(
        candidates.length
          ? t('convert.message.rangeRebuilt')
          : t('convert.message.elementNoTarget'),
      )
      return
    }

    if (!isViewingFinal.value) {
      const offset = currentSectionBodyOffset()
      if (!jianpuEditorRef.value?.selectRange(
        offset + range.start,
        offset + range.end,
      )) {
        message.warning(t('convert.message.rangeNotVisible'))
      }
      return
    }

    const scopedSourceId = `p${Math.max(0, currentBatchLocalIndex.value)}|${sourceId}`
    const svgIds = finalSvgFileIds.value
    const sourcePageId = store.currentPage?.id
    if (renderSourcePageLookup.value[scopedSourceId] === undefined) await ensureRenderNavigation()
    if (svgIds !== finalSvgFileIds.value || !isViewingFinal.value
      || sourcePageId !== store.currentPage?.id || selectedSourceId.value !== sourceId || editMode.value) return
    const targetPage = renderSourcePageLookup.value[scopedSourceId]
    if (targetPage !== undefined && targetPage !== finalRenderPageIndex.value) {
      finalRenderPageIndex.value = targetPage
      await nextTick()
    }
    const preview = svgPreviewRef.value
    const highlighted = preview
      ? await preview.highlightSource(scopedSourceId)
        || await preview.highlightSource(sourceId)
      : false
    if (!highlighted) {
      message.warning(t('convert.message.elementNotInRender'))
    }
  }

  async function handleLocateSourceFromText(sourceId: string | null): Promise<void> {
    if (!sourceId) {
      message.info(t('convert.message.sourceNoteNotMapped'))
      return
    }
    selectedSourceId.value = ''
    selectedGlyphId.value = ''
    jianpuToOriginalNavigationDepth += 1
    try {
      const located = await originalPreviewRef.value?.locateSource(sourceId)
      if (!located) message.warning(t('convert.message.sourceLocationUnavailable'))
    } finally {
      // 覆盖定位过程中排队的选择事件，避免原谱再反向定位一次简谱。
      await nextTick()
      jianpuToOriginalNavigationDepth -= 1
    }
  }

  async function handleLocateSourceFromRender(sourceId: string | null): Promise<void> {
    if (!sourceId) {
      await handleLocateSourceFromText(null)
      return
    }
    const scoped = sourceId.match(/^p(\d+)\|(.+)$/)
    if (!scoped) {
      await handleLocateSourceFromText(sourceId)
      return
    }
    const sourcePageIndex = Number(scoped[1])
    const originalSourceId = scoped[2]!
    const sourcePage = store.currentBatchPages[sourcePageIndex]
    if (!sourcePage) {
      message.warning(t('convert.message.sourceLocationUnavailable'))
      return
    }
    if (sourcePageIndex !== currentBatchLocalIndex.value) {
      // The source page changes, but the editor is still showing the clicked note.
      preserveEditorForSourcePageId = sourcePage.id
      try {
        store.selectPageById(sourcePage.id)
        await nextTick()
      } finally {
        if (preserveEditorForSourcePageId === sourcePage.id) {
          preserveEditorForSourcePageId = null
        }
      }
    }
    await handleLocateSourceFromText(originalSourceId)
  }

  function currentSectionBodyOffset(): number {
    const sections = parseJianpuPageSections(jianpuText.value)
    const localIndex = Math.max(0, currentBatchLocalIndex.value)
    const section = sections.find((item) => item.pageIndex === localIndex) ?? sections[localIndex]
    if (!section?.markerLine) return 0
    const markerOffset = jianpuText.value.indexOf(section.markerLine)
    if (markerOffset < 0) return 0
    const bodyStart = markerOffset + section.markerLine.length
    return jianpuText.value[bodyStart] === '\n' ? bodyStart + 1 : bodyStart
  }

  function currentPageJianpuText(text = jianpuText.value): string {
    const sections = parseJianpuPageSections(text)
    const localIndex = Math.max(0, currentBatchLocalIndex.value)
    const section = sections.find((item) => item.pageIndex === localIndex) ?? sections[localIndex]
    return section?.body ?? store.currentPage?.jianpuText ?? text
  }
  function syncCurrentPageSvgPreview(): void {
    // 保存批次渲染会刷新当前页状态。已有批次 SVG 时，当前页 SVG 只作为备用来源。
    if (isViewingFinal.value || store.currentBatchRenderPageFileIds.length) return
    setFinalSvgFileIds(currentPageSvgIds())
  }

  watch(() => store.svgFileIds, syncCurrentPageSvgPreview)
  watch(() => store.currentBatchRenderPageFileIds, (ids) => {
    if (ids.length) setFinalSvgFileIds(ids)
  })
  watch(() => store.currentPageIndex, () => {
    currentNoteIndex.value = -1
    errorLine.value = -1
    syncCurrentPageSvgPreview()
    if (!isViewingFinal.value && store.currentPage?.id !== preserveEditorForSourcePageId) {
      flashCurrentPageSection('convert.log.sourceSwitchPage')
    }
  })
  watch(finalRenderPageIndex, (index) => {
    if (isViewingFinal.value && store.currentBatchId) {
      saveRenderPageIndex(store.currentBatchId, index)
    }
  })
  watch([renderPlaybackPosition, renderPlaybackRanges, isViewingFinal], () => {
    if (!isViewingFinal.value || svgPreviewRef.value?.hasPendingMeasureEdit()
      || diagnosticLocateController || svgPreviewRef.value?.hasDiagnosticMeasureHighlight()) return
    const target = playbackPage(renderPlaybackRanges.value, renderPlaybackPosition.value)
    if (target !== null && target !== finalRenderPageIndex.value) {
      finalRenderPageIndex.value = target
    }
  })

  watch([finalSvgFileIds, isViewingFinal, () => store.currentBatchId, () => store.currentBatchRenderOutputStale], () => {
    navigationController?.abort()
    navigationController = null
    renderLookupReady = undefined
    renderPlaybackRanges.value = []
    renderSourcePageLookup.value = {}
    if (playbackPosition.value.tick >= 0) void ensureRenderNavigation()
  }, { flush: 'sync' })

  async function readPageNavigation(ids: string[], signal: AbortSignal): Promise<(PageNavigation | null)[] | null> {
    const pages = ids.map((): PageNavigation | null => null)
    for (let start = 0; start < ids.length; start += 32) {
      const { data, error } = await renderApi.pageNavigation(ids.slice(start, start + 32), signal)
      if (signal.aborted || error || !data) return null
      data.forEach((page, offset) => {
        const index = start + offset
        if (page.svg_file_id === ids[index]) pages[index] = page
      })
    }
    return pages
  }

  function ensureRenderNavigation(): Promise<boolean> {
    if (renderLookupReady) return renderLookupReady
    const ids = finalSvgFileIds.value
    if (!ids.length || !isViewingFinal.value || (store.currentBatchRenderOutputStale && !measureJournal.value)) {
      return Promise.resolve(false)
    }
    const controller = new AbortController()
    navigationController = controller
    const task = (async () => {
      const pages = await readPageNavigation(ids, controller.signal)
      if (!pages || controller.signal.aborted || ids !== finalSvgFileIds.value) return false
      const lookup: Record<string, number> = Object.create(null)
      pages.forEach((page, index) => {
        for (const id of page?.source_ids ?? []) lookup[id] = index
      })
      renderPlaybackRanges.value = pages.map(page => page?.playback ?? null)
      renderSourcePageLookup.value = lookup
      return true
    })().catch(() => false)
    renderLookupReady = task
    void task.then((ready) => {
      if (!ready && renderLookupReady === task) renderLookupReady = undefined
    })
    return task
  }

  // The first playback position can come from starting audio or seeking while paused.
  watch(() => playbackPosition.value.tick >= 0, (hasPosition) => {
    if (hasPosition) void ensureRenderNavigation()
  })

  watch([isViewingFinal, finalSvgFileIds], async ([viewing, ids], _, onCleanup) => {
    missingRenderIds.value = new Set()
    if (!viewing || !ids.length) return
    let cancelled = false
    onCleanup(() => { cancelled = true })
    const { data: exists } = await filesApi.existsMany(ids)
    if (!cancelled && exists) missingRenderIds.value = new Set(ids.filter((id) => exists[id] === false))
  })

  const canReadMeasureIndex = computed(() => !store.currentBatchRenderOutputStale || !!measureJournal.value)
  async function readMeasureIndex(fileId: string, signal: AbortSignal): Promise<MeasureEditBox[]> {
    const cached = cachedMeasureIndexes.get(fileId)
    if (cached) return cached
    const result = await renderApi.measureEditIndex({ svg_file_id: fileId }, signal)
    if (signal.aborted) return []
    const boxes = (result.data?.boxes ?? []).filter((box) => box.source_start != null && box.source_end != null)
    if (boxes.length && finalSvgFileIds.value.includes(fileId)) cachedMeasureIndexes.set(fileId, boxes)
    return boxes
  }

  watch([isViewingFinal, finalSvgFileId, visibleRenderMissing, canReadMeasureIndex], async ([viewing, fileId, missing, canRead], _, onCleanup) => {
    measureIndexUnavailable.value = false
    if (!viewing || !fileId || missing || !canRead) {
      measureIndex.value = { fileId, boxes: [] }
      return
    }
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    const boxes = await readMeasureIndex(fileId, controller.signal)
    if (controller.signal.aborted || fileId !== finalSvgFileId.value) return
    measureIndex.value = { fileId, boxes }
    measureIndexUnavailable.value = !boxes.length
  })
  onUnmounted(() => {
    navigationController?.abort()
    diagnosticLocateController?.abort()
  })

  return {
    originalPreviewRef, clickableSourceIds, mappedSourceIds,
    editorSourceAnchors, selectSyntaxDiagnostic,
    handleOriginalSourceClick, handleLocateSourceFromRender, currentPageJianpuText,
    readPageNavigation,
  }
}
