<template>
  <div class="workspace">
    <HistoryDrawer :browser="historyBrowser" />

    <div
      class="ws-main"
      :style="{ '--workspace-left-width': `${workspaceLeftRatio}%` }"
    >
      <WorkspaceToolbar
        :publication="publication"
        :exporting="exporting"
        :snapshots="snapshots"
        :can-start-new-jianpu="canStartNewJianpu"
        :is-manual-jianpu="isManualJianpu"
        :current-batch-local-index="currentBatchLocalIndex"
        :recognition-stage-text="recognitionStageText"
        :live-render-enabled="liveRenderEnabled"
        :can-render-current-score="canRenderCurrentScore"
        :edit-mode="editMode"
        @history="historyBrowser.toggleHistory"
        @new-jianpu="handleNewJianpu"
        @step="stepFinalRenderPage"
        @toggle-live="toggleLiveRender"
        @layout="layoutEditorOpen ? cancelLayoutEditor() : openLayoutEditor()"
        @reset="resetAll"
      />

      <div
        class="ws-layout"
        :class="{ 'ws-layout-resizing': workspaceResize }"
      >
        <div
          id="workspace-original-pane"
          class="ws-panel ws-left"
        >
          <div class="ws-panel-head">
            <span class="panel-head-title">{{ t('convert.panel.originalStaff') }}</span>
            <span
              v-if="store.originalFileName"
              class="panel-filename"
              :title="store.originalFileName"
            >{{ store.originalFileName }}</span>
            <div
              v-if="canOpenMarkerEditor && !recognizingCurrentPage"
              class="marker-edit-controls"
            >
              <n-button
                size="tiny"
                quaternary
                :type="editMode ? 'default' : 'primary'"
                @click="editMode ? cancelEditMode() : enterEditMode()"
              >
                <template
                  v-if="!editMode"
                  #icon
                >
                  <n-icon><PencilOutline /></n-icon>
                </template>
                {{ editMode ? t('common.action.cancel') : t('convert.marker.deleteMark') }}
              </n-button>
              <template v-if="editMode">
                <span class="edited-count">{{ t('convert.marker.editedCount', { count: editedCount }) }}</span>
                <n-button
                  size="tiny"
                  type="primary"
                  :loading="applying"
                  :disabled="loadingEntities || !canEditMarkers"
                  :title="store.originalMusicxml ? undefined : t('convert.marker.missingMusicxml')"
                  @click="applyCorrections()"
                >
                  <template #icon>
                    <n-icon><CheckmarkOutline /></n-icon>
                  </template>
                  {{ t('convert.marker.apply') }}
                </n-button>
              </template>
            </div>
          </div>
          <div class="ws-panel-body">
            <original-preview
              ref="originalPreviewRef"
              :file-id="store.originalFileId"
              :file-name="store.originalFileName"
              :source-document-file-id="store.currentPage?.sourceDocumentFileId ?? ''"
              :source-document-name="store.currentPage?.sourceDocumentName ?? ''"
              :source-page-index="store.currentPage?.sourcePageIndex ?? -1"
              :source-rotation="store.currentPage?.sourceRotation ?? 0"
              :overlay-file-id="recognizingCurrentPage ? '' : store.overlayFileId"
              :live-overlay="currentLiveOverlay"
              :source-map-file-id="recognizingCurrentPage ? '' : store.sourceMapFileId"
              :clickable-source-ids="clickableSourceIds"
              :mapped-source-ids="mappedSourceIds"
              :busy="applying"
              :selected-source-id="selectedSourceId"
              :editable="editMode && !recognizingCurrentPage"
              :entities="correctableEntities"
              :applied-candidate-selections="effectiveCandidateSelections"
              :suspicious-glyphs="correctableSheet?.suspicious_glyphs"
              :selected-glyph-id="selectedGlyphId"
              :deleted-entity-ids="deletedEntityIds"
              :applied-deleted-source-ids="appliedDeletedSourceIds"
              :entity-width="correctableSheet?.width"
              :entity-height="correctableSheet?.height"
              @select-source="handleOriginalSourceClick"
              @toggle-delete="toggleEntityDelete"
              @select-glyph="selectSuspiciousGlyph"
            >
              <template #marker-editor="{ close }">
                <MarkerInspector
                  v-if="editMode && selectedEntity"
                  mode="entity"
                  :tag="selectedEntity.tag"
                  :shape="selectedEntity.shape"
                  :original-shape="selectedEntity.shape"
                  :selected-shape="selectedCandidateShape"
                  :current-score="selectedEntityDisplayGrade"
                  :candidates="selectedEntityCandidates"
                  :disabled="applying"
                  @select="selectCandidate(selectedEntity.source_id, $event)"
                  @close="close"
                />
                <MarkerInspector
                  v-else-if="editMode && selectedGlyph"
                  mode="glyph"
                  :tag="selectedGlyph.tag"
                  :shape="selectedGlyph.shape || 'UNKNOWN'"
                  :original-shape="selectedGlyph.shape || ''"
                  :selected-shape="selectedCandidateShape"
                  :current-score="selectedEntityDisplayGrade"
                  :candidates="selectedGlyphCandidates"
                  :disabled="applying"
                  @select="selectCandidate(selectedGlyph.glyph_id, $event)"
                  @close="close"
                />
              </template>
            </original-preview>
          </div>
        </div>

        <div
          class="ws-divider"
          role="separator"
          tabindex="0"
          aria-orientation="vertical"
          aria-controls="workspace-original-pane"
          :aria-valuemin="WORKSPACE_PANE_MIN"
          :aria-valuemax="WORKSPACE_PANE_MAX"
          :aria-valuenow="Math.round(workspaceLeftRatio)"
          :aria-label="t('convert.panel.resizeTitle')"
          :title="t('convert.panel.resizeTitle')"
          @pointerdown="startWorkspaceResize"
          @pointermove="moveWorkspaceResize"
          @lostpointercapture="finishWorkspaceResize"
          @keydown="resizeWorkspaceWithKeyboard"
        />

        <div
          v-if="workspaceResize?.showCenterGuide"
          class="ws-center-guide"
          :class="{ 'ws-center-guide-snapped': workspaceLeftRatio === WORKSPACE_CENTER_RATIO }"
          aria-hidden="true"
        >
          <span
            v-if="workspaceLeftRatio === WORKSPACE_CENTER_RATIO"
            class="ws-center-guide-label"
          >{{ t('convert.panel.centered') }}</span>
        </div>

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
                :disabled="store.isBusy || store.backgroundTaskCount > 0"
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
                  :disabled="store.isBusy || layoutEditorOpen"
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
                  :disabled="store.isBusy || layoutEditorOpen"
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
                :disabled="store.isBusy || isRenderingFinal || !canRenderCurrentScore || !requiresFinalRender"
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
                  :read-only="!store.currentBatchId"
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
                  <template #toolbar-actions>
                    <div class="octave-actions">
                      <n-button
                        size="tiny"
                        quaternary
                        :disabled="!store.currentBatchId || !hasJianpuText || editorTransposing || layoutEditorOpen"
                        @click="transposeOctaveShift(1)"
                      >
                        {{ t('convert.editor.octaveUp') }}
                      </n-button>
                      <n-button
                        size="tiny"
                        quaternary
                        :disabled="!store.currentBatchId || !hasJianpuText || editorTransposing || layoutEditorOpen"
                        @click="transposeOctaveShift(-1)"
                      >
                        {{ t('convert.editor.octaveDown') }}
                      </n-button>
                    </div>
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
    <n-modal
      v-model:show="discardConfirmVisible"
      preset="card"
      :style="{ width: 'min(440px, calc(100vw - 48px))' }"
      :title="t('convert.discard.title')"
      :bordered="false"
      :mask-closable="false"
      :closable="false"
      @esc="!store.isBusy && settleDiscardConfirmation(false)"
    >
      <p class="discard-confirm-copy">
        {{ discardConfirmAction === 'newJianpu'
          ? t('convert.discard.bodyNewJianpu')
          : t('convert.discard.body', { action: discardActionLabel }) }}
      </p>
      <template #footer>
        <div class="discard-confirm-actions">
          <n-button
            :disabled="store.isBusy"
            @click="settleDiscardConfirmation(false)"
          >
            {{ t('common.action.cancel') }}
          </n-button>
          <n-button
            type="warning"
            :disabled="store.isBusy"
            @click="settleDiscardConfirmation(true)"
          >
            {{ discardConfirmAction === 'newJianpu'
              ? t('convert.discard.discardAndNew')
              : t('common.action.continue') }}
          </n-button>
          <n-button
            v-if="discardConfirmAction === 'newJianpu'"
            type="primary"
            :loading="store.isBusy"
            @click="saveBeforeNewJianpu"
          >
            {{ t('convert.discard.saveAndNew') }}
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import WorkspaceToolbar from '../components/WorkspaceToolbar.vue'
import HistoryDrawer from '../components/HistoryDrawer.vue'
import BatchJianpuLayoutEditor from '../components/BatchJianpuLayoutEditor.vue'
import OriginalPreview from '../components/OriginalPreview.vue'
import JianpuPlayer from '../components/JianpuPlayer.vue'
import JianpuEditor from '../components/JianpuEditor.vue'
import { computed, ref, onUnmounted, nextTick } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { useSettingsStore } from '../stores/settings'
import { useLogStore } from '../stores/log'
import { useSyntaxDiagnosticsStore } from '../stores/syntaxDiagnostics'
import { historyApi } from '../api/history'
import { emptyPlaybackHighlight, type PlaybackHighlight } from '../utils/midiSourceMap'
import MarkerInspector from '../components/MarkerInspector.vue'
import PublicationPreview from '../components/PublicationPreview.vue'
import LiveJianpuPreview from '../components/LiveJianpuPreview.vue'
import { hasJianpuPageMarkers, parseJianpuPageSections } from '../utils/jianpuPageSections'
import { notifyHistoryUpdated } from '../utils/historyEvents'
import { createWorkspacePersistence } from '../utils/workspacePersistence'
import {
  ImageOutline,
  CheckmarkOutline,
  CloseOutline,
  PencilOutline,
  RefreshOutline,
} from '@vicons/ionicons5'
import { NButton, NIcon, NModal, NSpin } from 'naive-ui'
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


