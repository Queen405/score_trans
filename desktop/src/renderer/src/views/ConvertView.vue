<template>
  <div class="workspace">
    <HistoryDrawer :browser="historyBrowser" />

    <div class="ws-main" :style="{ '--workspace-left-width': `${workspaceLeftRatio}%` }">
      <div class="ws-toolbar">
        <div class="ws-toolbar-left">
          <button
            class="ws-toolbar-icon hist-toggle"
            :disabled="layoutEditorOpen"
            :title="t('convert.history.toggleTitle')"
            @click="historyBrowser.toggleHistory"
          >
            <n-icon size="16">
              <TimeOutline />
            </n-icon>
          </button>
          <button
            class="ws-toolbar-icon"
            type="button"
            :disabled="!canStartNewJianpu"
            :title="t('convert.toolbar.newJianpu')"
            :aria-label="t('convert.toolbar.newJianpu')"
            @click="handleNewJianpu"
          >
            <n-icon
              size="16"
              aria-hidden="true"
            >
              <AddOutline />
            </n-icon>
          </button>
          <div
            v-if="store.pageCount && !isManualJianpu"
            class="page-nav"
            role="group"
            :aria-label="t('convert.panel.originalStaff')"
          >
            <n-button
              size="small"
              quaternary
              :disabled="!store.canPrevPage || store.isBusy || layoutEditorOpen"
              @click="store.prevPage()"
            >
              <template #icon>
                <n-icon><ChevronBackOutline /></n-icon>
              </template>
            </n-button>
            <span class="page-indicator">{{ currentBatchLocalIndex + 1 }} / {{ store.pageCount }}</span>
            <n-button
              size="small"
              quaternary
              :disabled="!store.canNextPage || store.isBusy || layoutEditorOpen"
              @click="store.nextPage()"
            >
              <template #icon>
                <n-icon><ChevronForwardOutline /></n-icon>
              </template>
            </n-button>
          </div>
          <span
            v-if="recognitionStageText"
            class="ws-recognition-stage"
            role="status"
            :title="recognitionStageText"
          >
            <span class="ws-recognition-spinner" aria-hidden="true" />
            <span class="ws-recognition-label">{{ recognitionStageText }}</span>
          </span>
          <span
            v-else-if="store.currentPage?.historyBatchId && store.currentBatchRenderOutputStale
              && !store.currentBatchRenderPageFileIds.length"
            class="ws-recognition-stage"
            role="status"
          >{{ t('recognize.publication.pending') }}</span>
        </div>
        <div
          v-if="isViewingFinal && finalSvgFileIds.length"
          class="page-nav render-page-nav"
          role="group"
          :aria-label="t('convert.panel.finalRender')"
        >
          <n-button
            size="small"
            quaternary
            :disabled="finalRenderPageIndex <= 0"
            @click="stepFinalRenderPage(-1)"
          >
            <template #icon>
              <n-icon><ChevronBackOutline /></n-icon>
            </template>
          </n-button>
          <span class="page-indicator">{{ finalRenderPageIndex + 1 }} / {{ finalSvgFileIds.length }}</span>
          <n-button
            size="small"
            quaternary
            :disabled="finalRenderPageIndex >= finalSvgFileIds.length - 1"
            @click="stepFinalRenderPage(1)"
          >
            <template #icon>
              <n-icon><ChevronForwardOutline /></n-icon>
            </template>
          </n-button>
        </div>
        <div class="ws-toolbar-actions">
          <n-button
            class="ws-command"
            size="small"
            quaternary
            :aria-pressed="liveRenderEnabled"
            :disabled="layoutEditorOpen"
            @click="toggleLiveRender"
          >
            <template #icon>
              <svg
                class="ws-command-icon"
                viewBox="0 0 16 16"
                aria-hidden="true"
              >
                <path d="M1 8s2.5-4.5 7-4.5S15 8 15 8s-2.5 4.5-7 4.5S1 8 1 8Z" />
                <circle
                  cx="8"
                  cy="8"
                  r="2"
                />
              </svg>
            </template>
            {{ t('convert.toolbar.liveRender') }}
          </n-button>
          <n-button
            class="ws-command"
            size="small"
            quaternary
            :aria-expanded="layoutEditorOpen"
            :loading="isRenderingFinal && !layoutEditorOpen"
            :disabled="!store.currentBatchId || !canRenderCurrentScore || store.isBusy || store.backgroundTaskCount > 0 || editMode"
            @click="layoutEditorOpen ? cancelLayoutEditor() : openLayoutEditor()"
          >
            <template #icon>
              <svg
                class="ws-command-icon"
                viewBox="0 0 16 16"
                aria-hidden="true"
              >
                <rect
                  x="3"
                  y="1.75"
                  width="10"
                  height="12.5"
                  rx="1"
                />
                <path d="M5.5 6h5m-5 4h5" />
              </svg>
            </template>
            {{ t('convert.toolbar.layout') }}
          </n-button>
          <n-popover
            trigger="click"
            placement="bottom"
            :show="snapshotHistoryOpen"
            :disabled="!canOpenSnapshotHistory || layoutEditorOpen"
            @update:show="handleSnapshotHistoryShow"
          >
            <template #trigger>
              <n-button
                class="ws-command"
                size="small"
                quaternary
                :aria-expanded="snapshotHistoryOpen"
                :disabled="store.isBusy || !canOpenSnapshotHistory || layoutEditorOpen"
              >
                <template #icon>
                  <svg
                    class="ws-command-icon"
                    viewBox="0 0 16 16"
                    aria-hidden="true"
                  >
                    <path d="M2.1 5.7a6.1 6.1 0 1 1-.2 4.1M2 2.3v3.5h3.5M8 4.7v3.5l2.2 1.5" />
                  </svg>
                </template>
                {{ t('convert.toolbar.snapshots') }}
              </n-button>
            </template>
            <div class="snapshot-list">
              <div class="snapshot-hint">
                {{ t('convert.snapshot.hint') }}
              </div>
              <div
                v-if="snapshotLoading"
                class="snapshot-empty"
              >
                {{ t('convert.snapshot.loading') }}
              </div>
              <div
                v-else-if="!snapshotList.length"
                class="snapshot-empty"
              >
                {{ t('convert.snapshot.empty') }}
              </div>
              <template v-else>
                <div
                  v-for="snapshot in snapshotList"
                  :key="snapshot.id"
                  class="snapshot-item"
                >
                  <span
                    class="snapshot-source"
                    :class="snapshot.source"
                  >{{ snapshotSourceLabel(snapshot.source) }}</span>
                  <span class="snapshot-time">{{ formatSnapshotTime(snapshot.created_at) }}</span>
                  <n-button
                    size="tiny"
                    quaternary
                    type="primary"
                    @click="restoreJianpuSnapshot(snapshot)"
                  >
                    {{ t('convert.snapshot.restore') }}
                  </n-button>
                </div>
              </template>
            </div>
          </n-popover>
          <n-button
            class="ws-command"
            size="small"
            quaternary
            color="var(--text-secondary)"
            :loading="store.isBusy"
            :disabled="!store.hasMusicxml || isManualJianpu || layoutEditorOpen"
            @click="resetAll"
          >
            <template #icon>
              <svg
                class="ws-command-icon"
                viewBox="0 0 16 16"
                aria-hidden="true"
              >
                <path d="M5.5 2.5 2 6l3.5 3.5M2 6h7.5a3.5 3.5 0 0 1 0 7H7" />
              </svg>
            </template>
            {{ t('convert.toolbar.reset') }}
          </n-button>
          <div class="ws-toolbar-export">
            <n-button
              class="ws-command"
              size="small"
              quaternary
              color="var(--accent)"
              :loading="store.isBusy"
              :disabled="!canRenderCurrentScore || layoutEditorOpen || isRenderingFinal"
              @click="exportScore"
            >
              <template #icon>
                <svg
                  class="ws-command-icon"
                  viewBox="0 0 16 16"
                  aria-hidden="true"
                >
                  <path d="M8 1.5v8m-3.25-3.25L8 9.5l3.25-3.25M2 10v3.5h12V10" />
                </svg>
              </template>
              {{ t('convert.toolbar.export') }}
            </n-button>
            <n-select
              v-model:value="exportFormat"
              :options="formatOptions"
              :disabled="layoutEditorOpen"
              size="small"
              class="ws-export-format"
            />
          </div>
        </div>
      </div>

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
              <n-button size="small" @click="showRenderView">{{ t('convert.editor.renderMode') }}</n-button>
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
import HistoryDrawer from '../components/HistoryDrawer.vue'
import BatchJianpuLayoutEditor from '../components/BatchJianpuLayoutEditor.vue'
import OriginalPreview from '../components/OriginalPreview.vue'
import JianpuPlayer from '../components/JianpuPlayer.vue'
import JianpuEditor from '../components/JianpuEditor.vue'
import { computed, ref, watch, onUnmounted, nextTick } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { recognitionEventActive, useRecognitionStore } from '../stores/recognition'
import { useSettingsStore } from '../stores/settings'
import { useLogStore } from '../stores/log'
import { useSyntaxDiagnosticsStore } from '../stores/syntaxDiagnostics'
import { convertApi } from '../api/convert'
import { historyApi } from '../api/history'
import { ApiError, requireData } from '../api/client'
import { filesApi } from '../api/files'
import { renderApi, type MeasureEditBox, type PageNavigation } from '../api/render'
import { diagnosticMeasure, diagnosticMeasureSource } from '../utils/diagnosticMeasure'
import { readMeasureJournal, rebaseMeasureBox, sameRenderFiles, saveMeasureJournal } from '../utils/measureEdits'
import type { TaskPage } from '../models/workspace'
import { emptyPlaybackHighlight, type PlaybackHighlight } from '../utils/midiSourceMap'
import type { SyntaxDiagnostic } from '../models/types'
import MarkerInspector from '../components/MarkerInspector.vue'
import PublicationPreview from '../components/PublicationPreview.vue'
import LiveJianpuPreview from '../components/LiveJianpuPreview.vue'
import { useLiveJianpuPreview } from '../composables/useLiveJianpuPreview'
import { loadRenderPageIndex, saveRenderPageIndex } from '../composables/useViewPersistence'
import { splitJianpuAndOcr } from '../utils/ocrText'
import { clearedTranscriptionPageIds, precedingMusicXmlPages } from '../utils/musicXmlBatch'
import { isRenderAborted } from '../utils/renderAbort'
import {
  hasJianpuPageMarkers,
  ensureRecognizedPageTempoHeader,
  ensureRecognizedTempoHeader,
  parseJianpuPageSections,
  jianpuPageSectionBodyOffset,
  replaceJianpuSectionBody,
} from '../utils/jianpuPageSections'
import { hashJianpuText } from '../utils/jianpuTextState'
import { reconcileTextAnchors } from '../utils/textAnchorTracking'
import { playbackPage, type PlaybackRange } from '../utils/playbackNavigation'
import { pageScopedEditorAnchors, sourceAnchorRange } from '../utils/sourceAnchorSelection'
import { notifyHistoryUpdated } from '../utils/historyEvents'
import { createWorkspacePersistence } from '../utils/workspacePersistence'
import {
  AddOutline,
  ImageOutline,
  ChevronBackOutline,
  ChevronForwardOutline,
  CheckmarkOutline,
  CloseOutline,
  PencilOutline,
  TimeOutline,
  RefreshOutline,
} from '@vicons/ionicons5'
import { NButton, NIcon, NModal, NPopover, NSelect, NSpin, useMessage } from 'naive-ui'
import { t } from '../i18n'
import { useWorkspacePanes } from '../composables/useWorkspacePanes'
import { useDiscardConfirmation } from '../composables/useDiscardConfirmation'
import { useTextAnchors, type RekeyAppliedPayload } from '../composables/useTextAnchors'
import { useScoreExport } from '../composables/useScoreExport'
import { useJianpuSnapshots } from '../composables/useJianpuSnapshots'
import { useMeasureJournal } from '../composables/useMeasureJournal'
import { useMarkerCorrection } from '../composables/useMarkerCorrection'
import { usePublicationState } from '../composables/usePublicationState'
import { useFinalRender } from '../composables/useFinalRender'
import { useLayoutEditor } from '../composables/useLayoutEditor'
import { useHistoryBrowser } from '../composables/useHistoryBrowser'


