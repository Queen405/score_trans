import { computed, ref, shallowRef, watch, nextTick } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { cloneJianpuLayoutConfig, publicationKey, type JianpuLayoutConfig } from '../utils/jianpuLayout'
import { type PageNavigation } from '../api/render'
import { sameRenderFiles } from '../utils/measureEdits'
import type { RenderPageOcrText } from '../models/types'
import PublicationPreview from '../components/PublicationPreview.vue'
import { useBatchLayoutPreview } from './useBatchLayoutPreview'
import { isRenderAborted } from '../utils/renderAbort'
import { type LayoutPagePreview } from '../utils/layoutPreview'
import { renderResponsePageIds, renderResponsePageOcrTexts } from '../utils/batchRender'
import type { WorkspacePersistence } from './persistence/coordinator'
import { previewWarning } from '../utils/recognitionResults'
import { useMessage } from 'naive-ui'
import { t } from '../i18n'
import type { Ref } from 'vue'
import type { usePublicationState } from './usePublicationState'
import type { useMeasureJournal } from './useMeasureJournal'

interface LayoutEditorOptions {
  publication: ReturnType<typeof usePublicationState>
  journal: ReturnType<typeof useMeasureJournal>
  canRenderCurrentScore: Readonly<Ref<boolean>>
  svgPreviewRef: Readonly<Ref<InstanceType<typeof PublicationPreview> | null>>
  jianpuText: Ref<string>
  flushPendingEdits: (mode?: 'save' | 'preview' | 'persist') => Promise<boolean>
  workspacePersistence: WorkspacePersistence
  editMode: Ref<boolean>
  hasFreshRenderCache: () => boolean
  playbackPosition: Readonly<Ref<{tick: number}>>
  readPageNavigation: (ids: string[], signal: AbortSignal) => Promise<(PageNavigation | null)[] | null>
}

function layoutBaseline(store: ReturnType<typeof useWorkspaceStore>, fresh: boolean) {
  const fileIds = [...store.currentBatchRenderPageFileIds]
  // 只有识别预览失败且从未生成版面的批次可直接调整，已有版面仍须通过版本检查。
  if (!fresh && (fileIds.length || !store.currentBatchPages.some(page => previewWarning(page.errorMessage)))) return null
  return { fileIds, ocrTexts: store.currentBatchRenderPageOcrTextEntries() }
}

