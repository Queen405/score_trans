<template>
  <div class="workspace">
    <HistoryDrawer id="workspace-history" :browser="historyBrowser" />

    <div
      class="ws-main"
      :style="{ '--workspace-left-width': `${workspaceLeftRatio}%` }"
    >
      <WorkspaceToolbar
        :reviewing="reviewingMeasures"
        :publication="publication"
        :exporting="exporting"
        :snapshots="snapshots"
        :history-open="historyBrowser.historyOpen.value"
        :can-start-new-jianpu="canStartNewJianpu"
        :is-manual-jianpu="isManualJianpu"
        :current-batch-local-index="currentBatchLocalIndex"
        :recognition-stage-text="recognitionStageText"
        :can-render-current-score="canRenderCurrentScore"
        :edit-mode="editMode"
        @history="historyBrowser.toggleHistory"
        @new-jianpu="handleNewJianpu"
        @render-page="selectFinalRenderPage"
        @layout="layoutEditorOpen ? cancelLayoutEditor() : openLayoutEditor()"
        @reset="resetAll"
      />

      <div
        class="ws-layout"
        :class="{ 'ws-layout-resizing': workspaceResize }"
      >
        <WorkspaceOriginalPane
          ref="originalPreviewRef"
          :correction="correction"
          :recognizing-current-page="recognizingCurrentPage"
          :current-live-overlay="currentLiveOverlay"
          :clickable-source-ids="clickableSourceIds"
          :mapped-source-ids="mappedSourceIds"
          :selected-source-id="selectedSourceId"
          :review="review"
          @select-source="handleOriginalSourceClick"
          :review-locked="reviewLocked || store.isBusy || layoutEditorOpen || editorTransposing || isRenderingFinal"
        />

        <WorkspaceDivider :panes="panes" />

        <div class="ws-panel ws-right">
          <div class="ws-panel-head">
            <div class="panel-head-label">
              <span>{{ isViewingFinal ? t('convert.panel.finalRender') : t('convert.panel.jianpuEdit') }}</span>
              <span
                v-if="store.currentBatchLayoutOverride"
                class="custom-layout-badge"
              >
                {{ t('convert.layout.customBadge') }}
              </span>
            </div>
            <div class="panel-head-actions">
              <n-button
                v-if="hasUntranscribedPages"
                size="tiny"
                type="warning"
                secondary
                :disabled="reviewLocked || store.isBusy || store.backgroundTaskCount > 0"
                @click="emit('retry-transcription')"
              >
                {{ t('recognize.transcription.retry') }}
              </n-button>
              <div
                v-if="!hasUntranscribedPages && store.currentBatchJianpuPendingPageIds.length"
                class="pending-recognition-actions"
              >
                <n-button
                  size="tiny"
                  type="warning"
                  quaternary
                  class="panel-head-command"
                  :disabled="reviewLocked || store.isBusy || layoutEditorOpen"
                  @click="mergePendingRecognitionResults"
                >
                  <template #icon>
                    <n-icon size="13">
                      <RefreshOutline />
                    </n-icon>
                  </template>
                  {{ t('convert.editor.mergeRecognition') }}
                </n-button>
                <n-button
                  size="tiny"
                  quaternary
                  class="pending-recognition-dismiss"
                  :disabled="reviewLocked || store.isBusy || layoutEditorOpen"
                  :title="t('convert.editor.rejectRecognition')"
                  :aria-label="t('convert.editor.rejectRecognition')"
                  @click="rejectPendingRecognitionResults"
                >
                  <template #icon>
                    <n-icon size="14">
                      <CloseOutline />
                    </n-icon>
                  </template>
                </n-button>
              </div>
              <n-button
                v-if="isViewingFinal && !layoutEditorOpen"
                size="tiny"
                quaternary
                class="panel-head-command"
                :class="{ 'panel-action-pending': showRenderPending }"
                :title="showRenderPending ? t(measureIndexUnavailable ? 'convert.editor.editIndexUnavailable' : 'convert.editor.renderPending') : undefined"
                :loading="isRenderingFinal"
                :disabled="reviewingMeasures || store.isBusy || isRenderingFinal || !canRenderCurrentScore || !requiresFinalRender"
                @click="rebuildFinalPreview"
              >
                {{ t('convert.editor.rebuildRender') }}
              </n-button>
              <n-button
                size="tiny"
                quaternary
                class="panel-head-command"
                :class="{ 'panel-action-pending': store.currentBatchHasUnsavedChanges }"
                :title="store.currentBatchHasUnsavedChanges ? t('convert.panel.unsavedHint') : undefined"
                :loading="store.isBusy"
                :disabled="store.isBusy || !canSaveCurrentPage || layoutEditorOpen"
                @click="saveJianpu"
              >
                {{ t('common.action.save') }}
              </n-button>
              <div
                class="editor-mode-switch"
                role="group"
                :aria-label="t('convert.panel.jianpuEdit')"
              >
                <button
                  type="button"
                  class="editor-mode-button"
                  :class="{ active: isViewingFinal }"
                  :aria-pressed="isViewingFinal"
                  :title="t('convert.editor.renderModeTitle')"
                  :disabled="reviewingMeasures"
                  @click="showRenderView"
                >
                  {{ t('convert.editor.renderMode') }}
                </button>
                <button
                  type="button"
                  class="editor-mode-button"
                  :class="{ active: !isViewingFinal }"
                  :aria-pressed="!isViewingFinal"
                  :title="t('convert.editor.sourceModeTitle')"
                  @click="showSourceView"
                >
                  {{ t('convert.editor.sourceMode') }}
                </button>
              </div>
            </div>
          </div>
          <div class="ws-panel-body">
            <publication-preview
              v-if="isViewingFinal && finalSvgFileId && !visibleRenderMissing && canDisplayFinalRender"
              ref="svgPreviewRef"
              :svg-file-id="finalSvgFileId"
              :view-state-key="finalRenderViewStateKey"
              recenter-on-resize
              :ocr-text="finalRenderPageOcrText"
              :current-note-index="currentNoteIndex"
              :playback-group-index="currentPlaybackGroupIndex"
              :playback-position="renderPlaybackPosition"
              :editable-ocr="!layoutEditorOpen"
              :measure-boxes="currentRenderMeasureBoxes"
              :measure-page-texts="measurePageTexts"
              :accepted-measure-edits="visibleMeasureEdits"
              :editable-measures="!layoutEditorOpen && !store.isBusy"
              :preview-measure="previewMeasureEdit"
              @update:ocr-text="handleOcrTextUpdate"
              @update:text-attachment="handleTextAttachmentUpdate"
              @locate-source="handleLocateSourceFromRender"
              @commit-measure="handleMeasureCommit"
            />
            <div
              v-else-if="isViewingFinal && (isRenderingFinal)"
              class="empty-hint"
            >
              <n-spin size="small" />
              <span>{{ t('convert.panel.rendering') }}</span>
            </div>
            <div
              v-else-if="isViewingFinal"
              class="empty-hint"
            >
              <n-icon
                size="32"
                :depth="3"
              >
                <ImageOutline />
              </n-icon>
              <span>{{ t('convert.panel.noRender') }}</span>
              <n-button
                size="small"
                @click="showRenderView"
              >
                {{ t('convert.editor.renderMode') }}
              </n-button>
            </div>
            <div
              v-show="!isViewingFinal"
              class="jianpu-live-layout"
              :style="liveRenderEnabled ? { gridTemplateRows: `${liveEditorRatio}% 10px minmax(0, 1fr)` } : { gridTemplateRows: '1fr' }"
            >
              <div class="jianpu-live-editor">
                <jianpu-editor
                  ref="jianpuEditorRef"
                  v-model="jianpuText"
                  :read-only="reviewLocked || !store.currentBatchId"
                  :playback-highlight="playbackHighlight"
                  :current-note-index="currentNoteIndex"
                  :initial-measure-number="initialMeasureNumber"
                  :syntax-highlight="settings.jianpuSyntaxHighlight"
                  :syntax-diagnostics="syntaxStore.visibleDiagnostics"
                  :active-diagnostic-id="syntaxStore.activeId"
                  :error-line="errorLine"
                  :flash-line="flashLine"
                  :scroll-persistence-key="store.currentBatchId"
                  :source-anchors="editorSourceAnchors"
                  @update:initial-measure-number="initialMeasureNumber = $event"
                  @rekey-applied="handleRekeyApplied"
                  @cursor-change="liveCursorOffset = $event"
                  @locate-source="handleLocateSourceFromRender"
                >
                  <template v-if="reviewLocked" #review="editorProps">
                    <MeasureReviewDiff
                      v-bind="editorProps"
                      :targets="review.targets.value"
                      :edit="review.edit"
                      @cursor="liveCursorOffset = $event"
                      :entries="review.entries.value"
                      :text="jianpuText"
                      @decide="review.resolve"
                      @dismiss="review.resolve()"
                    />
                  </template>
                  <template #toolbar-actions>
                    <EditorCommands
                      :live-render-enabled="liveRenderEnabled"
                      :layout-editor-open="layoutEditorOpen"
                      :can-transpose="!reviewLocked && !!store.currentBatchId && hasJianpuText && !editorTransposing"
                      @toggle-live="toggleLiveRender"
                      @transpose="transposeOctaveShift"
                    />
                  </template>
                </jianpu-editor>
              </div>
              <template v-if="liveRenderEnabled">
                <div
                  class="jianpu-live-divider"
                  :title="t('convert.editor.resizeTitle')"
                  @mousedown="startLiveResize"
                />
                <LiveJianpuPreview
                  :svg="livePreviewSvg"
                  :loading="livePreviewLoading"
                  :error="livePreviewError"
                  :warnings="livePreviewWarnings"
                />
              </template>
            </div>
          </div>
        </div>
      </div>
      <jianpu-player
        :musicxml-file-ids="playbackMusicxmlFileIds"
        :jianpu-text="jianpuText"
        :session-key="store.currentBatchId"
        @update:playback-highlight="playbackHighlight = $event"
        @update:current-note-index="currentNoteIndex = $event"
        @update:playback-group-index="currentPlaybackGroupIndex = $event"
        @update:playback-position="playbackPosition = $event"
      />
    </div>
    <batch-jianpu-layout-editor
      v-if="layoutEditorOpen && layoutDraft"
      :model-value="layoutDraft"
      :mode="layoutDraftMode"
      :loading="layoutPreviewLoading"
      :applying="layoutApplying"
      :can-apply="canApplyLayout"
      :error="layoutPreviewError"
      :svg-file-id="layoutPreviewFileIds[layoutPreviewPageIndex] ?? ''"
      :ocr-text="layoutPreviewOcrTexts.find(item => item.page_index === layoutPreviewPageIndex)?.ocr_text ?? ''"
      :page-index="layoutPreviewPageIndex"
      :page-count="layoutPreviewFileIds.length"
      :layout-pages="visibleLayoutPages"
      :has-current-layout-preview="!layoutPreviewRequired || layoutPreviewSuccessfulKey === layoutDraftKey"
      :previous-layout-pages="previousLayoutPages"
      @update:model-value="handleLayoutDraftUpdate"
      @update:page-index="layoutPreviewPageIndex = $event"
      @cancel="cancelLayoutEditor"
      @apply="applyLayoutEditor"
      @restore-global="restoreGlobalLayout"
    />
    <DiscardConfirmation
      v-model:show="discardConfirmVisible"
      :action="discardConfirmAction"
      :action-label="discardActionLabel"
      :busy="store.isBusy"
      @settle="settleDiscardConfirmation"
      @save="saveBeforeNewJianpu"
    />
  </div>