const store = useWorkspaceStore()
const settings = useSettingsStore()
const livePreview = useLiveJianpuPreview()
const { svg: livePreviewSvg, error: livePreviewError, warnings: livePreviewWarnings, loading: livePreviewLoading } = livePreview
const liveRenderEnabled = ref(true)

function hasPendingMeasureEdit(): boolean {
  return svgPreviewRef.value?.hasPendingMeasureEdit() ?? false
}
const {
  WORKSPACE_PANE_MIN, WORKSPACE_PANE_MAX, WORKSPACE_CENTER_RATIO, workspaceLeftRatio,
  workspaceResize, liveEditorRatio, startWorkspaceResize, moveWorkspaceResize,
  finishWorkspaceResize, resizeWorkspaceWithKeyboard, startLiveResize,
} = useWorkspacePanes()

// 加载文本时浏览器可能把文本框光标移到末尾，预览仍从首小节开始。
const liveCursorOffset = ref(0)
const log = useLogStore()
const syntaxStore = useSyntaxDiagnosticsStore()
const message = useMessage()
const workspacePersistence = createWorkspacePersistence(historyApi, notifyHistoryUpdated)
const {
  discardConfirmVisible, discardConfirmAction, discardActionLabel,
  confirmDiscardUnsaved, settleDiscardConfirmation,
} = useDiscardConfirmation({ hasPendingMeasureEdit })