const store = useWorkspaceStore()
const settings = useSettingsStore()

function hasPendingMeasureEdit(): boolean {
  return svgPreviewRef.value?.hasPendingMeasureEdit() ?? false
}
const {
  WORKSPACE_PANE_MIN, WORKSPACE_PANE_MAX, WORKSPACE_CENTER_RATIO, workspaceLeftRatio,
  workspaceResize, liveEditorRatio, startWorkspaceResize, moveWorkspaceResize,
  finishWorkspaceResize, resizeWorkspaceWithKeyboard, startLiveResize,
} = useWorkspacePanes()
const log = useLogStore()
const syntaxStore = useSyntaxDiagnosticsStore()
const workspacePersistence = createWorkspacePersistence(historyApi, notifyHistoryUpdated)
const {
  discardConfirmVisible, discardConfirmAction, discardActionLabel,
  confirmDiscardUnsaved, settleDiscardConfirmation,
} = useDiscardConfirmation({ hasPendingMeasureEdit })
const jianpuEditorRef = ref<{
  selectRange: (
    start: number,
    end: number,
    options?: { flash?: boolean; selectText?: boolean },
  ) => boolean
  getSelectionRange: () => { start: number; end: number } | null
  flushPendingAutoTranspose: (mode?: 'save' | 'preview' | 'persist') => Promise<void>
  focus: () => void
  transposing: boolean
} | null>(null)
const editorTransposing = computed(() => jianpuEditorRef.value?.transposing ?? false)
const svgPreviewRef = ref<InstanceType<typeof PublicationPreview> | null>(null)
const selectedSourceId = ref('')