</template>

<script setup lang="ts">
import WorkspaceToolbar from '../components/WorkspaceToolbar.vue'
import EditorCommands from '../components/EditorCommands.vue'
import HistoryDrawer from '../components/HistoryDrawer.vue'
import BatchJianpuLayoutEditor from '../components/BatchJianpuLayoutEditor.vue'
import WorkspaceOriginalPane from '../components/WorkspaceOriginalPane.vue'
import WorkspaceDivider from '../components/WorkspaceDivider.vue'
import DiscardConfirmation from '../components/DiscardConfirmation.vue'
import JianpuPlayer from '../components/JianpuPlayer.vue'
import JianpuEditor from '../components/JianpuEditor.vue'
import { computed, ref, onUnmounted, nextTick, watch } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useSyntaxDiagnosticsStore } from '../stores/syntaxDiagnostics'
import { useWorkspaceEditorState } from '../composables/useWorkspaceEditorState'
import PublicationPreview from '../components/PublicationPreview.vue'
import LiveJianpuPreview from '../components/LiveJianpuPreview.vue'
import MeasureReviewDiff from '../components/MeasureReviewDiff.vue'
import { workspacePersistence } from '../composables/workspacePersistence'
import { ImageOutline, CloseOutline, RefreshOutline } from '@vicons/ionicons5'
import { NButton, NIcon, NSpin } from 'naive-ui'
import { t } from '../i18n'
import { useWorkspacePanes } from '../composables/useWorkspacePanes'
import { useDiscardConfirmation } from '../composables/useDiscardConfirmation'
import { useScoreExport } from '../composables/useScoreExport'
import { useJianpuSnapshots } from '../composables/useJianpuSnapshots'
import { useMeasureJournal } from '../composables/useMeasureJournal'
import { useMarkerCorrection } from '../composables/useMarkerCorrection'
import { usePublicationState } from '../composables/usePublicationState'
import { useFinalRender } from '../composables/useFinalRender'
import { useLayoutEditor } from '../composables/useLayoutEditor'
import { useHistoryBrowser } from '../composables/useHistoryBrowser'
import { useRecognitionStatus } from '../composables/useRecognitionStatus'
import { useDocumentEditing } from '../composables/useDocumentEditing'
import { useWorkspaceNavigation } from '../composables/useWorkspaceNavigation'
import { useOutputErrors } from '../composables/useOutputErrors'
import { useWorkspaceCommands } from '../composables/useWorkspaceCommands'
import { usePageSectionFlash } from '../composables/editor/usePageSectionFlash'
import { useMeasureReview } from '../composables/useMeasureReview'