type ConvertAction = 'reset' | 'restore' | 'export' | 'render'
function actionLabel(action: ConvertAction): string {
  return t(`convert.action.${action}`)
}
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
const originalPreviewRef = ref<{
  locateSource: (sourceId: string) => Promise<boolean>
} | null>(null)
const { updateTextAnchorsAfterEdit, updateTextAnchorsAfterRekey } = useTextAnchors()

const pendingRekeyApplied = ref<RekeyAppliedPayload | null>(null)
const editorTransposing = computed(() => jianpuEditorRef.value?.transposing ?? false)
const svgPreviewRef = ref<InstanceType<typeof PublicationPreview> | null>(null)
const selectedSourceId = ref('')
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

const jianpuText = ref(store.currentBatchJianpuText)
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
  finalRenderViewStateKey, missingRenderIds, visibleRenderMissing,
  currentPageSvgIds, currentHistoryBatchId,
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
let diagnosticLocateController: AbortController | null = null
const canDisplayFinalRender = computed(() => !store.currentBatchRenderOutputStale
  || !!measureJournal.value
  || (previousEngineRender.value?.batchId === store.currentBatchId
    && previousEngineRender.value?.text === jianpuText.value)
  || (ocrEditedRenderIds.value === finalSvgFileIds.value
    && store.currentBatchRenderPageFileIds[finalRenderPageIndex.value] === finalSvgFileId.value))