const jianpuText = ref(store.currentBatchJianpuText)
const hasJianpuText = computed(() => jianpuText.value.trim().length > 0)
const playbackMusicxmlFileIds = computed(() => isManualJianpu.value ? [] : store.currentBatchPages
  .map((page) => page.musicxmlFileId)
  .filter(Boolean))
const isManualJianpu = computed(() => store.currentPage?.manualJianpu === true)
const currentNoteIndex = ref(-1)
const currentPlaybackGroupIndex = ref(-1)
const playbackHighlight = ref<PlaybackHighlight>(emptyPlaybackHighlight())
const playbackPosition = ref({ tick: -1, onsetTick: -1, ppq: 480 })
const errorLine = ref(-1)
const flashLine = ref(-1)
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
  extractErrorLineFromMessage,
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
  showRenderView, stepFinalRenderPage, showSourceView, requiresFinalRender,
  showRenderPending, rebuildFinalPreview, generateFinalPreview, hasFreshRenderCache,
  renderExportSvgIds,
} = useFinalRender({
  publication, journal, canRenderCurrentScore, svgPreviewRef, jianpuText,
  flushPendingEdits, workspacePersistence, handleJianpuOutputBlocked,
})

// 小节碰撞框记录的是源页正文内的偏移，不能套用整篇文本的偏移。
const measurePageTexts = computed<Record<number, string>>(() => {
  const sections = parseJianpuPageSections(jianpuText.value)
  const map: Record<number, string> = {}
  for (const section of sections) {
    map[section.pageIndex] = section.body
  }
  return map
})
const exporting = useScoreExport({
  isRenderingFinal, flushPendingEdits, errorLine, jianpuText, renderExportSvgIds,
  finalRenderPageIndex, handleJianpuOutputBlocked, extractErrorLineFromMessage,
})
const { recognitionStageText, recognizingCurrentPage, currentLiveOverlay } = useRecognitionStatus({ publication })