const store = useWorkspaceStore()
const settings = useSettingsStore()

function hasPendingMeasureEdit(): boolean {
  return svgPreviewRef.value?.hasPendingMeasureEdit() ?? false
}
const svgPreviewRef = ref<InstanceType<typeof PublicationPreview> | null>(null)
const panes = useWorkspacePanes()
const { workspaceLeftRatio, workspaceResize, liveEditorRatio, startLiveResize } = panes
const syntaxStore = useSyntaxDiagnosticsStore()
const {
  discardConfirmVisible, discardConfirmAction, discardActionLabel,
  confirmDiscardUnsaved, settleDiscardConfirmation,
} = useDiscardConfirmation({ hasPendingMeasureEdit })
const {
  jianpuEditorRef, editorTransposing, selectedSourceId, jianpuText,
  playbackMusicxmlFileIds, isManualJianpu, currentNoteIndex, currentPlaybackGroupIndex,
  playbackHighlight, playbackPosition, errorLine, measurePageTexts,
} = useWorkspaceEditorState()
const hasJianpuText = computed(() => jianpuText.value.trim().length > 0)
const { flashLine, flashCurrentPageSection } = usePageSectionFlash({ isManualJianpu })

const emit = defineEmits<{ 'retry-transcription': [] }>()

const hasUntranscribedPages = computed(() => store.currentBatchPages.some((page) => page.status === 'transcription_pending'))
const canRenderCurrentScore = computed(() => !hasUntranscribedPages.value
  && (hasJianpuText.value || (!isManualJianpu.value && store.hasMusicxml)))