const journal = useMeasureJournal({
  jianpuText, finalSvgFileIds, playbackPosition, finalSvgFileId, isViewingFinal,
  currentLayoutConfig, currentHistoryBatchId,
})
const {
  inlineMeasureEditText, measureIndexUnavailable, measureIndex, cachedMeasureIndexes,
  measureJournal, activeMeasureJournal, renderPlaybackPosition,
  currentRenderMeasureBoxes, restoredMeasurePreviews, visibleMeasureEdits,
  previewMeasureEdit, clearMeasureJournal, handleMeasureCommit,
} = journal
const {
  showRenderView, stepFinalRenderPage, showSourceView, requiresFinalRender,
  showRenderPending, rebuildFinalPreview, generateFinalPreview, hasFreshRenderCache,
  renderExportSvgIds,
} = useFinalRender({
  publication, journal, canRenderCurrentScore, svgPreviewRef, jianpuText,
  flushPendingEdits, workspacePersistence, handleJianpuOutputBlocked,
})

// Box offsets index into the source page body, so hand the preview that body
// per source page rather than the whole document.
const measurePageTexts = computed<Record<number, string>>(() => {
  const sections = parseJianpuPageSections(jianpuText.value)
  const map: Record<number, string> = {}
  for (const section of sections) {
    map[section.pageIndex] = section.body
  }
  return map
})
const initialMeasureNumberStorageKey = 'score-trans.initial-measure-number'
const { exportFormat, formatOptions, exportScore } = useScoreExport({
  isRenderingFinal, flushPendingEdits, errorLine, jianpuText, renderExportSvgIds,
  finalRenderPageIndex, handleJianpuOutputBlocked, extractErrorLineFromMessage,
})
const recognitionTimeline = useRecognitionStore()
const recognitionStageText = computed(() => {
  const batchId = currentHistoryBatchId()
  if (batchId === null) return ''

  const currentPageId = store.currentPage?.historyPageId
  const currentEvent = currentPageId ? recognitionTimeline.latestByPage.get(currentPageId) : undefined
  const event = currentEvent?.batch_id === batchId && recognitionEventActive(currentEvent)
    ? currentEvent
    : [...recognitionTimeline.latestByPage.values()].find(
      (entry) => entry.batch_id === batchId && recognitionEventActive(entry),
    )
  if (!event) return ''

  return store.pageCount > 1
    ? t('recognize.timeline.currentPageStage', { page: event.page_number, stage: event.message })
    : event.message
})
const recognizingCurrentPage = computed(() => store.currentPage?.status === 'processing')
const currentLiveOverlay = computed(() => {
  const page = store.currentPage
  if (!page?.historyPageId || !recognizingCurrentPage.value || !page.taskId) return undefined
  const event = recognitionTimeline.latestByPage.get(page.historyPageId)
  if (!event || event.task_id !== page.taskId || !recognitionEventActive(event)) return undefined
  const eventId = recognitionTimeline.previews.get(page.taskId)
  return eventId === undefined ? undefined : { taskId: page.taskId, eventId }
})
const {
  snapshotHistoryOpen, snapshotList, snapshotLoading, canOpenSnapshotHistory,
  handleSnapshotHistoryShow, formatSnapshotTime, snapshotSourceLabel,
  restoreJianpuSnapshot,
} = useJianpuSnapshots({ currentHistoryBatchId, confirmDiscardUnsaved, isViewingFinal, setFinalSvgFileIds })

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
  selectedSourceId, handleOriginalSourceClick, currentPageJianpuText, jianpuText,
  currentBatchLocalIndex, currentLayoutConfig, workspacePersistence, setFinalSvgFileIds,
  jianpuEditorRef,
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