const snapshots = useJianpuSnapshots({ currentHistoryBatchId, confirmDiscardUnsaved, isViewingFinal, setFinalSvgFileIds })

const currentBatchLocalIndex = computed(() =>
  store.currentBatchPages.indexOf(store.currentPage!),
)
const {
  editMode, deletedEntityIds, candidateSelections, effectiveCandidateSelections,
  selectedGlyphId, selectedGlyph, selectedEntityCandidates, selectedGlyphCandidates,
  appliedDeletedSourceIds, correctableSheet, correctableEntities, selectedEntity,
  selectedCandidateShape, selectedEntityDisplayGrade, applying, loadingEntities,
  canEditMarkers, canOpenMarkerEditor, enterEditMode, cancelEditMode,
  ensureCurrentMusicXml, selectCandidate, selectSuspiciousGlyph, toggleEntityDelete,
  editedCount, applyCorrections, transposeOctaveShift,
} = useMarkerCorrection({
  selectedSourceId, jianpuText,
  handleOriginalSourceClick: (id: string): Promise<void> => handleOriginalSourceClick(id),
  currentPageJianpuText: (text?: string): string => currentPageJianpuText(text),
  currentBatchLocalIndex, currentLayoutConfig, workspacePersistence, setFinalSvgFileIds,
  jianpuEditorRef,
})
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

/** 让编辑器跳转到指定行并闪两下；同一行可重复触发。 */
function requestEditorFlash(line: number): void {
  if (line < 0) return
  flashLine.value = -1
  void nextTick(() => { flashLine.value = line })
}

/**
 * 计算当前页（左侧图片）对应的编辑器文本段落行号，并触发闪烁。
 * 同时校验左侧图片与右侧 P1/P2 段落是否一一对应；不一致时记录告警。
 * @param source 触发来源，用于告警日志
 */
function flashCurrentPageSection(source: string): void {
  if (isManualJianpu.value) return
  const text = store.currentBatchJianpuText
  if (!hasJianpuPageMarkers(text)) return
  const sections = parseJianpuPageSections(text)
  const batchPages = store.currentBatchPages
  const currentPage = store.currentPage
  const localIdx = currentPage ? batchPages.indexOf(currentPage) : -1

  if (sections.length !== batchPages.length) {
    log.addLog(
      t('convert.log.sectionMismatch', { source, pages: batchPages.length, sections: sections.length }),
      'warn',
    )
  }
  if (localIdx < 0) return
  const section = sections[localIdx] ?? sections[0]
  if (section && section.markerLineIndex >= 0) {
    requestEditorFlash(section.markerLineIndex)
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