const publication = usePublicationState({ jianpuText })
const {
  currentLayoutConfig, initialMeasureNumber, layoutEditorOpen,
  finalRenderPageOcrText, isViewingFinal, isRenderingFinal, finalSvgFileIds,
  finalRenderPageIndex, finalSvgFileId, ocrEditedRenderIds, previousEngineRender,
  finalRenderViewStateKey, visibleRenderMissing,
  currentHistoryBatchId,
  setFinalSvgFileIds,
} = publication

const canStartNewJianpu = computed(() => !store.isBusy
  && !layoutEditorOpen.value && store.backgroundTaskCount === 0)
const canSaveCurrentPage = computed(() =>
  hasJianpuText.value
  || (isManualJianpu.value && store.currentBatchJianpuDirty)
  || (!isManualJianpu.value && (
    store.hasMusicxml
    || !!store.ocrText.trim()
    || !!finalRenderPageOcrText.value.trim()
    || !!store.svgFileId
  )),
)
const canDisplayFinalRender = computed(() => !store.currentBatchRenderOutputStale
  || !!measureJournal.value
  || (previousEngineRender.value?.batchId === store.currentBatchId
    && previousEngineRender.value?.text === jianpuText.value)
  || (ocrEditedRenderIds.value === finalSvgFileIds.value
    && store.currentBatchRenderPageFileIds[finalRenderPageIndex.value] === finalSvgFileId.value))
const outputErrors = useOutputErrors({ publication, jianpuText, errorLine })
const {
  extractErrorLine,
  handleJianpuOutputBlocked,
} = outputErrors

