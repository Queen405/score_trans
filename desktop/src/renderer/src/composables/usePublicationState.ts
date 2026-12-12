import { computed, ref } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { publicationKey, resolveJianpuLayoutConfig, type JianpuLayoutConfig } from '../utils/jianpuLayout'
import type { BatchRenderRequest } from '../models/types'
import type { TaskPage } from '../models/workspace'
import { buildBatchRenderRequests, renderPageOcrTextsForRequest } from '../utils/batchRender'
import { t } from '../i18n'
import type { Ref } from 'vue'

interface PublicationStateOptions {
  jianpuText: Ref<string>
}


/** 从当前批次派生排版输入和渲染页身份。源页索引与排版后的页码分别维护。 */
export function usePublicationState({ jianpuText }: PublicationStateOptions) {
  const settings = useSettingsStore()
  const store = useWorkspaceStore()

  const currentLayoutConfig = computed(() => resolveJianpuLayoutConfig(
    settings.jianpuLayoutRequest,
    store.currentBatchLayoutOverride,
  ))
  const initialMeasureNumber = ref(1)
  const currentLayoutKey = computed(() => publicationKey(currentLayoutConfig.value, settings, initialMeasureNumber.value))
  const layoutEditorOpen = ref(false)
  const finalRenderPageOcrText = computed(() => store.currentBatchRenderPageOcrText(finalRenderPageIndex.value))
  const isViewingFinal = ref(false)
  const isRenderingFinal = ref(false)
  const finalSvgFileIds = ref<string[]>(store.currentBatchRenderPageFileIds.length
    ? [...store.currentBatchRenderPageFileIds]
    : currentPageSvgIds())
  const finalRenderPageIndex = ref(0)
  const finalSvgFileId = computed(() => finalSvgFileIds.value[finalRenderPageIndex.value] ?? '')
  const ocrEditedRenderIds = ref<readonly string[] | null>(null)
  const previousEngineRender = ref<{ batchId: string | null; text: string } | null>(null)

  // The render page file id changes on every re-render, so key the zoom/pan
  // state on the batch and page instead. Without this an edit commit resets the
  // view, because the saved state was looked up under the new file id.
  const finalRenderViewStateKey = computed(
    () => `final-render:${store.currentBatchId}:${finalRenderPageIndex.value}`,
  )
  const missingRenderIds = ref(new Set<string>())
  const visibleRenderMissing = computed(() => missingRenderIds.value.has(finalSvgFileId.value))

  function currentExportPage(): TaskPage {
    const page = store.currentPage
    return {
      ...(page ?? {
        id: 'current',
        historyPageId: store.historyPageId,
        historyBatchId: null,
        inputFileName: store.inputFileName,
        inputFileId: store.inputFileId,
        originalFileName: store.originalFileName,
        originalFileId: store.originalFileId,
        musicxmlFileId: store.musicxmlFileId,
        musicxmlText: store.currentPage?.musicxmlText ?? '',
        jianpuText: store.currentBatchJianpuText || store.jianpuText,
        ocrText: store.ocrText,
        jianpuDirty: store.jianpuDirty,
        svgFileId: store.svgFileId,
        svgFileIds: store.svgFileIds,
        sourceMapFileId: '',
        textAnchors: [],
        textAttachments: [],
        textHash: '',
        status: 'completed',
        errorMessage: '',
      }),
      jianpuText: jianpuText.value,
      ocrText: store.ocrText,
      svgFileId: finalSvgFileId.value || store.svgFileId,
      svgFileIds: finalSvgFileIds.value.length ? finalSvgFileIds.value : store.svgFileIds,
    } as TaskPage
  }

  function batchRenderSourcePages(): TaskPage[] {
    if (!store.currentBatchPages.length) return [currentExportPage()]
    return store.currentBatchPages.map((page) =>
      page.id === store.currentPage?.id ? currentExportPage() : page,
    )
  }

  function buildCurrentBatchRenderRequest(
    layoutConfig: JianpuLayoutConfig,
    sourcePages = batchRenderSourcePages(),
    text = jianpuText.value,
  ): BatchRenderRequest {
    return {
      pages: buildBatchRenderRequests(sourcePages, {
        jianpuText: text,
        fallbackTitle: t('convert.exportTitle'),
      }),
      render_page_ocr_texts: currentRenderPageOcrTextsForRequest(),
      target_key: settings.targetKey,
      accidental_mode: settings.accidentalMode,
      measure_number_mode: settings.measureNumberMode,
      initial_measure_number: Math.max(1, Math.trunc(initialMeasureNumber.value || 1)),
      ...layoutConfig,
    }
  }

  function currentRenderPageOcrTextsForRequest() {
    return renderPageOcrTextsForRequest(
      store.currentBatchRenderPageOcrTextEntries(),
      store.currentBatchRenderOutputStale,
    )
  }

  function currentPageSvgIds(): string[] {
    return store.svgFileIds.length ? store.svgFileIds : (store.svgFileId ? [store.svgFileId] : [])
  }

  function currentHistoryBatchId(): number | null {
    return store.currentBatchPages.find((page) => page.historyBatchId)?.historyBatchId ?? null
  }

  function setFinalSvgFileIds(ids: string[]): void {
    if (ids.length !== finalSvgFileIds.value.length || ids.some((id, index) => id !== finalSvgFileIds.value[index])) {
      finalSvgFileIds.value = [...ids]
    }
    finalRenderPageIndex.value = Math.max(
      0,
      Math.min(finalRenderPageIndex.value, finalSvgFileIds.value.length - 1),
    )

  }

  return {
    currentLayoutConfig, initialMeasureNumber, currentLayoutKey, layoutEditorOpen,
    finalRenderPageOcrText, isViewingFinal, isRenderingFinal, finalSvgFileIds,
    finalRenderPageIndex, finalSvgFileId, ocrEditedRenderIds, previousEngineRender,
    finalRenderViewStateKey, missingRenderIds, visibleRenderMissing,
    buildCurrentBatchRenderRequest, currentPageSvgIds, currentHistoryBatchId,
    setFinalSvgFileIds,
  }
}