// A token identifies exactly one value copied from workspace state. Unlike a
// nextTick flag, it cannot suppress an unrelated user edit in the same flush.
let editorSyncGeneration = 0
let pendingExternalEditorSync: { generation: number; text: string } | null = null

function initialMeasureNumberKey(batchId: string | null): string {
  return `${initialMeasureNumberStorageKey}.${batchId || 'current'}`
}

function loadInitialMeasureNumber(batchId: string | null): number {
  const raw = Number.parseInt(localStorage.getItem(initialMeasureNumberKey(batchId)) || '', 10)
  return Number.isInteger(raw) && raw >= 1 ? raw : 1
}

watch(
  [
    jianpuText, liveCursorOffset, liveRenderEnabled, initialMeasureNumber,
    () => store.currentBatchId, () => settings.jianpuBreakBeamsAtBeat,
    () => currentLayoutConfig.value.jianpu_note_font, () => currentLayoutConfig.value.jianpu_note_weight,
    isViewingFinal,
  ],
  ([text, cursorOffset, enabled, initialNumber, documentId]) => {
    livePreview.update({
      documentId,
      enabled: enabled && !isViewingFinal.value,
      request: {
        jianpu_text: text,
        cursor_offset: cursorOffset,
        show_measure_numbers: false,
        initial_measure_number: initialNumber,
        jianpu_break_beams_at_beat: settings.jianpuBreakBeamsAtBeat,
        jianpu_note_font: currentLayoutConfig.value.jianpu_note_font,
        jianpu_note_weight: currentLayoutConfig.value.jianpu_note_weight,
      },
    })
  }, { flush: 'post', immediate: true },
)
function toggleLiveRender(): void {
  liveRenderEnabled.value = !liveRenderEnabled.value
}

watch(() => store.currentBatchId, (batchId) => {
  ocrEditedRenderIds.value = null
  isViewingFinal.value = false
  finalRenderPageIndex.value = loadRenderPageIndex(batchId) ?? 0
  liveCursorOffset.value = 0
  if (layoutEditorOpen.value) closeLayoutEditor()
  syntaxStore.clear()
  errorLine.value = -1
  // Boxes belong to the previous batch's render; keeping them would attach hot
  // zones to the wrong measures.
  cachedMeasureIndexes.clear()
  restoredMeasurePreviews.clear()
  measureIndex.value = { fileId: '', boxes: [] }
  const historyId = currentHistoryBatchId()
  measureJournal.value = historyId
    ? readMeasureJournal(historyId, store.currentBatchRenderPageFileIds, store.currentBatchJianpuText)
    : null
  initialMeasureNumber.value = loadInitialMeasureNumber(batchId)
  syntaxStore.schedule(jianpuText.value)
}, { immediate: true })
watch(initialMeasureNumber, (value) => {
  const normalized = typeof value === 'number' && Number.isInteger(value) && value >= 1
    ? value
    : 1
  if (value !== normalized) {
    initialMeasureNumber.value = normalized
    return
  }
  // 与当前批次已持久化的值一致说明是批次切换/初始化加载，不是用户修改，
  // 此时不能让已有渲染失效。
  const changed = loadInitialMeasureNumber(store.currentBatchId) !== normalized
  localStorage.setItem(
    initialMeasureNumberKey(store.currentBatchId),
    String(normalized),
  )
  if (changed) {
    store.setBatchRenderPageFileIds([])
    setFinalSvgFileIds([])
  }
})