const journal = useMeasureJournal({
  jianpuText, finalSvgFileIds, playbackPosition, finalSvgFileId, isViewingFinal,
  currentLayoutConfig, currentHistoryBatchId,
})
const {
  measureIndexUnavailable,
  measureJournal, renderPlaybackPosition,
  currentRenderMeasureBoxes, visibleMeasureEdits,
  previewMeasureEdit, handleMeasureCommit,
} = journal
const {
  showRenderView, selectFinalRenderPage, showSourceView, requiresFinalRender,
  showRenderPending, rebuildFinalPreview, generateFinalPreview, hasFreshRenderCache,
  renderExportSvgIds,
} = useFinalRender({
  publication, journal, canRenderCurrentScore, svgPreviewRef, jianpuText,
  flushPendingEdits, workspacePersistence, handleJianpuOutputBlocked,
})

const exporting = useScoreExport({
  isRenderingFinal, flushPendingEdits, errorLine, jianpuText, renderExportSvgIds,
  finalRenderPageIndex, handleJianpuOutputBlocked, extractErrorLine,
})
const { recognitionStageText, recognizingCurrentPage, currentLiveOverlay } = useRecognitionStatus({ publication })

const snapshots = useJianpuSnapshots({ currentHistoryBatchId, confirmDiscardUnsaved, isViewingFinal, setFinalSvgFileIds })

const currentBatchLocalIndex = computed(() =>
  store.currentBatchPages.indexOf(store.currentPage!),
)
const correction = useMarkerCorrection({
  selectedSourceId, jianpuText,
  handleOriginalSourceClick: (id: string): Promise<void> => handleOriginalSourceClick(id),
  currentPageJianpuText: (text?: string): string => currentPageJianpuText(text),
  currentBatchLocalIndex, currentLayoutConfig, workspacePersistence, setFinalSvgFileIds,
  jianpuEditorRef,
})
const {
  editMode, deletedEntityIds, candidateSelections, selectedGlyphId,
  cancelEditMode, ensureCurrentMusicXml, transposeOctaveShift,
} = correction
const {
  originalPreviewRef, clickableSourceIds, mappedSourceIds,
  editorSourceAnchors, selectSyntaxDiagnostic,
  handleOriginalSourceClick, handleLocateSourceFromRender, currentPageJianpuText,
  readPageNavigation,
} = useWorkspaceNavigation({
  publication, journal, jianpuText, jianpuEditorRef, hasPendingMeasureEdit,
  canRenderCurrentScore, generateFinalPreview, svgPreviewRef, canDisplayFinalRender,
  hasFreshRenderCache, flushPendingEdits, selectedSourceId, selectedGlyphId, editMode,
  currentBatchLocalIndex, currentNoteIndex, errorLine, flashCurrentPageSection,
  playbackPosition,
})

const review = useMeasureReview({
  text: jianpuText, anchors: editorSourceAnchors, index: currentBatchLocalIndex,
  final: isViewingFinal, batch: currentHistoryBatchId, source: showSourceView,
  prepare: () => originalPreviewRef.value?.prepareReview(),
})

const { locked: reviewLocked, running: reviewingMeasures } = review