/** 排版草稿独立于已确认的页面。提交时按可见小节定位，取消不改变原版面。 */
export function useLayoutEditor({
  publication, journal, canRenderCurrentScore, svgPreviewRef, jianpuText,
  flushPendingEdits, workspacePersistence, editMode, hasFreshRenderCache,
  playbackPosition, readPageNavigation,
}: LayoutEditorOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const message = useMessage()
  const { initialMeasureNumber, layoutEditorOpen, buildCurrentBatchRenderRequest, isRenderingFinal, visibleRenderMissing, currentLayoutConfig, finalRenderPageIndex, setFinalSvgFileIds, isViewingFinal, finalSvgFileId } = publication
  const { currentRenderMeasureBoxes, sameMeasure } = journal

  const layoutDraft = ref<JianpuLayoutConfig | null>(null)
  const layoutDraftMode = ref<'override' | 'global'>('override')
  const layoutPreviewRequired = ref(false)
  const layoutApplying = ref(false)
  const layoutPreview = useBatchLayoutPreview()
  const {
    response: layoutPreviewResponse,
    successfulRequest: layoutPreviewSuccessfulRequest,
    error: layoutPreviewError,
    loading: layoutPreviewLoading,
  } = layoutPreview
  const layoutPreviewPageIndex = ref(0)
  const layoutEditorBaseline = shallowRef<{ fileIds: string[]; ocrTexts: RenderPageOcrText[] } | null>(null)
  const layoutPreviewFileIds = computed(() => {
    const preview = layoutPreviewResponse.value
    return preview
      ? renderResponsePageIds(preview.pages)
      : (layoutEditorBaseline.value?.fileIds ?? [])
  })
  const layoutPreviewOcrTexts = computed(() => {
    const preview = layoutPreviewResponse.value
    return preview
      ? renderResponsePageOcrTexts(preview.pages)
      : (layoutEditorBaseline.value?.ocrTexts ?? [])
  })
  const layoutPageFrame = ref<{ ids: string[]; pages: (LayoutPagePreview | null)[] }>({
    ids: [],
    pages: [],
  })
  const previousLayoutPages = ref<(LayoutPagePreview | null)[]>([])
  const visibleLayoutPages = computed(() => {
    const frame = layoutPageFrame.value
    return sameRenderFiles(frame.ids, layoutPreviewFileIds.value) ? frame.pages : []
  })
  const layoutEditorSessionId = ref<string | null>(null)
  let layoutEditorSessionCounter = 0
  const layoutDraftKey = computed(() => layoutDraft.value
    ? publicationKey(layoutDraft.value, settings, initialMeasureNumber.value)
    : '')
  const layoutPreviewSuccessfulKey = computed(() => layoutPreviewSuccessfulRequest.value
    ? publicationKey(layoutPreviewSuccessfulRequest.value as JianpuLayoutConfig, {
      targetKey: layoutPreviewSuccessfulRequest.value.target_key!,
      accidentalMode: layoutPreviewSuccessfulRequest.value.accidental_mode!,
      measureNumberMode: layoutPreviewSuccessfulRequest.value.measure_number_mode!,
    }, layoutPreviewSuccessfulRequest.value.initial_measure_number!)
    : '')
  const canApplyLayout = computed(() => {
    if (!layoutEditorOpen.value || !layoutDraft.value || layoutApplying.value) return false
    if (!layoutPreviewRequired.value) return true
    return !layoutPreviewLoading.value
      && !!layoutPreviewResponse.value?.pages.length
      && layoutPreviewSuccessfulKey.value === layoutDraftKey.value
  })

  function closeLayoutEditor(): void {
    layoutPreview.invalidate()
    layoutPreview.clear()
    layoutEditorOpen.value = false
    layoutDraft.value = null
    layoutPreviewRequired.value = false
    layoutEditorSessionId.value = null
    layoutEditorBaseline.value = null
    layoutPageFrame.value = { ids: [], pages: [] }
    previousLayoutPages.value = []
  }

  function cancelLayoutEditor(): void {
    if (!layoutApplying.value) closeLayoutEditor()
  }

  function handleLayoutDraftUpdate(value: JianpuLayoutConfig): void {
    if (!layoutEditorOpen.value) return
    layoutDraftMode.value = 'override'
    layoutDraft.value = cloneJianpuLayoutConfig(value)
    layoutPreviewRequired.value = true
    layoutPreview.update({
      sessionId: layoutEditorSessionId.value,
      enabled: true,
      request: buildCurrentBatchRenderRequest(value),
    })
  }

  function restoreGlobalLayout(): void {
    if (!layoutEditorOpen.value) return
    const value = cloneJianpuLayoutConfig(settings.jianpuLayoutRequest)
    layoutDraft.value = value
    layoutDraftMode.value = 'global'
    layoutPreviewRequired.value = true
    layoutPreview.update({
      sessionId: layoutEditorSessionId.value,
      enabled: true,
      request: buildCurrentBatchRenderRequest(value),
    })
  }

  async function openLayoutEditor(): Promise<void> {
    const batchId = store.currentBatchId
    if (
      layoutEditorOpen.value
      || layoutApplying.value
      || !batchId
      || !canRenderCurrentScore.value
      || store.isBusy
      || store.backgroundTaskCount > 0
      || editMode.value
    ) return
    isRenderingFinal.value = true
    try {
      if (!(await flushPendingEdits('preview')) || store.currentBatchId !== batchId) return
      const baseline = layoutBaseline(store, hasFreshRenderCache() && !visibleRenderMissing.value)
      if (!baseline) {
        message.warning(t('convert.editor.rebuildBeforeLayout'))
        return
      }
      layoutEditorBaseline.value = baseline
      layoutPreviewPageIndex.value = 0
      layoutDraft.value = cloneJianpuLayoutConfig(currentLayoutConfig.value)
      layoutDraftMode.value = 'override'
      layoutPreviewRequired.value = !baseline.fileIds.length
      layoutEditorSessionId.value = `${batchId}:${++layoutEditorSessionCounter}`
      layoutEditorOpen.value = true
    } catch (error: unknown) {
      if (!isRenderAborted(error)) {
        const detail = error instanceof Error ? error.message : String(error)
        message.error(t('convert.layout.openFailed', { msg: detail }))
      }
    } finally {
      isRenderingFinal.value = false
    }
  }

  async function applyLayoutEditor(): Promise<void> {
    if (!canApplyLayout.value || !layoutDraft.value || !layoutEditorBaseline.value) return
    const batchId = store.currentBatchId
    if (!batchId) return
    const sessionId = layoutEditorSessionId.value
    const baseline = layoutEditorBaseline.value
    const sourceText = jianpuText.value
    const anchor = svgPreviewRef.value?.firstVisibleMeasure() ?? currentRenderMeasureBoxes.value[0]
    const previousPageIndex = finalRenderPageIndex.value
    layoutApplying.value = true
    const mode = layoutDraftMode.value
    const override = mode === 'global'
      ? null
      : cloneJianpuLayoutConfig(layoutDraft.value)
    try {
      const preview = layoutPreviewRequired.value ? layoutPreviewResponse.value : null
      if (layoutPreviewRequired.value && !preview) return
      const ids = preview
        ? renderResponsePageIds(preview.pages)
        : [...baseline.fileIds]
      const ocrTexts = preview
        ? renderResponsePageOcrTexts(preview.pages)
        : baseline.ocrTexts.map((item) => ({ ...item }))
      const layoutKey = layoutDraftKey.value
      const saved = await workspacePersistence.saveRenderState(store, batchId, {
        renderPageFileIds: ids,
        renderPageOcrTexts: ocrTexts,
        renderOutputStale: false,
        renderLayoutKey: layoutKey,
        renderLayoutOverride: override,
      })
      if (batchId !== store.currentBatchId || sessionId !== layoutEditorSessionId.value
        || sourceText !== jianpuText.value) return
      if (!saved) {
        store.setBatchLayoutOverride(override, batchId, true)
        store.setBatchRenderPageFileIds(ids, batchId, layoutKey)
        store.setBatchRenderPageOcrTexts(ocrTexts, false, batchId)
        store.markBatchRenderPageOcrClean(batchId)
      }
      const anchorPage = anchor && preview?.pages.findIndex(page =>
        page.measure_boxes?.some(box => sameMeasure(box, anchor)),
      )
      finalRenderPageIndex.value = anchorPage != null && anchorPage >= 0
        ? anchorPage
        : previousPageIndex
      setFinalSvgFileIds(ids)
      isViewingFinal.value = true
      closeLayoutEditor()
      if (anchor && anchorPage != null && anchorPage >= 0 && playbackPosition.value.tick < 0) {
        await nextTick()
        if (batchId === store.currentBatchId && finalSvgFileId.value === ids[anchorPage]) {
          void svgPreviewRef.value?.revealMeasure(ids[anchorPage]!, anchor)
        }
      }
      message.success(t(mode === 'global' ? 'convert.layout.globalRestored' : 'convert.layout.applied'))
    } catch (error: unknown) {
      const detail = error instanceof Error ? error.message : String(error)
      layoutPreviewError.value = t('convert.layout.applyFailed', { msg: detail })
      message.error(layoutPreviewError.value)
    } finally {
      layoutApplying.value = false
    }
  }

  watch([layoutEditorSessionId, layoutPreviewFileIds], async ([sessionId, ids], _, onCleanup) => {
    if (!sessionId || !ids.length) return
    layoutPreviewPageIndex.value = Math.min(layoutPreviewPageIndex.value, ids.length - 1)
    if (sameRenderFiles(layoutPageFrame.value.ids, ids)) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    const pages = await readPageNavigation(ids, controller.signal).catch(() => null)
    if (!pages || controller.signal.aborted) return
    previousLayoutPages.value = layoutPageFrame.value.pages
    layoutPageFrame.value = {
      ids,
      pages: pages.map((page) => {
        const layout = page?.layout
        return layout ? {
          drawing: layout.drawing,
          footerY: layout.footer_y,
          features: layout.features,
          headerGap: layout.header_gap ? {
            headerBottomY: layout.header_gap.header_bottom_y,
            firstSystemTopY: layout.header_gap.first_system_top_y,
          } : undefined,
        } : null
      }),
    }
  })

  return {
    layoutDraft, layoutDraftMode, layoutPreviewRequired, layoutApplying, layoutPreview,
    layoutPreviewError, layoutPreviewLoading, layoutPreviewPageIndex,
    layoutPreviewFileIds, layoutPreviewOcrTexts, previousLayoutPages, visibleLayoutPages,
    layoutDraftKey, layoutPreviewSuccessfulKey, canApplyLayout, closeLayoutEditor,
    cancelLayoutEditor, handleLayoutDraftUpdate, restoreGlobalLayout, openLayoutEditor,
    applyLayoutEditor,
  }
}