watch(() => store.currentBatchJianpuText, (v) => {
  if (v !== jianpuText.value) {
    const generation = ++editorSyncGeneration
    pendingExternalEditorSync = { generation, text: v }
    jianpuText.value = v
  }
}, { immediate: true })
watch(jianpuText, (v, previous) => {
  const isInlineMeasureEdit = v === inlineMeasureEditText.value
  inlineMeasureEditText.value = null
  const isExternalSync = pendingExternalEditorSync?.text === v
  if (isExternalSync) {
    pendingExternalEditorSync = null
    if (measureJournal.value && measureJournal.value.text !== v) {
      clearMeasureJournal()
      store.setBatchRenderOutputStale(true)
      measureIndex.value = { fileId: '', boxes: [] }
    }
  }
  if (isExternalSync) pendingRekeyApplied.value = null
  const rekey = pendingRekeyApplied.value
  const isRekeySync = !!rekey
    && rekey.before === previous
    && rekey.after === v
  if (isRekeySync) pendingRekeyApplied.value = null
  if (store.currentBatchId && v !== store.currentBatchJianpuText) {
    const isUserEdit = !isExternalSync && !isRekeySync
    const shouldMarkDirty = !isExternalSync
    if (isRekeySync && rekey) {
      updateTextAnchorsAfterRekey(rekey)
    } else if (isUserEdit) {
      updateTextAnchorsAfterEdit(previous ?? '', v)
      for (const pageId of clearedTranscriptionPageIds(store.currentBatchPages, previous ?? '', v)) {
        store.markBatchJianpuPagePending(pageId)
      }
    }
    store.setBatchJianpuText(v, shouldMarkDirty)
    if ((isUserEdit || isRekeySync) && !isInlineMeasureEdit) {
      clearMeasureJournal()
      store.setBatchRenderPageFileIds([])
      setFinalSvgFileIds([])
    }
    errorLine.value = -1
  }
  if (isInlineMeasureEdit) void syntaxStore.validate(v)
  else syntaxStore.schedule(v)
}, { immediate: true })

function handleRekeyApplied(payload: RekeyAppliedPayload): void {
  pendingRekeyApplied.value = payload
}

watch(() => settings.jianpuMeasureDurationCheck, () => {
  syntaxStore.schedule(jianpuText.value)
})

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
    flashCurrentPageSection(t('convert.log.sourceSwitchPage'))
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

function resolveMissingFileId(msg: string): string | null {
  const match = msg.match(/文件不存在[:：]\s*([A-Za-z0-9_-]+)/)
  return match?.[1] ?? null
}

function handleMissingMusicxml(errorMessage: string): string {
  const missingId = resolveMissingFileId(errorMessage)
  if (!missingId || missingId !== store.musicxmlFileId) return errorMessage
  store.setMusicxml('', '')
  setFinalSvgFileIds([])
  return t('convert.message.musicxmlStale')
}

function extractErrorLineFromMessage(msg: string): number {
  const lineMatch = msg.match(/第\s*(\d+)\s*行/)
  if (!lineMatch) return -1
  const sectionLine = Number(lineMatch[1])

  const sections = parseJianpuPageSections(jianpuText.value)
  if (sections.length === 1 && sections[0].markerLineIndex < 0) {
    return sectionLine - 1
  }

  const pageMatch = msg.match(/第\s*(\d+)\s*页/)
  if (pageMatch) {
    const pageNumber = Number(pageMatch[1])
    const section = sections.find((s) => s.pageIndex === pageNumber - 1)
      ?? sections[pageNumber - 1]
    if (section) {
      const L = section.markerLineIndex
      if (L < 0) return sectionLine - 1
      if (section.pageIndex === 0 && L > 0) {
        return sectionLine <= L ? sectionLine - 1 : sectionLine
      }
      return L + sectionLine
    }
  }

  for (let i = 0; i < sections.length; i++) {
    const section = sections[i]
    if (!section.body.trim()) continue
    const bodyLineCount = section.body.split('\n').length
    if (sectionLine <= bodyLineCount) {
      const L = section.markerLineIndex
      if (L < 0) return sectionLine - 1
      if (i === 0 && L > 0) {
        return sectionLine <= L ? sectionLine - 1 : sectionLine
      }
      return L + sectionLine
    }
  }

  return sectionLine - 1
}

function isSyntaxValidationError(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'jianpu_syntax'
}

function isMeasureCountValidationError(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'jianpu_measure_count'
}