// 识别完成后，语法诊断明确关联到小节时自动进入同一套 AI 校对流程。
// 诊断没有小节定位时不猜测范围，仍由用户在原谱上手动选择。
const autoReviewedDiagnosticRevision = ref('')
watch(
  [() => syntaxStore.diagnostics, () => store.currentBatchId, () => store.currentBatchPages.map(page => `${page.id}:${page.status}`).join('|')],
  () => {
    if (!review.enabled.value || reviewLocked.value || reviewingMeasures.value || isViewingFinal.value) return
    const diagnostics = syntaxStore.diagnostics.filter(item => (
      Boolean(item.measure) && (item.severity === 'error' || item.severity === 'warning')
    ))
    if (!diagnostics.length || !store.currentBatchId) return
    const revision = `${store.currentBatchId}:${jianpuText.value}:${diagnostics.map(item => item.id).join(',')}`
    if (autoReviewedDiagnosticRevision.value === revision) return
    const capture = originalPreviewRef.value?.prepareReview()
    if (!capture) return
    const numbers = new Set(diagnostics.map(item => String(item.measure)))
    const keys = capture.boxes.filter(box => numbers.has(String(box.measureNumber))).map(box => box.key)
    if (!keys.length) return
    autoReviewedDiagnosticRevision.value = revision
    void review.start(keys)
  },
  { deep: true, flush: 'post' },
)
const {
  layoutDraft, layoutDraftMode, layoutPreviewRequired, layoutApplying, layoutPreview,
  layoutPreviewError, layoutPreviewLoading, layoutPreviewPageIndex,
  layoutPreviewFileIds, layoutPreviewOcrTexts, previousLayoutPages, visibleLayoutPages,
  layoutDraftKey, layoutPreviewSuccessfulKey, canApplyLayout, closeLayoutEditor,
  cancelLayoutEditor, handleLayoutDraftUpdate, restoreGlobalLayout, openLayoutEditor,
  applyLayoutEditor,
} = useLayoutEditor({
  publication, journal, canRenderCurrentScore, svgPreviewRef, jianpuText,
  flushPendingEdits, workspacePersistence, editMode, hasFreshRenderCache,
  playbackPosition, readPageNavigation,
})
const {
  livePreviewSvg, livePreviewError, livePreviewWarnings,
  livePreviewLoading, liveRenderEnabled, liveCursorOffset, toggleLiveRender,
  handleRekeyApplied,
} = useDocumentEditing({ publication, journal, jianpuText, closeLayoutEditor, errorLine })

const {
  mergePendingRecognitionResults, rejectPendingRecognitionResults, resetAll, saveJianpu,
  handleOcrTextUpdate, handleTextAttachmentUpdate, persistUnsavedBeforeReplace,
} = useWorkspaceCommands({
  publication, journal, outputErrors, jianpuText, confirmDiscardUnsaved, editMode,
  cancelEditMode, deletedEntityIds, candidateSelections, ensureCurrentMusicXml,
  currentBatchLocalIndex, workspacePersistence, errorLine, flushPendingEdits,
  canSaveCurrentPage,
})

const historyBrowser = useHistoryBrowser({
  publication, persistUnsavedBeforeReplace, flashCurrentPageSection,
  hasPendingMeasureEdit, editorTransposing, editMode,
})

async function handleNewJianpu(): Promise<void> {
  if (!canStartNewJianpu.value || discardConfirmVisible.value) return
  const previousBatchId = store.currentBatchId
  historyBrowser.invalidateHistorySelection()
  if (!(await confirmDiscardUnsaved('newJianpu'))) return
  if (!canStartNewJianpu.value || store.currentBatchId !== previousBatchId) return

  if (store.currentBatchHasUnsavedChanges || hasPendingMeasureEdit()) {
    store.discardCurrentBatch()
  }
  if (!store.currentPage?.manualJianpu || store.currentPage.historyBatchId !== null
    || store.currentBatchJianpuText.trim()) {
    store.startManualJianpu('', t('convert.editor.untitledManualJianpu'))
  }
  isViewingFinal.value = false
  setFinalSvgFileIds([])
  await nextTick()
  jianpuEditorRef.value?.focus()
}

async function saveBeforeNewJianpu(): Promise<void> {
  if (!canStartNewJianpu.value) return
  if (await saveJianpu() && !store.currentBatchHasUnsavedChanges && !hasPendingMeasureEdit()) {
    settleDiscardConfirmation(true)
  }
}

// 保存前把编辑器里待执行的异步写入兑现，避免它们落进 saveBatch 的 await 窗口
// 而把批次重新标脏。见 App.vue 的 saveAndClose。
async function flushPendingEdits(mode: 'save' | 'preview' | 'persist' = 'save'): Promise<boolean> {
  try {
    await jianpuEditorRef.value?.flushPendingAutoTranspose(mode)
  } catch (error) {
    if (mode === 'preview') return false
    throw error
  }
  return await svgPreviewRef.value?.flushMeasureEdit() ?? true
}

onUnmounted(() => {
  if (layoutEditorOpen.value) closeLayoutEditor()
  layoutPreview.dispose()
  settleDiscardConfirmation(false)
})

defineExpose({ flushPendingEdits, hasPendingMeasureEdit, selectSyntaxDiagnostic })

</script>

<style scoped src="../styles/WorkspacePanel.css"></style>
<style scoped src="../styles/ConvertView.css"></style>

<style>
body.live-resizing {
  user-select: none;
  cursor: row-resize;
}

body.live-resizing .jianpu-live-editor,
body.live-resizing .live-preview {
  pointer-events: none;
}
</style>