function handleJianpuOutputBlocked(action: ConvertAction, error: unknown): boolean {
  if (isMeasureCountValidationError(error)) {
    const detail = error instanceof Error ? error.message : String(error)
    const label = actionLabel(action)
    errorLine.value = -1
    log.addError(t('convert.message.measureCountBlockLog', { action: label, detail }))
    message.error(t('convert.message.measureCountBlockMsg', { action: label, detail }))
    return true
  }
  if (!isSyntaxValidationError(error)) return false
  const raw = error instanceof Error ? error.message : String(error)
  errorLine.value = extractErrorLineFromMessage(raw)
  const label = actionLabel(action)
  log.addError(t('convert.message.syntaxBlockLog', { action: label }))
  message.error(t('convert.message.syntaxBlockMsg', { action: label }))
  return true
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

function mergePendingRecognitionResults(): void {
  const pendingIds = new Set(store.currentBatchJianpuPendingPageIds)
  if (!pendingIds.size) return
  let merged = jianpuText.value
  store.currentBatchPages.forEach((page, pageIndex) => {
    if (!pendingIds.has(page.id)) return
    merged = replaceJianpuSectionBody(merged, pageIndex, page.jianpuText, page)
  })
  store.setBatchJianpuText(merged, true)
  store.clearBatchJianpuPendingPages()
  store.setBatchRenderPageFileIds([])
  setFinalSvgFileIds([])
  message.success(t('convert.editor.merged', { count: pendingIds.size }))
}

function rejectPendingRecognitionResults(): void {
  const batchId = store.currentBatchId
  const count = store.currentBatchJianpuPendingPageIds.length
  if (!batchId || !count || store.isBusy || layoutEditorOpen.value) return
  // Reuse the batch save cycle so the current score is kept and the pending IDs
  // are cleared in history when the user saves the decision.
  store.setBatchJianpuText(store.currentBatchJianpuText, true, batchId)
  store.clearBatchJianpuPendingPages(batchId)
  message.success(t('convert.editor.recognitionRejected', { count }))
}

async function resetAll(): Promise<void> {
  if (!(await confirmDiscardUnsaved('reset'))) return
  store.setBusy(true)
  try {
    if (editMode.value) cancelEditMode()
    deletedEntityIds.value = new Set()
    candidateSelections.value = {}

    await ensureCurrentMusicXml()
    const result = await requireData(convertApi.musicxmlToJianpu({
      musicxml_file_id: store.musicxmlFileId,
      preceding_pages: precedingMusicXmlPages(
        store.currentBatchPages, jianpuText.value, Math.max(0, currentBatchLocalIndex.value),
      ),
      target_key: settings.targetKey,
      accidental_mode: settings.accidentalMode,
      polyphony_mode: settings.polyphonyMode,
    }))
    const split = splitJianpuAndOcr(result.jianpu_text)
    const pageIndex = Math.max(0, currentBatchLocalIndex.value)
    const resetJianpuText = ensureRecognizedPageTempoHeader(
      split.jianpuText,
      pageIndex,
    )
    const alignment = reconcileTextAnchors(
      result.jianpu_text,
      resetJianpuText,
      result.text_anchors ?? [],
    )
    const textAnchorBaselineAnchors = alignment.reconciled
      ? alignment.anchors
      : (result.text_anchors ?? []).map((anchor) => ({ ...anchor, valid: false }))
    const page = store.currentPage
    if (page) {
      const pagePatch: Partial<TaskPage> = {
        jianpuText: resetJianpuText,
        jianpuDirty: false,
        ocrText: '',
        textAttachments: [],
        textAnchors: textAnchorBaselineAnchors.map((anchor) => ({ ...anchor })),
        textAnchorBaselineText: resetJianpuText,
        textAnchorBaselineAnchors,
        textHash: await hashJianpuText(resetJianpuText),
        workingMusicxml: store.originalMusicxml,
        deletedSourceIds: [],
        recognitionCandidateSelections: {},
      }
      const nextBatchText = ensureRecognizedTempoHeader(
        replaceJianpuSectionBody(
          jianpuText.value,
          pageIndex,
          resetJianpuText,
          { inputFileName: page.inputFileName },
        ),
      )
      if (page.batchId) {
        await workspacePersistence.saveBatch(store, page.batchId, 'reset', {
          pages: store.currentBatchPages.map((entry) =>
            entry.id === page.id ? { ...entry, ...pagePatch } : entry,
          ),
          jianpuText: nextBatchText,
          renderPageFileIds: [],
          renderPageOcrTexts: [],
          renderOutputStale: true,
          renderLayoutKey: '',
        })
      }
      store.patchPageById(page.id, pagePatch)
      store.setBatchJianpuText(nextBatchText, false)
    }
    store.setOcrText('')
    store.setBatchRenderPageFileIds([])
    store.setBatchRenderPageOcrTexts([], true)
    isViewingFinal.value = false
    setFinalSvgFileIds([])
    const resetWarnings = result.warnings ?? []
    for (const warning of resetWarnings) {
      log.addLog(warning, 'warn')
    }
    log.addLog(t('convert.message.resetLog'))
    message.success(t('convert.message.resetDone'))
  } catch (e: unknown) {
    const raw = e instanceof Error ? e.message : String(e)
    const msg = e instanceof ApiError ? handleMissingMusicxml(raw) : raw
    log.addError(t('convert.message.resetFailed', { msg }))
    message.error(msg)
  } finally {
    store.setBusy(false)
  }
}

async function saveJianpu(): Promise<boolean> {
  if (store.isBusy) return false
  store.setBusy(true)
  errorLine.value = -1
  try {
    if (!(await flushPendingEdits('persist'))) return false
    if (!canSaveCurrentPage.value) {
      message.warning(t('convert.message.nothingToSave'))
      return false
    }
    const batchId = store.currentBatchId
    if (!batchId) throw new Error(t('convert.message.noBatch'))
    const saved = await workspacePersistence.saveBatch(store, batchId)
    const journal = measureJournal.value
    if (store.currentBatchId === batchId && journal && journal.text === saved.jianpu_text
      && sameRenderFiles(journal.fileIds, saved.render_page_file_ids ?? [])) {
      saveMeasureJournal(saved.id, journal, 'saved')
    }
    if (saved.manual_jianpu_id) {
      log.addLog(t(saved.pages[0]?.musicxml_file_id
        ? 'convert.message.savedManualJianpu'
        : 'convert.message.savedManualJianpuDraft'))
    } else {
      log.addLog(t('convert.message.savedOmr'))
    }
    message.success(t('convert.message.saved'))
    return true
  } catch (e: unknown) {
    if (isRenderAborted(e)) return false
    const raw = e instanceof Error ? e.message : String(e)
    errorLine.value = extractErrorLineFromMessage(raw)
    log.addError(t('convert.message.saveFailed', { msg: raw }))
    message.error(raw)
    return false
  } finally {
    store.setBusy(false)
  }
}

function handleOcrTextUpdate(value: string): void {
  ocrEditedRenderIds.value = finalSvgFileIds.value
  store.setBatchRenderPageOcrText(finalRenderPageIndex.value, value, true)
}

interface TextAttachmentUpdate {
  sourcePageIndex: number
  sourceAttachmentId: string
  text?: string
  fontSize?: number
  offsetX?: number
  offsetY?: number
  deleted?: boolean
}

function handleTextAttachmentUpdate(update: TextAttachmentUpdate): void {
  const page = store.currentBatchPages[update.sourcePageIndex]
  if (!page) return
  const target = page.textAttachments.find(
    (attachment) => attachment.id === update.sourceAttachmentId,
  )
  if (!target) return

  const textAttachments = update.deleted
    ? page.textAttachments.filter((attachment) => attachment.id !== target.id)
    : page.textAttachments.map((attachment) => {
      if (attachment.id !== target.id) return attachment
      return {
        ...attachment,
        text: update.text ?? attachment.text,
        font_size: update.fontSize ?? attachment.font_size,
        anchor: {
          ...attachment.anchor,
          offset_x: update.offsetX ?? attachment.anchor.offset_x,
          offset_y: update.offsetY ?? attachment.anchor.offset_y,
        },
      }
    })
  store.patchPageById(page.id, { textAttachments })
  store.markBatchAttachmentUserEdited(page.batchId)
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

// loadBatch 会整页替换当前批次。切走前先保存仍有历史目标的编辑；没有本地批次
// 或历史目标已被删除时保留现场，等目标成功加载后再随工作区替换一起丢弃。
async function persistUnsavedBeforeReplace(action: ConvertAction): Promise<boolean> {
  store.setBusy(true)
  try {
    if (!(await flushPendingEdits('persist'))) return false
    if (!store.hasUnsavedChanges) return true
    const result = await workspacePersistence.saveAllUnsavedBatches(store, {
      mode: 'discard',
    })
    if (result.savedBatchIds.length) {
      log.addLog(t('convert.message.autoSaved', { action: actionLabel(action) }))
    }
    return true
  } catch (e: unknown) {
    if (isRenderAborted(e)) return false
    const msg = e instanceof Error ? e.message : String(e)
    log.addError(t('convert.message.autoSaveFailedLog', { action: actionLabel(action), msg }))
    message.error(t('convert.message.autoSaveFailedMsg', { action: actionLabel(action), msg }))
    return false
  } finally {
    store.setBusy(false)
  }
}

onUnmounted(() => {
  if (layoutEditorOpen.value) closeLayoutEditor()
  layoutPreview.dispose()
  livePreview.dispose()
  navigationController?.abort()
  diagnosticLocateController?.abort()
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
