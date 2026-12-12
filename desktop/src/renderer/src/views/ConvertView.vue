<template>
  <div class="workspace">
    <div :class="['ws-history', { open: historyOpen }]">
      <div class="ws-hist-head">
        <div class="ws-hist-heading">
          <span class="ws-hist-title">{{ t('convert.history.title') }}</span>
          <span
            v-if="historyTotal !== null"
            class="ws-hist-total"
          >{{ t('convert.history.total', { count: historyTotal }) }}</span>
        </div>
        <div class="ws-hist-actions">
          <n-button
            size="tiny"
            quaternary
            :loading="histLoading"
            @click="loadHistory()"
          >
            <template #icon>
              <n-icon size="14">
                <RefreshOutline />
              </n-icon>
            </template>
          </n-button>
          <n-popconfirm
            :show-icon="false"
            @positive-click="handleDeleteAll"
          >
            <template #trigger>
              <n-button
                size="tiny"
                quaternary
                type="error"
                :disabled="!histBatches.length"
              >
                <template #icon>
                  <n-icon size="14">
                    <TrashOutline />
                  </n-icon>
                </template>
              </n-button>
            </template>
            {{ t('convert.history.confirmDeleteAll') }}
          </n-popconfirm>
        </div>
      </div>
      <div
        class="ws-hist-body"
        @click.capture="handleHistoryBatchSecondClick"
        @scroll.passive="onHistoryScroll"
      >
        <div
          v-if="!histLoading && !histBatches.length"
          class="hist-empty"
        >
          <span>{{ t('convert.history.empty') }}</span>
        </div>
        <div
          v-for="batch in histBatches"
          :key="batch.id"
          class="hist-batch"
        >
          <div
            class="hist-batch-head"
            @click="toggleBatchExpand(batch.id)"
          >
            <span :class="['hist-dot', historyStatusClass(batch.status)]" />
            <input
              v-if="isHistoryRenaming('batch', batch.id)"
              :ref="setHistoryRenameInput"
              v-model="historyRenameText"
              class="hist-name-input"
              :aria-label="t('convert.history.renameBatch')"
              :readonly="historyRenameSaving"
              spellcheck="false"
              @click.stop
              @dblclick.stop
              @keydown="handleHistoryRenameKey"
              @blur="saveHistoryRename"
            >
            <button
              v-else
              class="hist-name-control hist-batch-name"
              type="button"
              :title="historyBatchName(batch)"
              aria-keyshortcuts="F2"
              @click.stop="handleHistoryBatchNameClick($event, batch)"
              @dblclick.stop.prevent="openHistoryRename('batch', batch.id, historyBatchName(batch))"
              @keydown.f2.stop.prevent="openHistoryRename('batch', batch.id, historyBatchName(batch))"
            >
              {{ historyBatchName(batch) }}
            </button>
            <n-popconfirm
              :show-icon="false"
              @positive-click="handleDeleteBatch(batch.id)"
            >
              <template #trigger>
                <button
                  class="hist-delete"
                  type="button"
                  :title="t('convert.history.deleteTitle')"
                  @click.stop="cancelHistoryNameClick"
                >
                  <n-icon size="12">
                    <TrashOutline />
                  </n-icon>
                </button>
              </template>
              {{ t('convert.history.confirmDeleteBatch') }}
            </n-popconfirm>
            <n-icon
              size="12"
              class="hist-expand-icon"
              :class="{ rotated: expandedBatchId === batch.id }"
            >
              <ChevronForwardOutline />
            </n-icon>
          </div>
          <div class="hist-batch-meta">
            <span>{{ formatTime(batch.created_at) }}</span>
            <template v-if="batch.page_count > 1">
              <span aria-hidden="true">·</span>
              <span>{{ t('convert.history.pageCount', { count: batch.page_count }) }}</span>
            </template>
            <span aria-hidden="true">·</span>
            <span>{{ historySourceLabel(batch) }}</span>
          </div>
          <div
            v-if="expandedBatchId === batch.id"
            class="hist-pages"
          >
            <div
              v-if="loadingBatchId === batch.id"
              class="hist-loading"
            >
              {{ t('convert.history.loading') }}
            </div>
            <div
              v-for="(page, pi) in expandedPages"
              :key="page.id"
              :class="['hist-page-item', {
                'hist-page-dragging': draggedPageIndex === pi,
                'hist-page-drag-over': dragOverIndex === pi && draggedPageIndex !== null && draggedPageIndex !== pi,
                'hist-page-opening': pendingHistoryPageId === page.id,
              }]"
              :draggable="canReorderBatch && !isHistoryRenaming('page', page.id)"
              :aria-busy="pendingHistoryPageId === page.id"
              :title="page.error_message.map(present).join(' · ')"
              @click="handleHistoryPageClick(page)"
              @dragstart="canReorderBatch ? handlePageDragStart($event, pi) : undefined"
              @dragover.prevent="canReorderBatch ? handlePageDragOver(pi) : undefined"
              @drop.prevent="canReorderBatch ? handlePageDrop(pi) : undefined"
              @dragend="handlePageDragEnd"
            >
              <span :class="['hist-dot small', historyStatusClass(page.status)]" />
              <input
                v-if="isHistoryRenaming('page', page.id)"
                :ref="setHistoryRenameInput"
                v-model="historyRenameText"
                class="hist-name-input"
                :aria-label="t('convert.history.renamePage')"
                :readonly="historyRenameSaving"
                spellcheck="false"
                @click.stop
                @dblclick.stop
                @keydown="handleHistoryRenameKey"
                @blur="saveHistoryRename"
              >
              <button
                v-else
                class="hist-name-control hist-page-name"
                type="button"
                :title="historyPageName(page, pi)"
                aria-keyshortcuts="F2"
                @click.stop="handleHistoryPageNameClick($event, page)"
                @dblclick.stop.prevent="renameHistoryPage(page, historyPageName(page, pi))"
                @keydown.f2.stop.prevent="renameHistoryPage(page, historyPageName(page, pi))"
              >
                {{ historyPageName(page, pi) }}
              </button>
              <span
                v-if="page.status === 'unrecognized'"
                class="hist-unrecognized-label"
              >{{ t('convert.history.unrecognized') }}</span>
            </div>
          </div>
        </div>
        <div v-if="historyHasMore" class="hist-pagination">
          <n-button
            size="tiny"
            quaternary
            :loading="historyLoadingMore"
            :disabled="historyListPending"
            @click="loadMoreHistory"
          >
            {{ t('convert.history.loadMore') }}
          </n-button>
        </div>
      </div>
    </div>

    <div class="ws-main" :style="{ '--workspace-left-width': `${workspaceLeftRatio}%` }">
      <div class="ws-toolbar">
        <div class="ws-toolbar-left">
          <button
            class="ws-toolbar-icon hist-toggle"
            :disabled="layoutEditorOpen"
            :title="t('convert.history.toggleTitle')"
            @click="toggleHistory"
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
            <button
              class="ws-export-action"
              type="button"
              :aria-busy="store.isBusy"
              :disabled="store.isBusy || !canRenderCurrentScore || layoutEditorOpen || isRenderingFinal"
              @click="exportScore"
            >
              <n-spin
                v-if="store.isBusy"
                :size="17"
                stroke="currentColor"
              />
              <svg
                v-else
                class="ws-command-icon"
                viewBox="0 0 16 16"
                aria-hidden="true"
              >
                <path d="M8 2v7m-2.5-2.5L8 9l2.5-2.5M2.5 9v4h11V9" />
              </svg>
              {{ t('convert.toolbar.export') }} {{ exportFormats[exportFormat] }}
            </button>
            <n-dropdown
              v-model:show="exportMenuOpen"
              trigger="click"
              placement="bottom-end"
              :options="formatOptions"
              :value="exportFormat"
              :disabled="layoutEditorOpen"
              @select="exportFormat = $event"
            >
              <button
                class="ws-export-format"
                type="button"
                aria-haspopup="menu"
                :aria-expanded="exportMenuOpen"
                :aria-label="t('convert.toolbar.exportFormat')"
                :title="t('convert.toolbar.exportFormat')"
                :disabled="layoutEditorOpen"
              >
                <svg
                  class="ws-command-icon"
                  viewBox="0 0 16 16"
                  aria-hidden="true"
                >
                  <path d="m3 6 5 5 5-5" />
                </svg>
              </button>
            </n-dropdown>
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
import { computed, ref, shallowRef, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { useWorkspaceStore } from '../stores/workspace'
import { recognitionEventActive, useRecognitionStore } from '../stores/recognition'
import { useSettingsStore } from '../stores/settings'
import {
  isRenderLayoutStale,
  cloneJianpuLayoutConfig,
  jianpuLayoutConfigKey,
  resolveJianpuLayoutConfig,
  type JianpuLayoutConfig,
} from '../utils/jianpuLayout'
import { useLogStore } from '../stores/log'
import { useSyntaxDiagnosticsStore } from '../stores/syntaxDiagnostics'
import { convertApi } from '../api/convert'
import { correctApi } from '../api/correct'
import { usePublicationRender } from '../composables/usePublicationRender'
import { downloadBlob, exportApi } from '../api/export'
import { historyApi } from '../api/history'
import { ApiError, fetchFileBlob, requireData } from '../api/client'
import { syntaxApi } from '../api/syntax'
import { filesApi } from '../api/files'
import { renderApi, type MeasureEditBox, type PageNavigation } from '../api/render'
import { diagnosticMeasure, diagnosticMeasureSource } from '../utils/diagnosticMeasure'
import {
  isPitchOnlyMeasureEdit,
  measureBoxKey,
  readMeasureJournal,
  rebaseMeasureBox,
  sameRenderFiles,
  saveMeasureJournal,
  type MeasureJournal,
} from '../utils/measureEdits'
import type { BatchMeasurePreviewResponse } from '../models/contracts'
import type {
  BatchRenderRequest,
  BatchRenderResponse,
  CorrectableEntityDTO,
  HistoryBatchListItem,
  HistoryBatch,
  HistoryPage,
  JianpuSnapshotItem,
  PublicationMeasureEdit,
  RenderPageMeasureBox,
  RenderPageOcrText,
  SheetEntitiesDTO,
} from '../models/types'
import type { TaskPage, TaskPageStatus } from '../stores/workspace'
import JianpuEditor from '../components/JianpuEditor.vue'
import JianpuPlayer from '../components/JianpuPlayer.vue'
import { emptyPlaybackHighlight, type PlaybackHighlight } from '../utils/midiSourceMap'
import type { SyntaxDiagnostic } from '../models/types'
import OriginalPreview from '../components/OriginalPreview.vue'
import MarkerInspector from '../components/MarkerInspector.vue'
import PublicationPreview from '../components/PublicationPreview.vue'
import LiveJianpuPreview from '../components/LiveJianpuPreview.vue'
import BatchJianpuLayoutEditor from '../components/BatchJianpuLayoutEditor.vue'
import { useLiveJianpuPreview } from '../composables/useLiveJianpuPreview'
import { useBatchLayoutPreview } from '../composables/useBatchLayoutPreview'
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
  restoreJianpuPageText,
  serializeJianpuPageSections,
} from '../utils/jianpuPageSections'
import {
  hashJianpuText,
  hasJianpuTextEdits,
  preserveEditedJianpuText,
} from '../utils/jianpuTextState'
import { liveRecognitionTaskPatch } from '../utils/liveRecognitionState'
import { createRequestEpoch } from '../utils/asyncCoordination'
import {
  reconcileRekeyedTextAnchors,
  reconcileTextAnchors,
  type RekeySpanMapping,
} from '../utils/textAnchorTracking'
import { playbackPage, type PlaybackRange } from '../utils/playbackNavigation'
import { candidateMatchesTag } from '../utils/shapeDescriptor'
import { type LayoutPagePreview } from '../utils/layoutPreview'
import { pageScopedEditorAnchors, sourceAnchorRange } from '../utils/sourceAnchorSelection'
import { transposeOctave } from '../utils/jianpuTranspose'
import {
  buildBatchRenderRequests,
  renderPageOcrTextsForRequest,
  renderResponsePageIds,
  renderResponsePageOcrTexts,
} from '../utils/batchRender'
import { isPreviewableHistoryFile } from '../utils/historyPageState'
import {
  listenHistoryPagePatched,
  listenHistoryUpdated,
  notifyHistoryUpdated,
  type HistoryPagePatchDetail,
} from '../utils/historyEvents'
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
  TrashOutline,
} from '@vicons/ionicons5'
import { NButton, NDropdown, NPopover, NIcon, NModal, NPopconfirm, NSpin, useMessage } from 'naive-ui'
import { t, present } from '../i18n'
import { notice, errorNotice, type LocalizedMessage } from '../i18n/notice'

const store = useWorkspaceStore()
const settings = useSettingsStore()
const publicationRender = usePublicationRender()
const livePreview = useLiveJianpuPreview()
const { svg: livePreviewSvg, error: livePreviewError, warnings: livePreviewWarnings, loading: livePreviewLoading } = livePreview
const liveRenderEnabled = ref(true)
// The paper render is the primary view; whole-document source is secondary.
// Measure-level editing lives on the paper itself, so there is no third mode.
async function showRenderView(): Promise<void> {
  if (isRenderingFinal.value || store.isBusy) return
  const batchId = store.currentBatchId
  if (!(await flushPendingEdits('preview')) || batchId !== store.currentBatchId) return
  activateRenderView()
}

function activateRenderView(): void {
  if (!isViewingFinal.value) lastPreviewRenderRevision = null
  setFinalSvgFileIds(store.currentBatchRenderPageFileIds)
  finalRenderPageIndex.value = Math.min(
    loadRenderPageIndex(store.currentBatchId) ?? 0,
    Math.max(0, finalSvgFileIds.value.length - 1),
  )
  isViewingFinal.value = true
}

async function stepFinalRenderPage(direction: number): Promise<void> {
  const batchId = store.currentBatchId
  if (!(await flushPendingEdits('preview')) || batchId !== store.currentBatchId) return
  finalRenderPageIndex.value = Math.min(finalSvgFileIds.value.length - 1, Math.max(0, finalRenderPageIndex.value + direction))
}

function hasPendingMeasureEdit(): boolean {
  return svgPreviewRef.value?.hasPendingMeasureEdit() ?? false
}

async function showSourceView(): Promise<void> {
  if (!isViewingFinal.value) return
  const batchId = store.currentBatchId
  if (await flushPendingEdits('preview') && batchId === store.currentBatchId) isViewingFinal.value = false
}
const WORKSPACE_PANE_MIN = 40
const WORKSPACE_PANE_MAX = 100 - WORKSPACE_PANE_MIN
const WORKSPACE_CENTER_RATIO = 50
const WORKSPACE_CENTER_SNAP_PX = 20
const WORKSPACE_CENTER_GUIDE_PX = 40
const WORKSPACE_RATIO_KEY = 'score-trans.workspace-left-ratio'
const savedWorkspaceRatio = Number(localStorage.getItem(WORKSPACE_RATIO_KEY) ?? WORKSPACE_CENTER_RATIO)
const workspaceLeftRatio = ref(
  Number.isFinite(savedWorkspaceRatio) ? clampWorkspaceRatio(savedWorkspaceRatio) : WORKSPACE_CENTER_RATIO,
)
const workspaceResize = ref<{ pointerId: number; grabOffset: number; showCenterGuide: boolean } | null>(null)
const liveEditorRatio = ref(Number(localStorage.getItem("score-trans.live-editor-ratio") || 50))
// 加载文本时浏览器可能把文本框光标移到末尾，预览仍从首小节开始。
const liveCursorOffset = ref(0)
let liveResizeStart: { y: number; ratio: number; height: number } | null = null
const log = useLogStore()
const syntaxStore = useSyntaxDiagnosticsStore()
const message = useMessage()
const historyRenameTarget = ref<{ kind: 'batch' | 'page'; id: number; initialName: string } | null>(null)
const historyRenameText = ref('')
const historyRenameSaving = ref(false)
const historyRenameInput = ref<HTMLInputElement | null>(null)
const HISTORY_NAME_CLICK_DELAY = 500
interface HistoryPageNameClick {
  pageId: number
  previousBatchId: string | null
  previousPageId: string | null
  previousRestoredPages: Map<number, HistoryPage>
  wasViewingFinal: boolean
  previousRenderPageIndex: number
  selection: number
  deferred: boolean
  openedBatchId: string | null
  retainedBatchIds: string[]
  finishRestore: (() => void) | null
}
const pendingHistoryPageId = ref<number | null>(null)
let historyPageNameClick: HistoryPageNameClick | null = null
let historyNameClickTimer: ReturnType<typeof setTimeout> | undefined
let lastHistoryBatchNameClick: {
  batch: HistoryBatchListItem
  previousBatchId: number | null
  selection: number
  event: MouseEvent
} | null = null
const workspacePersistence = createWorkspacePersistence(historyApi, notifyHistoryUpdated)
const discardConfirmVisible = ref(false)
type DiscardAction = 'reset' | 'restore' | 'newJianpu'
const discardConfirmAction = ref<DiscardAction>('reset')
let discardConfirmResolver: ((value: boolean) => void) | null = null

type ConvertAction = 'reset' | 'restore' | 'export' | 'render'
const discardActionLabel = computed(() =>
  discardConfirmAction.value === 'reset'
    ? t('convert.discard.actionReset')
    : t('convert.discard.actionRestore'),
)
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
interface RekeyAppliedPayload {
  before: string
  after: string
  anchorMapping: RekeySpanMapping[] | null
}
const pendingRekeyApplied = ref<RekeyAppliedPayload | null>(null)
const editorTransposing = computed(() => jianpuEditorRef.value?.transposing ?? false)
const svgPreviewRef = ref<InstanceType<typeof PublicationPreview> | null>(null)
const selectedSourceId = ref('')
let jianpuToOriginalNavigationDepth = 0
let preserveEditorForSourcePageId: string | null = null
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
const currentLayoutConfig = computed(() => resolveJianpuLayoutConfig(
  settings.jianpuLayoutRequest,
  store.currentBatchLayoutOverride,
))
const currentLayoutKey = computed(() => jianpuLayoutConfigKey(currentLayoutConfig.value))
const layoutEditorOpen = ref(false)
const canStartNewJianpu = computed(() => !store.isBusy
  && !layoutEditorOpen.value && store.backgroundTaskCount === 0)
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
    ? renderResponsePageIds(preview.pages, preview.svg_file_id)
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
  ? jianpuLayoutConfigKey(layoutDraft.value)
  : '')
const layoutPreviewSuccessfulKey = computed(() => layoutPreviewSuccessfulRequest.value
  ? jianpuLayoutConfigKey(layoutPreviewSuccessfulRequest.value as JianpuLayoutConfig)
  : '')
const canApplyLayout = computed(() => {
  if (!layoutEditorOpen.value || !layoutDraft.value || layoutApplying.value) return false
  if (!layoutPreviewRequired.value) return true
  return !layoutPreviewLoading.value
    && !!layoutPreviewResponse.value
    && layoutPreviewSuccessfulKey.value === layoutDraftKey.value
})
const finalRenderPageOcrText = computed(() => store.currentBatchRenderPageOcrText(finalRenderPageIndex.value))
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
const isViewingFinal = ref(false)
const isRenderingFinal = ref(false)
let lastPreviewRenderRevision: string | null = null
let diagnosticLocateController: AbortController | null = null
let inlineMeasureEditText: string | null = null
const finalSvgFileIds = ref<string[]>(store.currentBatchRenderPageFileIds.length
  ? [...store.currentBatchRenderPageFileIds]
  : currentPageSvgIds())
const finalRenderPageIndex = ref(0)
const finalSvgFileId = computed(() => finalSvgFileIds.value[finalRenderPageIndex.value] ?? '')
const ocrEditedRenderIds = ref<readonly string[] | null>(null)
const previousEngineRender = ref<{ batchId: string | null; text: string } | null>(null)
const canDisplayFinalRender = computed(() => !store.currentBatchRenderOutputStale
  || !!measureJournal.value
  || (previousEngineRender.value?.batchId === store.currentBatchId
    && previousEngineRender.value?.text === jianpuText.value)
  || (ocrEditedRenderIds.value === finalSvgFileIds.value
    && store.currentBatchRenderPageFileIds[finalRenderPageIndex.value] === finalSvgFileId.value))

// The render page file id changes on every re-render, so key the zoom/pan
// state on the batch and page instead. Without this an edit commit resets the
// view, because the saved state was looked up under the new file id.
const finalRenderViewStateKey = computed(
  () => `final-render:${store.currentBatchId}:${finalRenderPageIndex.value}`,
)
const missingRenderIds = ref(new Set<string>())
const visibleRenderMissing = computed(() => missingRenderIds.value.has(finalSvgFileId.value))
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
      draft: change.text, key: change.box.key, beats: change.box.beats, beat_type: change.box.beat_type,
      break_beams_at_beat: settings.jianpuBreakBeamsAtBeat,
      jianpu_note_font: currentLayoutConfig.value.jianpu_note_font,
      jianpu_note_weight: currentLayoutConfig.value.jianpu_note_weight,
    }, controller.signal)
    if (!controller.signal.aborted && result.data?.svg) restoredMeasurePreviews.set(key, result.data.svg)
  }
  if (!controller.signal.aborted) previewRevision.value++
})
const requiresFinalRender = computed(() => !hasFreshRenderCache() || missingRenderIds.value.size > 0 || measureIndexUnavailable.value)
const showRenderPending = computed(() => canRenderCurrentScore.value && requiresFinalRender.value && !isRenderingFinal.value)

function automaticRenderRevision(): string | null {
  if (!isViewingFinal.value || layoutEditorOpen.value || settings.loading || store.isBusy
    || isRenderingFinal.value || !canRenderCurrentScore.value || !requiresFinalRender.value
    || svgPreviewRef.value?.isMeasureEditorOpen()) return null
  // Accepted edits already draw over the cached pages. The user chooses when to repaginate.
  if (activeMeasureJournal.value && !missingRenderIds.value.size) return null
  return renderInputRevision()
}

watch(automaticRenderRevision, (revision) => {
  // A failed request or a render with no editable measures must not loop.
  if (revision !== null && revision !== lastPreviewRenderRevision) void generateFinalPreview()
}, { flush: 'post' })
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
const initialMeasureNumber = ref(1)
const initialMeasureNumberStorageKey = 'score-trans.initial-measure-number'
const exportFormats = { pdf: 'PDF', png: 'PNG', mid: 'MIDI', musicxml: 'MusicXML' }
const formatOptions = Object.entries(exportFormats).map(([key, label]) => ({ key, label }))
const exportFormat = ref<keyof typeof exportFormats>('pdf')
const exportMenuOpen = ref(false)

const historyOpen = ref(false)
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
    : present(event.message)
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
const histBatches = ref<HistoryBatchListItem[]>([])
const HISTORY_PAGE_SIZE = 20
const histLoading = ref(false)
const historyTotal = ref<number | null>(null)
const historyHasMore = ref(false)
const historyListPending = ref(false)
const historyLoadingMore = ref(false)
const expandedBatchId = ref<number | null>(null)
const expandedPages = ref<HistoryPage[]>([])
const expandedBatchJianpuText = ref('')
const loadingBatchId = ref<number | null>(null)
const draggedPageIndex = ref<number | null>(null)
const dragOverIndex = ref<number | null>(null)
const isReordering = ref(false)
let stopHistoryUpdatedListener: (() => void) | null = null
let stopHistoryPagePatchedListener: (() => void) | null = null
let historyListRequestSeq = 0
const historyDetailEpoch = createRequestEpoch()
let expandedBatchDetail: HistoryBatch | null = null
let historyDetailVersion = 0
let restoreSelection = 0
let restoredPages = new Map<number, HistoryPage>()
let restoreCheckSeq = 0

const snapshotHistoryOpen = ref(false)
const snapshotList = ref<JianpuSnapshotItem[]>([])
const snapshotLoading = ref(false)
const canOpenSnapshotHistory = computed(() => currentHistoryBatchId() !== null)

const currentBatchLocalIndex = computed(() =>
  store.currentBatchPages.indexOf(store.currentPage!),
)
const canReorderBatch = computed(() => {
  if (expandedPages.value.length < 2) return false
  if (loadingBatchId.value !== null || isReordering.value) return false
  return !expandedPages.value.some((page) =>
    page.status === 'pending'
    || page.status === 'processing'
    || page.status === 'waiting',
  )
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

function clampWorkspaceRatio(ratio: number): number {
  return Math.max(WORKSPACE_PANE_MIN, Math.min(WORKSPACE_PANE_MAX, ratio))
}

function startWorkspaceResize(event: PointerEvent): void {
  if (event.button !== 0 || workspaceResize.value) return
  event.preventDefault()
  const divider = event.currentTarget as HTMLElement
  const { left, width } = divider.getBoundingClientRect()
  divider.setPointerCapture(event.pointerId)
  workspaceResize.value = {
    pointerId: event.pointerId,
    grabOffset: event.clientX - left - width / 2,
    showCenterGuide: false,
  }
}

function moveWorkspaceResize(event: PointerEvent): void {
  const drag = workspaceResize.value
  if (drag?.pointerId !== event.pointerId) return
  const layout = (event.currentTarget as HTMLElement).parentElement!
  const { left, width } = layout.getBoundingClientRect()
  const position = event.clientX - left - drag.grabOffset
  const center = width * WORKSPACE_CENTER_RATIO / 100
  const distanceFromCenter = Math.abs(position - center)
  drag.showCenterGuide = distanceFromCenter <= WORKSPACE_CENTER_GUIDE_PX
  workspaceLeftRatio.value = distanceFromCenter <= WORKSPACE_CENTER_SNAP_PX
    ? WORKSPACE_CENTER_RATIO
    : clampWorkspaceRatio(position / width * 100)
}

function finishWorkspaceResize(event: PointerEvent): void {
  if (workspaceResize.value?.pointerId !== event.pointerId) return
  workspaceResize.value = null
  localStorage.setItem(WORKSPACE_RATIO_KEY, String(workspaceLeftRatio.value))
}

function resizeWorkspaceWithKeyboard(event: KeyboardEvent): void {
  const step = 5
  let ratio: number
  switch (event.key) {
    case 'ArrowLeft': ratio = workspaceLeftRatio.value - step; break
    case 'ArrowRight': ratio = workspaceLeftRatio.value + step; break
    case 'Home': ratio = WORKSPACE_PANE_MIN; break
    case 'End': ratio = WORKSPACE_PANE_MAX; break
    default: return
  }
  event.preventDefault()
  workspaceLeftRatio.value = clampWorkspaceRatio(ratio)
  localStorage.setItem(WORKSPACE_RATIO_KEY, String(workspaceLeftRatio.value))
}

function startLiveResize(event: MouseEvent): void {
  event.preventDefault()
  const target = event.currentTarget as HTMLElement
  const parent = target.parentElement
  if (!parent) return
  liveResizeStart = { y: event.clientY, ratio: liveEditorRatio.value, height: parent.clientHeight }
  document.body.classList.add("live-resizing")
  const move = (e: MouseEvent) => { if (!liveResizeStart) return; const next = liveResizeStart.ratio + ((e.clientY-liveResizeStart.y)/liveResizeStart.height)*100; liveEditorRatio.value = Math.max(20, Math.min(80, next)) }
  const up = () => { localStorage.setItem("score-trans.live-editor-ratio", String(liveEditorRatio.value)); liveResizeStart=null; document.body.classList.remove("live-resizing"); window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up) }
  window.addEventListener("mousemove", move); window.addEventListener("mouseup", up)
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
  const isInlineMeasureEdit = v === inlineMeasureEditText
  inlineMeasureEditText = null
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

function updateTextAnchorsAfterEdit(previous: string, current: string): void {
  for (const [pageId, anchors] of textAnchorEdits(previous, current)) {
    store.patchPageById(pageId, { textAnchors: anchors })
  }
}

function textAnchorEdits(previous: string, current: string) {
  const updates = new Map<string, TaskPage['textAnchors']>()
  if (store.currentBatchId === null) return updates
  let previousSections
  let currentSections
  try {
    previousSections = parseJianpuPageSections(previous)
    currentSections = parseJianpuPageSections(current)
  } catch {
    store.currentBatchPages.forEach((page) => {
      updates.set(page.id, page.textAnchors.map((anchor) => ({ ...anchor, valid: false })))
    })
    return updates
  }
  store.currentBatchPages.forEach((page, index) => {
    const previousSection = previousSections.find((section) => section.pageIndex === index)
      ?? previousSections[index]
    const currentSection = currentSections.find((section) => section.pageIndex === index)
      ?? currentSections[index]
    if (!previousSection || !currentSection) {
      updates.set(page.id, page.textAnchors.map((anchor) => ({ ...anchor, valid: false })))
      return
    }
    if (!page.textAnchorBaselineAnchors.length) return
    if (previousSection.body === currentSection.body) return
    const update = reconcileTextAnchors(
      page.textAnchorBaselineText,
      currentSection.body,
      page.textAnchorBaselineAnchors,
      page.textAnchors,
    )
    updates.set(page.id, update.anchors)
  })
  return updates
}

function updateTextAnchorsAfterRekey(payload: RekeyAppliedPayload): void {
  if (store.currentBatchId === null) return
  const mappings = payload.anchorMapping
  if (!mappings?.length) {
    updateTextAnchorsAfterEdit(payload.before, payload.after)
    refreshRekeyBaselines(payload.after)
    return
  }

  let beforeSections
  let afterSections
  try {
    beforeSections = parseJianpuPageSections(payload.before)
    afterSections = parseJianpuPageSections(payload.after)
  } catch {
    updateTextAnchorsAfterEdit(payload.before, payload.after)
    refreshRekeyBaselines(payload.after)
    return
  }

  store.currentBatchPages.forEach((page, index) => {
    const beforeSection = beforeSections.find((section) => section.pageIndex === index)
      ?? beforeSections[index]
    const afterSection = afterSections.find((section) => section.pageIndex === index)
      ?? afterSections[index]
    if (!beforeSection || !afterSection) {
      store.patchPageById(page.id, {
        textAnchors: page.textAnchors.map((anchor) => ({ ...anchor, valid: false })),
      })
      return
    }

    const beforeOffset = jianpuPageSectionBodyOffset(
      payload.before,
      beforeSections,
      beforeSections.indexOf(beforeSection),
    )
    const afterOffset = jianpuPageSectionBodyOffset(
      payload.after,
      afterSections,
      afterSections.indexOf(afterSection),
    )
    const globalAnchors = page.textAnchors.map((anchor) => ({
      ...anchor,
      start_utf16: anchor.start_utf16 + beforeOffset,
      end_utf16: anchor.end_utf16 + beforeOffset,
    }))
    const update = reconcileRekeyedTextAnchors(globalAnchors, mappings)
    const localAnchors = update.anchors.map((anchor) => ({
      ...anchor,
      start_utf16: Math.max(0, anchor.start_utf16 - afterOffset),
      end_utf16: Math.max(0, anchor.end_utf16 - afterOffset),
    }))
    store.patchPageById(page.id, {
      textAnchors: localAnchors,
      textAnchorBaselineText: afterSection.body,
      textAnchorBaselineAnchors: localAnchors.map((anchor) => ({ ...anchor })),
    })
  })
}

function refreshRekeyBaselines(text: string): void {
  if (store.currentBatchId === null) return
  let sections
  try {
    sections = parseJianpuPageSections(text)
  } catch {
    return
  }
  store.currentBatchPages.forEach((page, index) => {
    const section = sections.find((item) => item.pageIndex === index) ?? sections[index]
    if (!section) return
    store.patchPageById(page.id, {
      textAnchorBaselineText: section.body,
      textAnchorBaselineAnchors: page.textAnchors.map((anchor) => ({ ...anchor })),
    })
  })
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
watch(() => store.currentPage?.id ?? '', () => {
  entityLoadController?.abort()
  entityLoadController = null
  loadingEntities.value = false
  editMode.value = false
  correctableSheet.value = null
  deletedEntityIds.value = new Set(store.currentPage?.deletedSourceIds ?? [])
}, { immediate: true })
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
  let result = await renderApi.measureEditIndex({ svg_file_id: fileId }, signal)
  if (!signal.aborted && result.data?.needs_source) {
    const batch = buildCurrentBatchRenderRequest(
      currentLayoutConfig.value, batchRenderSourcePages(), measureJournal.value?.baselineText ?? jianpuText.value,
    )
    result = await renderApi.measureEditIndex({ svg_file_id: fileId, batch }, signal)
  }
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


onMounted(() => {
  if (!settings.loaded) void settings.load()
  loadHistory()
  stopHistoryUpdatedListener = listenHistoryUpdated(() => {
    expandedBatchDetail = null
    historyDetailVersion++
    void loadHistory(false, { refreshExpanded: false })
  })
  stopHistoryPagePatchedListener = listenHistoryPagePatched(handleHistoryPagePatched)
})

onUnmounted(() => {
  cancelHistoryNameClick()
  if (layoutEditorOpen.value) closeLayoutEditor()
  layoutPreview.dispose()
  livePreview.dispose()
  navigationController?.abort()
  diagnosticLocateController?.abort()
  restoreSelection++
  settleDiscardConfirmation(false)
  stopHistoryUpdatedListener?.()
  stopHistoryUpdatedListener = null
  stopHistoryPagePatchedListener?.()
  stopHistoryPagePatchedListener = null
})

function toggleHistory() {
  cancelHistoryNameClick()
  lastHistoryBatchNameClick = null
  historyOpen.value = !historyOpen.value
  if (historyOpen.value) loadHistory(false, { refreshExpanded: false })
}

async function handleNewJianpu(): Promise<void> {
  if (!canStartNewJianpu.value || discardConfirmVisible.value) return
  const previousBatchId = store.currentBatchId
  restoreSelection++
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

async function loadHistory(
  showLoading = true,
  options: { refreshExpanded?: boolean } = {},
): Promise<void> {
  const seq = ++historyListRequestSeq
  const refreshExpanded = options.refreshExpanded ?? showLoading
  if (showLoading) {
    histLoading.value = true
  }
  historyListPending.value = true
  historyLoadingMore.value = false
  const limit = Math.max(HISTORY_PAGE_SIZE, histBatches.value.length)
  try {
    void historyApi.count().then(({ data }) => {
      if (seq === historyListRequestSeq) historyTotal.value = data
    })
    const batches = await requireData(historyApi.list(limit))
    if (seq !== historyListRequestSeq) return
    histBatches.value = batches
    historyHasMore.value = batches.length === limit
    syncExpandedBatchSummary()
    const openId = expandedBatchId.value
    if (openId !== null && refreshExpanded) {
      void refreshExpandedBatch(openId, { clear: false, showLoading: false })
    }
  } catch (e: unknown) {
    if (seq === historyListRequestSeq) {
      log.addError(notice('convert.history.loadFailed', { msg: errorNotice(e) }))
    }
  } finally {
    if (seq === historyListRequestSeq) {
      histLoading.value = false
      historyListPending.value = false
    }
  }
}

function onHistoryScroll(event: Event): void {
  const list = event.currentTarget as HTMLElement
  if (list.scrollHeight - list.clientHeight - list.scrollTop <= 1) void loadMoreHistory()
}

async function loadMoreHistory(): Promise<void> {
  const beforeId = histBatches.value.at(-1)?.id
  if (!historyHasMore.value || historyListPending.value || beforeId === undefined) return
  const seq = historyListRequestSeq
  historyListPending.value = true
  historyLoadingMore.value = true
  try {
    const batches = await requireData(historyApi.list(HISTORY_PAGE_SIZE, beforeId))
    if (seq !== historyListRequestSeq) return
    histBatches.value = [...histBatches.value, ...batches]
    historyHasMore.value = batches.length === HISTORY_PAGE_SIZE
  } catch (e: unknown) {
    if (seq === historyListRequestSeq) {
      const msg = errorNotice(e)
      log.addError(notice('convert.history.loadFailed', { msg }))
    }
  } finally {
    if (seq === historyListRequestSeq) {
      historyListPending.value = false
      historyLoadingMore.value = false
    }
  }
}

async function handleDeleteAll(): Promise<void> {
  await requireData(historyApi.deleteAll())
  store.markAllHistoryBatchesDeleted()
  recognitionTimeline.forgetBatch()
  historyListRequestSeq++
  histLoading.value = false
  historyListPending.value = false
  historyLoadingMore.value = false
  historyHasMore.value = false
  historyTotal.value = 0
  histBatches.value = []
  expandedBatchId.value = null
  expandedPages.value = []
  expandedBatchJianpuText.value = ''
  loadingBatchId.value = null
  historyDetailEpoch.invalidate()
  message.success(t('convert.history.cleared'))
}

async function handleDeleteBatch(batchId: number): Promise<void> {
  try {
    await requireData(historyApi.deleteOne(batchId))
    store.markHistoryBatchDeleted(batchId)
    recognitionTimeline.forgetBatch(batchId)
    histBatches.value = histBatches.value.filter((batch) => batch.id !== batchId)
    if (historyTotal.value !== null) historyTotal.value = Math.max(0, historyTotal.value - 1)
    if (expandedBatchId.value === batchId) {
      expandedBatchId.value = null
      expandedPages.value = []
      expandedBatchJianpuText.value = ''
      loadingBatchId.value = null
      historyDetailEpoch.invalidate()
    }
    void loadHistory(false)
    message.success(t('convert.history.deleted'))
  } catch (e: unknown) {
    const msg = errorNotice(e)
    log.addError(notice('convert.history.deleteFailed', { msg }))
    message.error(present(msg))
  }
}

async function toggleBatchExpand(batchId: number): Promise<void> {
  cancelHistoryNameClick()
  expandedBatchDetail = null
  restoreSelection++
  if (expandedBatchId.value === batchId) {
    expandedBatchId.value = null
    expandedPages.value = []
    expandedBatchJianpuText.value = ''
    loadingBatchId.value = null
    historyDetailEpoch.invalidate()
    return
  }
  expandedBatchId.value = batchId
  await refreshExpandedBatch(batchId, { clear: true, showLoading: true })
}

async function refreshExpandedBatch(
  batchId: number,
  options: { clear: boolean; showLoading: boolean },
): Promise<void> {
  const requestToken = historyDetailEpoch.begin()
  const version = historyDetailVersion
  if (options.clear) {
    expandedPages.value = []
  }
  if (options.showLoading) {
    loadingBatchId.value = batchId
  }
  try {
    const batch: HistoryBatch = await requireData(historyApi.get(batchId, false))
    if (historyDetailEpoch.isCurrent(requestToken) && expandedBatchId.value === batchId) {
      expandedBatchDetail = version === historyDetailVersion ? batch : null
      expandedPages.value = batch.pages
      expandedBatchJianpuText.value = batch.jianpu_text ?? ''
      syncExpandedBatchSummary(batchId)
    }
  } catch (e: unknown) {
    if (historyDetailEpoch.isCurrent(requestToken) && expandedBatchId.value === batchId) {
      log.addError(notice('convert.history.detailLoadFailed', { msg: errorNotice(e) }))
      expandedPages.value = []
    }
  } finally {
    if (historyDetailEpoch.isCurrent(requestToken) && loadingBatchId.value === batchId) {
      loadingBatchId.value = null
    }
  }
}

function handlePageDragStart(event: DragEvent, index: number): void {
  cancelHistoryNameClick()
  draggedPageIndex.value = index
  if (event.dataTransfer) {
    event.dataTransfer.effectAllowed = 'move'
    event.dataTransfer.setData('text/plain', String(index))
  }
}

function handlePageDragOver(index: number): void {
  dragOverIndex.value = index
}

function handlePageDrop(index: number): void {
  const from = draggedPageIndex.value
  draggedPageIndex.value = null
  dragOverIndex.value = null
  if (from === null || from === index) return
  void handleReorder(from, index)
}

function handlePageDragEnd(): void {
  draggedPageIndex.value = null
  dragOverIndex.value = null
}

async function handleReorder(fromIndex: number, toIndex: number): Promise<void> {
  const batchId = expandedBatchId.value
  if (!batchId) return

  const newPages = [...expandedPages.value]
  const [moved] = newPages.splice(fromIndex, 1)
  newPages.splice(toIndex, 0, moved)

  const pageSources = newPages.map((p) => ({
    inputFileName: p.input_file_name,
    jianpuText: p.jianpu_text,
  }))

  const restoredText = restoreJianpuPageText(expandedBatchJianpuText.value, pageSources)
  const sections = parseJianpuPageSections(restoredText)

  if (sections.length !== newPages.length) {
    message.error(t('convert.history.orderMismatch'))
    return
  }

  const [movedSection] = sections.splice(fromIndex, 1)
  sections.splice(toIndex, 0, movedSection)
  sections.forEach((section, i) => { section.pageIndex = i })

  const newBatchText = serializeJianpuPageSections(sections)
  const orderedPageIds = newPages.map((p) => p.id)
  const pageUpdates = sections.map((section) => ({
    jianpuText: section.body,
  }))

  isReordering.value = true
  try {
    const result = await requireData(historyApi.reorderPages(batchId, {
      jianpu_text: newBatchText,
      pages: orderedPageIds.map((pageId, i) => ({
        page_id: pageId,
        jianpu_text: pageUpdates[i]!.jianpuText,
      })),
    }))

    expandedBatchDetail = result
    expandedPages.value = result.pages
    expandedBatchJianpuText.value = result.jianpu_text ?? newBatchText
    store.reorderBatchPages(batchId, orderedPageIds, pageUpdates, newBatchText)
    message.success(t('convert.history.orderUpdated'))
  } catch (e: unknown) {
    const msg = errorNotice(e)
    log.addError(notice('convert.history.sortFailed', { msg }))
    message.error(t('convert.history.sortFailed', { msg }))
    await refreshExpandedBatch(batchId, { clear: false, showLoading: false })
  } finally {
    isReordering.value = false
  }
}

async function handleRestorePage(page: HistoryPage, click?: HistoryPageNameClick): Promise<void> {
  if (store.isBusy) {
    message.warning(t('convert.history.recognizingRestore'))
    return
  }

  const batchId = expandedBatchId.value
  if (!batchId) return

  const selection = ++restoreSelection
  if (click) click.selection = selection
  const previousWorkspace = store.currentBatchId
  const current = () => selection === restoreSelection && expandedBatchId.value === batchId
    && store.currentBatchId === previousWorkspace
  if (!click && !(await persistUnsavedBeforeReplace('restore'))) return
  if (!current()) return
  const revision = () => JSON.stringify(store.captureBatchChangeRevision(previousWorkspace))
  const captured = revision()

  let batch = expandedBatchDetail?.id === batchId ? expandedBatchDetail : null
  if (!batch) {
    try {
      batch = await fetchStableHistoryBatch(batchId)
    } catch (error: unknown) {
      if (current()) log.addError(notice('convert.history.refreshDetailFailed', {
        msg: errorNotice(error),
      }))
      return
    }
  }
  if (!batch || !current()) return
  if (revision() !== captured) {
    message.info(t('convert.history.updatingRetry'))
    return
  }
  if (click && (store.isBusy || needsConfirmedHistoryPageClick(batch.pages))) {
    if (historyPageNameClick === click) {
      click.deferred = true
      pendingHistoryPageId.value = page.id
    } else {
      await handleRestorePage(page)
    }
    return
  }

  const allPages = batch.pages
  const pageIndex = allPages.findIndex((entry) => entry.id === page.id)
  if (pageIndex < 0) return
  const engineChanged = !!batch.current_engine_version && batch.engine_version !== batch.current_engine_version
  const renderOutputStale = !!batch.render_output_stale || engineChanged
  const pendingHistoryPageIds = batch.pending_jianpu_page_ids ?? []

  restoredPages = new Map(allPages.map((entry) => [entry.id, entry]))
  const migratedPages = allPages.map((p) => {
    const split = splitJianpuAndOcr(p.jianpu_text || '')
    const hasTextAnchorBaseline = p.text_anchor_baseline_text !== undefined
      && p.text_anchor_baseline_anchors !== undefined
    return { page: p, split, jianpu: split.jianpuText, hasTextAnchorBaseline }
  })

  const preview = click && historyPageNameClick === click ? click : null
  const retainedBatchIds = store.loadBatch(
    migratedPages.map((r) => ({
      manualJianpu: !!batch.manual_jianpu_id,
      batchLabel: batch.display_name ?? undefined,
      inputFileName: r.page.input_file_name,
      inputFileId: r.page.input_file_id,
      originalFileName: isPreviewableHistoryFile(r.page.input_file_name) ? r.page.input_file_name : '',
      originalFileId: isPreviewableHistoryFile(r.page.input_file_name) ? r.page.input_file_id : '',
      sourceDocumentFileId: r.page.source_document_file_id ?? '',
      sourceDocumentName: r.page.source_document_name ?? '',
      sourcePageIndex: r.page.source_page_index ?? -1,
      sourceRotation: r.page.source_rotation ?? 0,
      historyPageId: r.page.id,
      historyBatchId: batchId,
      musicxmlFileId: r.page.musicxml_file_id,
      jianpuText: r.jianpu,
      ocrText: r.page.ocr_text || r.split.ocrText,
      svgFileId: r.page.svg_file_id,
      overlayFileId: r.page.overlay_file_id || r.page.overlay_svg_file_id || '',
      sourceMapFileId: r.page.source_map_file_id ?? '',
      textHash: r.page.text_hash ?? '',
      textAnchors: r.page.text_anchors ?? [],
      textAnchorBaselineText: r.hasTextAnchorBaseline
        ? r.page.text_anchor_baseline_text
        : r.jianpu,
      textAnchorBaselineAnchors: r.hasTextAnchorBaseline
        ? r.page.text_anchor_baseline_anchors
        : (r.page.text_anchors ?? []),
      textAttachments: r.page.text_attachments ?? [],
      svgFileIds: r.page.svg_file_id ? [r.page.svg_file_id] : [],
      taskId: r.page.task_id || '',
      status: r.page.status as TaskPageStatus,
      errorMessage: r.page.error_message,
      omrFileId: r.page.omr_file_id ?? '',
      originalMusicxml: r.page.original_musicxml ?? '',
      workingMusicxml: r.page.working_musicxml ?? '',
      deletedSourceIds: r.page.deleted_source_ids ?? [],
      recognitionCandidateSelections: r.page.recognition_candidate_selections ?? {},
      ...liveRecognitionTaskPatch(r.page.id, r.page.status),
    })),
    pageIndex,
    batch.render_page_file_ids ?? [],
    batch.jianpu_text || '',
    batch.render_page_ocr_texts || [],
    renderOutputStale,
    batch.render_layout_key ?? '',
    (batch.render_layout_override ?? null) as JianpuLayoutConfig | null,
    pendingHistoryPageIds,
    { retainPreviousBatches: !!preview },
  )
  const restoredBatchId = store.currentBatchId
  const layoutVersionChanged = engineChanged && !batch.render_output_stale
  const stillRestored = () => selection === restoreSelection && restoredBatchId === store.currentBatchId
  const flashRestoredPage = () => flashCurrentPageSection('convert.log.sourceHistoryRestore')
  const finishRestore = () => {
    if (!stillRestored()) return
    previousEngineRender.value = layoutVersionChanged
      ? { batchId: restoredBatchId, text: store.currentBatchJianpuText }
      : null
    if (!preview) flashRestoredPage()
    const restored = allPages[pageIndex]
    for (const reason of restored?.error_message ?? []) {
      log.addLog(notice('issue.historyEntry', { name: restored.input_file_name, reason }),
        restored.status === 'failed' ? 'error' : 'warn')
    }
    message.success(t('convert.history.restored', { count: allPages.length }))
  }
  isViewingFinal.value = false
  if (preview) {
    // Leave the first click reversible until the single-click timer has elapsed.
    preview.openedBatchId = restoredBatchId
    preview.retainedBatchIds = retainedBatchIds
    preview.finishRestore = finishRestore
    void nextTick(() => {
      if (historyPageNameClick === preview && stillRestored()) flashRestoredPage()
    })
    return
  }
  await nextTick()
  finishRestore()
}

async function fetchStableHistoryBatch(batchId: number): Promise<HistoryBatch | null> {
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const requestToken = historyDetailEpoch.begin()
    const batch = await requireData(historyApi.get(batchId, false))
    if (expandedBatchId.value !== batchId) return null
    if (historyDetailEpoch.isCurrent(requestToken)) {
      if (loadingBatchId.value === batchId) loadingBatchId.value = null
      expandedBatchDetail = batch
      expandedPages.value = batch.pages
      expandedBatchJianpuText.value = batch.jianpu_text ?? ''
      return batch
    }
  }
  message.info(t('convert.history.updatingRetry'))
  return null
}

watch(() => store.currentPage?.id, () => {
  restoreCheckSeq++
  const id = store.currentPage?.historyPageId
  const entry = id == null ? undefined : restoredPages.get(id)
  if (entry) void validateRestoredBatchFiles([entry])
}, { flush: 'post' })

async function validateRestoredBatchFiles(pages: HistoryPage[]): Promise<void> {
  const seq = ++restoreCheckSeq
  const fileIds = pages
    .flatMap((entry) => [
      entry.input_file_id,
      entry.source_document_file_id,
      entry.musicxml_file_id,
      entry.svg_file_id,
      entry.overlay_file_id,
      entry.source_map_file_id,
      entry.omr_file_id,
    ])
    .filter((id): id is string => Boolean(id))
  if (!fileIds.length) return

  try {
    const exists = await requireData(filesApi.existsMany(fileIds))
    if (seq !== restoreCheckSeq) return
    const warnings: LocalizedMessage[] = []
    for (const entry of pages) {
      const patch: Partial<TaskPage> = {}
      if (entry.input_file_id && !exists[entry.input_file_id]) {
        patch.inputFileId = ''
        patch.originalFileId = ''
        patch.originalFileName = ''
        warnings.push({ key: 'convert.history.fileInvalid', params: { filename: entry.input_file_name } })
      }
      if (entry.source_document_file_id && !exists[entry.source_document_file_id]) {
        patch.sourceDocumentFileId = ''
        patch.sourceDocumentName = ''
        patch.sourcePageIndex = -1
        patch.sourceRotation = 0
      }
      if (entry.musicxml_file_id && !exists[entry.musicxml_file_id]) {
        patch.musicxmlFileId = ''
        warnings.push({ key: 'convert.history.musicxmlInvalid', params: { filename: entry.input_file_name } })
      }
      if (entry.svg_file_id && !exists[entry.svg_file_id]) {
        patch.svgFileId = ''
        patch.svgFileIds = []
        warnings.push({ key: 'convert.history.svgInvalid', params: { filename: entry.input_file_name } })
      }
      if (entry.overlay_file_id && !exists[entry.overlay_file_id]) {
        patch.overlayFileId = ''
        warnings.push({ key: 'convert.history.overlayInvalid', params: { filename: entry.input_file_name } })
      }
      if (entry.source_map_file_id && !exists[entry.source_map_file_id]) {
        patch.sourceMapFileId = ''
        patch.textAnchors = []
        patch.deletedSourceIds = []
        warnings.push({ key: 'convert.history.clickmapInvalid', params: { filename: entry.input_file_name } })
      }
      if (entry.omr_file_id && !exists[entry.omr_file_id]) {
        patch.omrFileId = ''
        patch.deletedSourceIds = []
        warnings.push({ key: 'convert.history.omrInvalid', params: { filename: entry.input_file_name } })
      }
      if (Object.keys(patch).length) {
        store.patchPageByHistoryPageId(entry.id, patch)
      }
    }
    if (warnings.length) {
      log.addLog(notice('convert.history.partialInvalid', { warnings }), 'warn')
      message.warning(t('convert.history.partialInvalidMsg', { warnings }))
    }
  } catch (e: unknown) {
    if (seq === restoreCheckSeq) {
      log.addLog(notice('convert.history.validateFailed', { msg: errorNotice(e) }), 'warn')
    }
  }
}

function replaceExpandedHistoryPage(page: HistoryPage): void {
  const index = expandedPages.value.findIndex((entry) => entry.id === page.id)
  if (index < 0) return
  expandedPages.value = expandedPages.value.map((entry) => (
    entry.id === page.id ? page : entry
  ))
  syncExpandedBatchSummary()
}

function handleHistoryPagePatched(detail: HistoryPagePatchDetail): void {
  const batchId = store.pages.find((page) => page.historyPageId === detail.id)?.historyBatchId
  if (batchId != null && batchId !== expandedBatchId.value) return
  expandedBatchDetail = null
  historyDetailEpoch.invalidate()
  if (loadingBatchId.value === expandedBatchId.value) {
    loadingBatchId.value = null
  }
  applyExpandedHistoryPagePatch(detail.id, detail.patch)
}

function applyExpandedHistoryPagePatch(
  pageId: number,
  patch: HistoryPagePatchDetail['patch'],
): boolean {
  const page = expandedPages.value.find((entry) => entry.id === pageId)
  if (!page) return false
  replaceExpandedHistoryPage({ ...page, ...patch })
  return true
}

function syncExpandedBatchSummary(batchId = expandedBatchId.value): void {
  if (batchId === null || !expandedPages.value.length) return
  const status = batchStatus(expandedPages.value.map((page) => page.status))
  const firstFileName = expandedPages.value[0]?.input_file_name ?? ''
  histBatches.value = histBatches.value.map((batch) => (
    batch.id === batchId
      ? {
          ...batch,
          status,
          page_count: expandedPages.value.length,
          first_file_name: firstFileName || batch.first_file_name,
        }
      : batch
  ))
}

function historyBatchName(batch: HistoryBatchListItem): string {
  return batch.display_name || batch.first_file_name || t('convert.history.unknown')
}

function historyPageName(page: HistoryPage, index: number): string {
  return page.display_name || page.input_file_name || t('convert.history.pageN', { n: index + 1 })
}

function handleHistoryBatchNameClick(event: MouseEvent, batch: HistoryBatchListItem): void {
  const previousBatchId = expandedBatchId.value
  void toggleBatchExpand(batch.id)
  if (event.detail === 1) {
    lastHistoryBatchNameClick = { batch, previousBatchId, selection: restoreSelection, event }
  }
}

function handleHistoryBatchSecondClick(event: MouseEvent): void {
  const first = lastHistoryBatchNameClick
  lastHistoryBatchNameClick = null
  if (!first || event.detail === 0 || first.selection !== restoreSelection) return
  const expectedBatchId = first.previousBatchId === first.batch.id ? null : first.batch.id
  if (expandedBatchId.value !== expectedBatchId) return

  // Switching batches can move the clicked title when the previous batch collapses.
  const sameSpot = Math.abs(event.clientX - first.event.clientX) <= 4
    && Math.abs(event.clientY - first.event.clientY) <= 4
  const movedTitle = event.target !== first.event.target
    && event.timeStamp - first.event.timeStamp <= HISTORY_NAME_CLICK_DELAY
  if (!sameSpot || (event.detail < 2 && !movedTitle)) return

  event.preventDefault()
  event.stopPropagation()
  void toggleBatchExpand(first.previousBatchId ?? first.batch.id)
  void openHistoryRename('batch', first.batch.id, historyBatchName(first.batch))
}

function cancelHistoryNameClick(): void {
  if (historyNameClickTimer !== undefined) clearTimeout(historyNameClickTimer)
  historyNameClickTimer = undefined
  pendingHistoryPageId.value = null
  const click = historyPageNameClick
  historyPageNameClick = null
  if (click?.retainedBatchIds.length) store.releaseInactiveBatches(click.retainedBatchIds)
}

function needsConfirmedHistoryPageClick(pages: readonly HistoryPage[]): boolean {
  return store.hasUnsavedChanges || hasPendingMeasureEdit() || editorTransposing.value
    || layoutEditorOpen.value || editMode.value
    || store.backgroundTaskCount > 0 || store.activePageTaskCount > 0
    || pages.some((page) => page.status === 'processing' || page.status === 'pending' || page.status === 'waiting')
}

function handleHistoryPageNameClick(event: MouseEvent, page: HistoryPage): void {
  if (event.detail > 1) return
  cancelHistoryNameClick()
  if (event.detail === 0 || store.isBusy) {
    void handleRestorePage(page)
    return
  }

  const click: HistoryPageNameClick = {
    pageId: page.id,
    previousBatchId: store.currentBatchId,
    previousPageId: store.currentPage?.id ?? null,
    previousRestoredPages: restoredPages,
    wasViewingFinal: isViewingFinal.value,
    previousRenderPageIndex: finalRenderPageIndex.value,
    selection: restoreSelection,
    deferred: needsConfirmedHistoryPageClick(expandedPages.value),
    openedBatchId: null,
    retainedBatchIds: [],
    finishRestore: null,
  }
  historyPageNameClick = click
  historyNameClickTimer = setTimeout(() => {
    if (historyPageNameClick !== click) return
    cancelHistoryNameClick()
    if (click.deferred && click.selection === restoreSelection) {
      void handleRestorePage(page)
    } else {
      click.finishRestore?.()
    }
  }, HISTORY_NAME_CLICK_DELAY)

  if (click.deferred) {
    pendingHistoryPageId.value = page.id
  } else {
    void handleRestorePage(page, click)
  }
}

async function renameHistoryPage(page: HistoryPage, name: string): Promise<void> {
  const click = historyPageNameClick
  let restoredPreviousPage = false
  if (click?.pageId === page.id && click.selection === restoreSelection) {
    restoreSelection++
    if (click.openedBatchId !== null && store.currentBatchId === click.openedBatchId
      && !store.isBusy && !needsConfirmedHistoryPageClick([])) {
      restoredPages = click.previousRestoredPages
      if (click.previousBatchId === null) {
        store.discardCurrentBatch()
      } else {
        store.selectBatch(click.previousBatchId)
        if (click.previousPageId) store.selectPageById(click.previousPageId)
        store.releaseInactiveBatches([click.openedBatchId])
      }
      // Keep the other retained batches when the first click is being undone.
      historyPageNameClick = null
      restoredPreviousPage = true
    }
  }
  await openHistoryRename('page', page.id, name)
  if (restoredPreviousPage && click?.wasViewingFinal && store.currentBatchId === click.previousBatchId) {
    const ids = store.currentBatchRenderPageFileIds
    setFinalSvgFileIds(ids.length ? ids : currentPageSvgIds())
    finalRenderPageIndex.value = click.previousRenderPageIndex
    isViewingFinal.value = true
  }
}

function isHistoryRenaming(kind: 'batch' | 'page', id: number): boolean {
  const target = historyRenameTarget.value
  return target?.kind === kind && target.id === id
}

function setHistoryRenameInput(element: unknown): void {
  historyRenameInput.value = element instanceof HTMLInputElement ? element : null
}

async function openHistoryRename(kind: 'batch' | 'page', id: number, name: string): Promise<void> {
  const click = historyPageNameClick
  if (click && click.openedBatchId === null && click.selection === restoreSelection) {
    restoreSelection++
  }
  cancelHistoryNameClick()
  lastHistoryBatchNameClick = null
  if (isHistoryRenaming(kind, id) || historyRenameSaving.value || (kind === 'page' && isReordering.value)) return
  historyRenameText.value = name
  historyRenameTarget.value = { kind, id, initialName: name }
  await nextTick()
  if (!isHistoryRenaming(kind, id)) return
  historyRenameInput.value?.focus()
  historyRenameInput.value?.select()
}

function handleHistoryRenameKey(event: KeyboardEvent): void {
  if (event.isComposing) return
  if (event.key === 'Enter') {
    event.preventDefault()
    void saveHistoryRename()
  } else if (event.key === 'Escape') {
    event.preventDefault()
    if (!historyRenameSaving.value) historyRenameTarget.value = null
  }
}

async function saveHistoryRename(): Promise<void> {
  const target = historyRenameTarget.value
  if (!target || historyRenameSaving.value) return
  const name = historyRenameText.value.trim()
  if (name === target.initialName.trim()) {
    historyRenameTarget.value = null
    return
  }
  historyRenameSaving.value = true
  try {
    const rename = target.kind === 'batch' ? historyApi.renameBatch : historyApi.renamePage
    const { display_name } = await requireData(rename(target.id, { display_name: name || null }))
    if (target.kind === 'batch') {
      if (display_name) {
        for (const page of store.pages) {
          if (page.historyBatchId === target.id) store.patchPageById(page.id, { batchLabel: display_name })
        }
      }
      histBatches.value = histBatches.value.map((batch) => (
        batch.id === target.id ? { ...batch, display_name } : batch
      ))
      if (expandedBatchDetail?.id === target.id) {
        expandedBatchDetail = { ...expandedBatchDetail, display_name }
      }
      if (historyListPending.value) void loadHistory(false, { refreshExpanded: false })
    } else {
      handleHistoryPagePatched({ id: target.id, patch: { display_name } })
    }
    historyRenameTarget.value = null
  } catch (error: unknown) {
    const detail = error instanceof Error ? error.message : String(error)
    message.error(t('convert.history.renameFailed', { msg: detail }))
  } finally {
    historyRenameSaving.value = false
  }
}

function historySourceLabel(batch: HistoryBatchListItem): string {
  return batch.source_types?.map((type) => t(`convert.history.sourceTypes.${type}`)).join(' / ')
    || t('convert.history.sourceTypes.unknown')
}

function batchStatus(statuses: string[]): string {
  if (statuses.some((status) => status === 'failed')) return 'failed'
  if (statuses.some((status) => status === 'processing' || status === 'pending')) return 'processing'
  if (statuses.some((status) => status === 'waiting' || status === 'transcription_pending')) return 'waiting'
  return 'completed'
}

function formatTime(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso.replace(' ', 'T'))
  if (isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

function historyStatusClass(status: string): string {
  if (status === 'completed') return 'ok'
  if (status === 'processing' || status === 'pending' || status === 'waiting' || status === 'transcription_pending') return 'processing'
  if (status === 'unrecognized') return 'unrecognized'
  return 'err'
}

async function handleHistoryPageClick(page: HistoryPage): Promise<void> {
  cancelHistoryNameClick()
  await handleRestorePage(page)
}

function handleMissingMusicxml(error: unknown): LocalizedMessage {
  const item = errorNotice(error)
  if (item.key !== 'issue.fileId' || item.params?.id !== store.musicxmlFileId) return item
  store.setMusicxml('', '')
  setFinalSvgFileIds([])
  return { key: 'convert.message.musicxmlStale' }
}

function extractErrorLine(error: unknown): number {
  const params = errorNotice(error).params
  const sectionLine = Number(params?.line)
  if (!Number.isInteger(sectionLine) || sectionLine < 1) return -1

  const sections = parseJianpuPageSections(jianpuText.value)
  if (sections.length === 1 && sections[0].markerLineIndex < 0) {
    return sectionLine - 1
  }

  const pageNumber = Number(params?.sourcePage)
  if (Number.isInteger(pageNumber) && pageNumber > 0) {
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
    const detail = errorNotice(error)
    const label = { key: `convert.action.${action}` }
    errorLine.value = -1
    log.addError(notice('convert.message.measureCountBlockLog', { action: label, detail }))
    message.error(t('convert.message.measureCountBlockMsg', { action: label, detail }))
    return true
  }
  if (!isSyntaxValidationError(error)) return false
  errorLine.value = extractErrorLine(error)
  const label = { key: `convert.action.${action}` }
  log.addError(notice('convert.message.syntaxBlockLog', { action: label }))
  message.error(t('convert.message.syntaxBlockMsg', { action: label }))
  return true
}

async function exportScore(): Promise<void> {
  if (store.isBusy || isRenderingFinal.value) return
  // Reserve this export before an asynchronous transpose or measure edit can yield.
  const format = exportFormat.value
  const batchId = store.currentBatchId
  store.setBusy(true)
  errorLine.value = -1
  try {
    if (!(await flushPendingEdits()) || store.currentBatchId !== batchId) return
    if (format === 'mid') {
      const filename = getExportFilename('mid')
      const batchText = jianpuText.value
      const musicxmlFileIds = store.currentBatchPages.map((page) => page.musicxmlFileId).filter(Boolean)
      const result = batchText.trim()
        ? await requireData(exportApi.exportMidiText({ jianpu_text: batchText, filename, title: t('convert.exportTitle') }))
        : await requireData(exportApi.exportMidi({
          musicxml_file_id: musicxmlFileIds[0] || store.musicxmlFileId,
          musicxml_file_ids: musicxmlFileIds.length ? musicxmlFileIds : undefined,
          filename,
          target_key: settings.targetKey,
        }))
      await finalizeExport({ fileId: result.file_id }, filename)
      log.addLog(notice('convert.message.exportDoneLog', { filename }))
      message.success(t('convert.message.exportDone'))
      return
    }
    if (format === 'musicxml') {
      const filename = getExportFilename('musicxml')
      const batchText = jianpuText.value
      const musicxmlFileIds = store.currentBatchPages.map((page) => page.musicxmlFileId).filter(Boolean)
      const result = batchText.trim()
        ? await requireData(exportApi.exportMusicXmlText({ jianpu_text: batchText, filename, title: t('convert.exportTitle') }))
        : await requireData(exportApi.exportMusicXml({
            musicxml_file_id: musicxmlFileIds[0] || store.musicxmlFileId,
            musicxml_file_ids: musicxmlFileIds.length ? musicxmlFileIds : undefined,
            filename,
            title: t('convert.exportTitle'),
            target_key: settings.targetKey,
          }))
      await finalizeExport({ fileId: result.file_id }, filename)
      log.addLog(notice('convert.message.exportDoneLog', { filename }))
      message.success(t('convert.message.exportDone'))
      return
    }
    if (format === 'png') {
      const ids = await renderExportSvgIds()
      const svgFileId = ids[Math.min(finalRenderPageIndex.value, ids.length - 1)]
      if (!svgFileId) throw new ApiError({ key: 'convert.message.noExportPage' })
      const filename = getExportFilename('png')
      const result = await requireData(
        exportApi.exportRenderedImages([svgFileId], filename, 300, 'png'),
      )
      const exported = result.files[0]
      if (!exported) throw new ApiError({ key: 'convert.message.pngNoFile' })
      await finalizeExport({ fileId: exported.file_id }, exported.filename)
      log.addLog(notice('convert.message.exportDoneLog', { filename }))
      message.success(t('convert.message.exportDone'))
      return
    }

    const svgIds = await renderExportSvgIds()
    if (!svgIds.length) throw new ApiError({ key: 'convert.message.noPage' })
    const filename = getExportFilename('pdf')
    const result = await requireData(exportApi.exportRenderedPdf(svgIds, filename))
    await finalizeExport({ fileId: result.file_id }, filename)
    log.addLog(notice('convert.message.exportDoneLog', { filename }))
    message.success(t('convert.message.exportDone'))
  } catch (e: unknown) {
    if (isRenderAborted(e)) return
    const raw = errorNotice(e)
    if (handleJianpuOutputBlocked('export', e)) return
    errorLine.value = extractErrorLine(e)
    log.addError(notice('convert.message.exportFailed', { msg: raw }))
    message.error(present(raw))
  } finally {
    store.setBusy(false)
  }
}

async function downloadFile(fileId: string, filename: string): Promise<void> {
  const result = await fetchFileBlob(fileId)
  if (result.error) throw result.error
  downloadBlob(result.data, filename)
}

function getExportFilename(format: string): string {
  const base = store.currentBatchLabel
  switch (format) {
    case 'mid':
      return `${base}.mid`
    case 'musicxml':
      return `${base}.musicxml`
    case 'png':
      return `${base}.png`
    case 'pdf':
      return `${base}.pdf`
    default:
      return base
  }
}

type ExportSource =
  | { fileId: string }
  | { buffer: ArrayBuffer }

async function finalizeExport(source: ExportSource, filename: string): Promise<void> {
  const dir = settings.outputDir?.trim()
  const api = window.api
  if (!dir || !api.saveExportFile) {
    if ('fileId' in source) {
      await downloadFile(source.fileId, filename)
    } else {
      downloadBlob(new Blob([source.buffer]), filename)
    }
    return
  }

  let ipcSource: { buffer: ArrayBuffer }
  if ('fileId' in source) {
    const result = await fetchFileBlob(source.fileId)
    if (result.error) throw result.error
    ipcSource = { buffer: await result.data.arrayBuffer() }
  } else {
    ipcSource = source
  }

  const savedPath = await api.saveExportFile(ipcSource, dir, filename)
  message.success(t('convert.message.savedTo', { path: savedPath }))
  if (api.openFolder) {
    await api.openFolder(dir)
  }
}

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
      errorMessage: [],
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
      notice('convert.log.sectionMismatch', { source: { key: source }, pages: batchPages.length, sections: sections.length }),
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
    if (!hasFreshRenderCache() || visibleRenderMissing.value) {
      message.warning(t('convert.editor.rebuildBeforeLayout'))
      return
    }
    layoutEditorBaseline.value = {
      fileIds: [...store.currentBatchRenderPageFileIds],
      ocrTexts: store.currentBatchRenderPageOcrTextEntries(),
    }
    layoutPreviewPageIndex.value = 0
    layoutDraft.value = cloneJianpuLayoutConfig(currentLayoutConfig.value)
    layoutDraftMode.value = 'override'
    layoutPreviewRequired.value = false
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

async function rebuildFinalPreview(): Promise<void> {
  if (isRenderingFinal.value || store.isBusy) return
  const batchId = store.currentBatchId
  if (!(await flushPendingEdits('preview')) || batchId !== store.currentBatchId || !requiresFinalRender.value) return
  await generateFinalPreview()
}

async function generateFinalPreview(): Promise<boolean> {
  if (isRenderingFinal.value || store.isBusy) return false
  lastPreviewRenderRevision = renderInputRevision()
  isRenderingFinal.value = true
  store.setBusy(true)
  try {
    await renderFinalBatch()
    return true
  } catch (error: unknown) {
    if (!isRenderAborted(error) && !handleJianpuOutputBlocked('render', error)) {
      message.error(error instanceof Error ? error.message : String(error))
    }
    return false
  } finally {
    isRenderingFinal.value = false
    store.setBusy(false)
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
      ? renderResponsePageIds(preview.pages, preview.svg_file_id)
      : [...baseline.fileIds]
    const ocrTexts = preview
      ? renderResponsePageOcrTexts(preview.pages)
      : baseline.ocrTexts.map((item) => ({ ...item }))
    const layoutKey = preview?.pages[0]?.layout_key || layoutDraftKey.value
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

function hasFreshRenderCache(): boolean {
  return !!store.currentBatchRenderPageFileIds.length && !store.currentBatchRenderOutputStale
    && !isRenderLayoutStale(store.currentBatchRenderLayoutKey, currentLayoutKey.value)
}

async function renderExportSvgIds(): Promise<string[]> {
  // A cached preview can contain marked placeholders for broken measures.
  const revision = renderInputRevision()
  const validation = await requireData(syntaxApi.validate({ jianpu_text: jianpuText.value, purpose: 'publication' }))
  if (renderInputRevision() !== revision) throw new DOMException('Render input changed', 'AbortError')
  const firstError = validation.diagnostics.find((item) => item.severity === 'error')
  if (firstError) throw new ApiError(firstError.message, 'validation', undefined, 'jianpu_syntax')

  if (!hasFreshRenderCache()) return renderFinalBatch(true)
  const ids = store.currentBatchRenderPageFileIds
  const { data } = await filesApi.existsMany(ids)
  if (renderInputRevision() !== revision || ids !== store.currentBatchRenderPageFileIds) {
    throw new DOMException('Render input changed', 'AbortError')
  }
  if (!hasFreshRenderCache() || ids.some((id) => data?.[id] === false)) return renderFinalBatch(true)
  setFinalSvgFileIds(ids)
  return finalSvgFileIds.value
}

function renderInputRevision(): string {
  const batchId = store.currentBatchId
  return JSON.stringify([
    batchId, currentLayoutKey.value, jianpuText.value,
    store.captureBatchChangeRevision(batchId),
    store.currentBatchPages.map((page) => [page.id, page.musicxmlFileId, page.textHash, page.ocrText]),
  ])
}

async function renderFinalBatch(strictSyntax = false): Promise<string[]> {
  if (store.currentBatchPages.some((page) => page.status === 'transcription_pending')) {
    throw new ApiError({ key: 'recognize.transcription.pending' })
  }
  const batchId = store.currentBatchId
  const requestedLayoutKey = currentLayoutKey.value
  const request = buildCurrentBatchRenderRequest(currentLayoutConfig.value)
  if (!request.pages.length) throw new ApiError({ key: 'convert.message.noRenderContent' })
  const captured = renderInputRevision()
  const stop = watch(renderInputRevision, (revision) => {
    if (revision !== captured) publicationRender.cancel()
  }, { flush: 'sync' })
  try {
    const historyBatchId = store.currentPage?.historyBatchId
    const saved = historyBatchId && batchId && !store.isBatchUnsaved(batchId)
      ? await requireData(historyApi.get(historyBatchId, false))
      : null
    const savedText = saved && saved.jianpu_text !== undefined
      && saved.jianpu_text !== store.currentBatchJianpuText && !saved.pending_jianpu_page_ids?.length
      ? restoreJianpuPageText(saved.jianpu_text, saved.pages.map((page) => ({
        inputFileName: page.input_file_name,
        jianpuText: splitJianpuAndOcr(page.jianpu_text).jianpuText,
      })))
      : saved?.jianpu_text
    const expectedRevision = saved && savedText === store.currentBatchJianpuText
      && saved.pages.every((page, index) => {
        const local = store.currentBatchPages[index]
        return local?.historyPageId === page.id && local.musicxmlFileId === page.musicxml_file_id
          && local.textHash === (page.text_hash ?? '')
      }) && saved.pages.length === store.currentBatchPages.length
      ? saved.render_state_revision
      : undefined
    if (renderInputRevision() !== captured) throw new DOMException('Render input changed', 'AbortError')
    const result = await requireData(publicationRender.batchA4({ ...request, strict_syntax: strictSyntax }))
    if (renderInputRevision() !== captured) throw new DOMException('Render input changed', 'AbortError')
    return applyFinalBatch(result, requestedLayoutKey, batchId,
      !historyBatchId || Boolean(expectedRevision), expectedRevision)
  } finally {
    stop()
  }
}

async function applyFinalBatch(
  result: BatchRenderResponse,
  requestedLayoutKey: string,
  batchId: string | null,
  persist = true,
  expectedRevision?: string,
): Promise<string[]> {
  const ids = renderResponsePageIds(result.pages, result.svg_file_id)
  const layoutKey = result.pages[0]?.layout_key || requestedLayoutKey
  clearMeasureJournal()
  previousEngineRender.value = null
  measureIndexUnavailable.value = false
  missingRenderIds.value = new Set()
  setFinalSvgFileIds(ids)
  store.setBatchRenderPageFileIds(ids, undefined, layoutKey)
  store.setBatchRenderPageOcrTexts(
    renderResponsePageOcrTexts(result.pages),
    false,
  )
  store.markBatchRenderPageOcrClean()
  if (batchId && persist) {
    try {
      await workspacePersistence.saveRenderState(store, batchId, {
        expectedRenderStateRevision: expectedRevision,
        renderPageFileIds: ids,
        renderPageOcrTexts: store.currentBatchRenderPageOcrTextEntries(),
        renderOutputStale: false,
        renderLayoutKey: layoutKey,
        renderLayoutOverride: store.currentBatchLayoutOverride,
      })
    } catch (error: unknown) {
      log.addLog(
        notice('convert.message.renderStateSaveFailed', { msg: errorNotice(error) }),
        'warn',
      )
    }
  }
  return ids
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

// A measure box's source range is relative to the source page body that
// produced it, and one output page can span several source pages. Resolve the
// body offset per box from its own source_page_index before splicing.
function resolveMeasureFullRange(
  box: RenderPageMeasureBox,
): { start: number; end: number } | null {
  if (box.source_start == null || box.source_end == null) return null
  const text = jianpuText.value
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
  const range = box && resolveMeasureFullRange(box)
  const text = jianpuText.value
  if (!range || text.slice(range.start, range.end) !== edit.original) return null
  return text.slice(0, range.start) + edit.draft + text.slice(range.end)
}

function previewKey(fileId: string, box: MeasureEditBox, draft: string): string {
  return JSON.stringify([
    fileId, measureBoxKey(box), settings.jianpuBreakBeamsAtBeat,
    currentLayoutConfig.value.jianpu_note_font, currentLayoutConfig.value.jianpu_note_weight, draft,
  ])
}

let lastMeasurePreview: { key: string; result: BatchMeasurePreviewResponse } | null = null

async function previewMeasureEdit(
  edit: PublicationMeasureEdit,
  signal?: AbortSignal,
): Promise<BatchMeasurePreviewResponse | null> {
  const box = measureIndex.value.boxes.find((item) => sameMeasure(item, edit.box))
  if (!box || measureIndex.value.fileId !== finalSvgFileId.value) return null
  if (/^\s*\/\/\s*@(page|part)\b/m.test(edit.draft)) {
    return { error: t('convert.editor.measureSectionMarker') }
  }
  const key = previewKey(finalSvgFileId.value, box, edit.draft)
  if (lastMeasurePreview?.key === key) return lastMeasurePreview.result
  const response = await renderApi.batchMeasurePreview({
    draft: edit.draft,
    key: box.key,
    beats: box.beats,
    beat_type: box.beat_type,
    break_beams_at_beat: settings.jianpuBreakBeamsAtBeat,
    jianpu_note_font: currentLayoutConfig.value.jianpu_note_font,
    jianpu_note_weight: currentLayoutConfig.value.jianpu_note_weight,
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

async function handleMeasureCommit(payload: PublicationMeasureEdit & {
  onSettled?: (accepted: boolean) => void
}): Promise<void> {
  const text = resolveMeasureEdit(payload)
  const box = measureIndex.value.boxes.find((item) => sameMeasure(item, payload.box))
  if (text === null || !box || !isViewingFinal.value) {
    payload.onSettled?.(false)
    return
  }
  const fileId = finalSvgFileId.value
  const workspaceId = store.currentBatchId
  const previousText = jianpuText.value
  let accepted = false
  try {
    const preview = await previewMeasureEdit(payload)
    if (workspaceId !== store.currentBatchId || previousText !== jianpuText.value || fileId !== finalSvgFileId.value) return
    if (!preview || preview.error) {
      message.warning(preview?.error || t('convert.editor.measurePreviewFailed'))
      return
    }
    const previous = measureJournal.value
    const existing = previous?.changes.find((change) => sameMeasure(change.box, box))
    const original = existing?.original ?? payload.original
    const changes = previous?.changes.filter((change) => !sameMeasure(change.box, box)) ?? []
    if (payload.draft !== original) {
      changes.push({ fileId, box, original, text: payload.draft, previewSvg: preview.svg ?? '' })
    }
    const baselineText = previous?.baselineText ?? previousText
    measureJournal.value = changes.length ? { fileIds: [...finalSvgFileIds.value], baselineText, text, changes } : null
    store.setBatchRenderOutputStale(text !== baselineText)
    inlineMeasureEditText = text
    jianpuText.value = text
    await nextTick()
    persistMeasureJournal()
    accepted = true
  } finally {
    payload.onSettled?.(accepted)
  }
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
    log.addLog(notice('convert.message.resetLog'))
    message.success(t('convert.message.resetDone'))
  } catch (e: unknown) {
    const msg = handleMissingMusicxml(e)
    log.addError(notice('convert.message.resetFailed', { msg }))
    message.error(present(msg))
  } finally {
    store.setBusy(false)
  }
}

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
    const detail = errorNotice(e)
    log.addError(notice('convert.marker.applyFailed', { detail }))
    message.error(present(detail))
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
    if (!batchId) throw new ApiError({ key: 'convert.message.noBatch' })
    const saved = await workspacePersistence.saveBatch(store, batchId)
    const journal = measureJournal.value
    if (store.currentBatchId === batchId && journal && journal.text === saved.jianpu_text
      && sameRenderFiles(journal.fileIds, saved.render_page_file_ids ?? [])) {
      saveMeasureJournal(saved.id, journal, 'saved')
    }
    if (saved.manual_jianpu_id) {
      log.addLog(notice(saved.pages[0]?.musicxml_file_id
        ? 'convert.message.savedManualJianpu'
        : 'convert.message.savedManualJianpuDraft'))
    } else {
      log.addLog(notice('convert.message.savedOmr'))
    }
    message.success(t('convert.message.saved'))
    return true
  } catch (e: unknown) {
    if (isRenderAborted(e)) return false
    const raw = errorNotice(e)
    errorLine.value = extractErrorLine(e)
    log.addError(notice('convert.message.saveFailed', { msg: raw }))
    message.error(present(raw))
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

async function loadJianpuSnapshots(): Promise<void> {
  const batchId = currentHistoryBatchId()
  if (!batchId) {
    snapshotList.value = []
    return
  }
  snapshotLoading.value = true
  try {
    const { data, error } = await historyApi.listJianpuSnapshots(batchId)
    if (error) {
      snapshotList.value = []
      message.error(error.message)
      return
    }
    snapshotList.value = data
  } finally {
    snapshotLoading.value = false
  }
}

function handleSnapshotHistoryShow(show: boolean): void {
  snapshotHistoryOpen.value = show
  if (show) void loadJianpuSnapshots()
}

function formatSnapshotTime(createdAt: string): string {
  return createdAt.slice(5, 16)
}

function snapshotSourceLabel(source: string): string {
  return t(snapshotSourceKey(source))
}

function snapshotSourceKey(source: string): string {
  if (source === 'reset') return 'convert.snapshot.sourceReset'
  if (source === 'auto') return 'convert.snapshot.sourceAuto'
  return 'convert.snapshot.sourceSave'
}

async function restoreJianpuSnapshot(snapshot: JianpuSnapshotItem): Promise<void> {
  if (!(await confirmDiscardUnsaved('restore'))) return
  const text = snapshot.jianpu_text
  const manualJianpu = store.currentPage?.manualJianpu === true
  isViewingFinal.value = false
  store.setBatchJianpuText(text, manualJianpu)
  const sections = parseJianpuPageSections(text)
  store.currentBatchPages.forEach((page, index) => {
    const section = sections.find((item) => item.pageIndex === index) ?? sections[index]
    if (!section) {
      store.patchPageById(page.id, {
        textAnchors: page.textAnchors.map((anchor) => ({ ...anchor, valid: false })),
      })
      return
    }
    const update = reconcileTextAnchors(
      page.textAnchorBaselineText,
      section.body,
      page.textAnchorBaselineAnchors,
      page.textAnchors,
    )
    store.patchPageById(page.id, {
      jianpuText: section.body,
      textAnchors: update.anchors,
    })
  })
  // 恢复的快照作为当前简谱的干净状态，不清除 OCR 或附件的未保存修改。
  if (!manualJianpu) store.markBatchJianpuClean()
  store.setBatchRenderPageFileIds([])
  setFinalSvgFileIds([])
  snapshotHistoryOpen.value = false
  const label = { key: snapshotSourceKey(snapshot.source) }
  const time = formatSnapshotTime(snapshot.created_at)
  log.addLog(notice('convert.snapshot.restoredLog', { label, time }))
  message.success(t('convert.snapshot.restored', { label, time }))
}

function confirmDiscardUnsaved(action: DiscardAction): Promise<boolean> {
  if (!store.currentBatchHasUnsavedChanges && !(action === 'newJianpu' && hasPendingMeasureEdit())) {
    return Promise.resolve(true)
  }
  settleDiscardConfirmation(false)
  discardConfirmAction.value = action
  discardConfirmVisible.value = true
  return new Promise((resolve) => {
    discardConfirmResolver = resolve
  })
}

function settleDiscardConfirmation(value: boolean): void {
  const resolve = discardConfirmResolver
  discardConfirmResolver = null
  discardConfirmVisible.value = false
  resolve?.(value)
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
      log.addLog(notice('convert.message.autoSaved', { action: { key: `convert.action.${action}` } }))
    }
    return true
  } catch (e: unknown) {
    if (isRenderAborted(e)) return false
    const msg = errorNotice(e)
    log.addError(notice('convert.message.autoSaveFailedLog', { action: { key: `convert.action.${action}` }, msg }))
    message.error(t('convert.message.autoSaveFailedMsg', { action: { key: `convert.action.${action}` }, msg }))
    return false
  } finally {
    store.setBusy(false)
  }
}

defineExpose({ flushPendingEdits, hasPendingMeasureEdit, selectSyntaxDiagnostic })

</script>

<style scoped>
.workspace {
  height: 100%;
  display: flex;
  min-height: 0;
  overflow: hidden;
}

.ws-history {
  width: 0;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  border-right: 1px solid var(--border);
  background: var(--bg-elevated);
  overflow: hidden;
  transition: width 0.2s ease;
}

.ws-history.open {
  width: 240px;
}

.ws-hist-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 36px;
  padding: 3px 9px;
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}

.ws-hist-heading {
  display: flex;
  align-items: baseline;
  gap: 8px;
  white-space: nowrap;
}

.ws-hist-total {
  color: var(--text-tertiary);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.ws-hist-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
  text-transform: uppercase;
  letter-spacing: 0.4px;
}

.ws-hist-actions {
  display: flex;
  gap: 2px;
}

.ws-hist-body {
  flex: 1;
  overflow-y: auto;
  padding: 6px;
}

.hist-empty {
  padding: 24px 0;
  text-align: center;
  font-size: 12px;
  color: var(--text-tertiary);
}

.hist-batch {
  border-radius: var(--radius-sm);
  margin-bottom: 2px;
}

.hist-batch-head {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  cursor: pointer;
  border-radius: var(--radius-sm);
  transition: background-color 0.12s ease;
}

.hist-batch-head:hover {
  background: var(--accent-light);
}

.hist-delete {
  width: 20px;
  height: 20px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--text-tertiary);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  flex-shrink: 0;
}

.hist-delete:hover {
  background: rgba(220, 38, 38, 0.08);
  color: var(--danger);
}

.hist-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex-shrink: 0;
}

.hist-dot.small {
  width: 4px;
  height: 4px;
}

.hist-dot.ok { background: var(--success); }
.hist-dot.err { background: var(--danger); }
.hist-dot.unrecognized { background: var(--text-tertiary); }
.hist-dot.processing {
  background: var(--warning);
  animation: pulse-blink 1.5s ease-in-out infinite;
}

@keyframes pulse-blink {
  0%, 100% { opacity: 1; transform: scale(1); }
  50% { opacity: 0.4; transform: scale(1.2); }
}

.hist-name-control,
.hist-name-input {
  flex: 1;
  min-width: 0;
  font: inherit;
}

.hist-name-control {
  border: 0;
  padding: 0;
  background: transparent;
  text-align: start;
  cursor: inherit;
}

.hist-name-input {
  height: 20px;
  box-sizing: border-box;
  border: 1px solid var(--accent);
  border-radius: 3px;
  padding: 0 3px;
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-size: 12px;
  outline: none;
}

.hist-page-item .hist-name-input {
  font-size: 11px;
}

.hist-batch-name {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.hist-waiting-label {
  font-size: 10px;
  color: #1f2937;
  background: var(--warning);
  padding: 1px 5px;
  border-radius: 999px;
  flex-shrink: 0;
  font-weight: 600;
}

.hist-expand-icon {
  color: var(--text-tertiary);
  transition: transform 0.15s ease;
  flex-shrink: 0;
}

.hist-expand-icon.rotated {
  transform: rotate(90deg);
}

.hist-batch-meta {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 0 5px;
  font-size: 10px;
  color: var(--text-tertiary);
  padding: 0 8px 4px 20px;
}

.hist-pages {
  padding: 2px 0 4px 20px;
}

.hist-pagination {
  display: flex;
  justify-content: center;
  padding: 4px 0 8px;
}

.hist-loading {
  font-size: 11px;
  color: var(--text-tertiary);
  padding: 4px 0;
}

.hist-page-item {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 28px;
  padding: 4px 8px;
  cursor: pointer;
  border-radius: var(--radius-sm);
  transition: background-color 0.12s ease;
}

.hist-page-item:hover,
.hist-page-opening {
  background: var(--accent-light);
}

.hist-page-opening .hist-dot {
  position: relative;
  background: transparent;
}

.hist-page-opening .hist-dot::after {
  position: absolute;
  inset: -3px;
  border: 1px solid var(--accent);
  border-right-color: transparent;
  border-radius: 50%;
  content: '';
  animation: ws-recognition-spin 0.8s linear infinite;
}

.hist-page-item[draggable="true"] {
  cursor: grab;
}

.hist-page-item[draggable="true"]:active {
  cursor: grabbing;
}

.hist-page-dragging {
  opacity: 0.4;
}

.hist-page-drag-over {
  border-top: 2px solid var(--accent);
  padding-top: 2px;
}

.hist-unrecognized-label {
  font-size: 10px;
  color: var(--text-tertiary);
  background: var(--bg-surface);
  padding: 1px 5px;
  border-radius: 999px;
  flex-shrink: 0;
}

.hist-page-waiting {
  background: var(--accent-light);
}

.hist-page-waiting:hover {
  background: var(--accent-light-hover, var(--accent-light));
}

.hist-page-name {
  font-size: 11px;
  color: var(--text-secondary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ws-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.ws-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  row-gap: 4px;
  min-height: 36px;
  padding: 3px 6px;
  background: var(--bg-elevated);
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}

.ws-toolbar-left {
  flex: 0 0 var(--workspace-left-width);
  display: flex;
  align-items: center;
  gap: 6px;
}

.ws-recognition-stage {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: min(280px, 25vw);
  margin-inline-start: 8px;
  color: var(--accent);
  font-size: 12px;
}

.ws-recognition-spinner {
  width: 12px;
  height: 12px;
  flex: none;
  box-sizing: border-box;
  border: 1.5px solid currentColor;
  border-inline-end-color: transparent;
  border-radius: 50%;
  animation: ws-recognition-spin 0.8s linear infinite;
}

.ws-recognition-label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@keyframes ws-recognition-spin {
  to { transform: rotate(360deg); }
}

@media (prefers-reduced-motion: reduce) {
  .ws-recognition-spinner {
    animation: none;
  }
}

.render-page-nav {
  padding-inline-start: 6px;
}

.ws-toolbar-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 4px;
  flex: 1 0 max-content;
  max-width: 100%;
}

.ws-toolbar-export {
  display: flex;
  align-items: center;
  flex: none;
}

.ws-toolbar-export::before {
  content: '';
  width: 1px;
  height: 16px;
  background: var(--border-light);
  margin-inline: 3px 12px;
}

.ws-toolbar-export button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  height: 31px;
  padding: 0 12px;
  border: none;
  background: #0567b9;
  color: #fff;
  font: inherit;
  font-size: 13.5px;
  font-weight: 500;
  white-space: nowrap;
  cursor: pointer;
}

.ws-export-action {
  border-radius: 4px 0 0 4px;
}

.ws-toolbar-export .ws-command-icon {
  stroke-width: 1;
}

.ws-export-action .ws-command-icon {
  width: 17px;
  height: 17px;
}

.ws-toolbar-export .ws-export-format {
  width: 29px;
  padding: 0;
  border-left: 1px solid #ffffff52;
  border-radius: 0 4px 4px 0;
}

.ws-export-format .ws-command-icon {
  width: 13px;
  height: 13px;
}

.ws-toolbar-export button:hover:not(:disabled),
.ws-export-format[aria-expanded='true'] {
  background: #055aa2;
}

.ws-toolbar-export button:focus-visible {
  outline: 1px solid white;
  outline-offset: -3px;
}

.ws-toolbar-export button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.ws-toolbar-icon {
  width: 30px;
  height: 30px;
  flex: none;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-tertiary);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: all 0.15s ease;
}

.ws-toolbar-icon:hover:not(:disabled),
.ws-toolbar-icon:focus-visible {
  border-color: var(--accent);
  color: var(--accent);
}

.ws-toolbar-icon:disabled {
  cursor: default;
  opacity: 0.5;
}

.toolbar-sep {
  width: 1px;
  height: 20px;
  background: var(--border);
  margin: 0 4px;
}

.page-nav {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 2px;
  min-height: 30px;
}

.ws-command {
  height: 28px;
  padding-inline: 7px;
  border-radius: 3px;
}

.ws-command[aria-pressed='true']:not(:disabled):not(:hover):not(:active) {
  background: color-mix(in srgb, var(--text-primary) 6%, transparent);
}

.ws-command:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: -1px;
}

.ws-command :deep(.n-button__icon) {
  width: 16px;
  height: 16px;
  font-size: 16px;
  margin-inline-end: 5px;
}

.ws-command-icon {
  display: block;
  width: 16px;
  height: 16px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.page-nav :deep(.n-button) {
  width: 26px;
  padding-inline: 0;
}

.page-indicator {
  font-size: 12px;
  color: var(--text-tertiary);
  min-width: 36px;
  text-align: center;
}

.jianpu-live-layout { height:100%; width:100%; min-height:0; display:grid; gap:0; }
.jianpu-inline-host { height:100%; width:100%; min-height:0; overflow:hidden; }
.jianpu-live-editor { min-height:0; overflow:hidden; display:flex; flex-direction:column; }
.jianpu-live-divider {
  cursor: row-resize;
  position: relative;
  background: var(--bg-surface);
}
.jianpu-live-divider::before {
  content: "";
  position: absolute;
  left: 0;
  right: 0;
  top: 50%;
  height: 1px;
  transform: translateY(-50%);
  background: var(--border);
  transition: background 0.2s;
}
.jianpu-live-divider::after {
  content: "";
  position: absolute;
  left: 50%;
  top: 50%;
  transform: translate(-50%, -50%);
  width: 56px;
  height: 5px;
  border-radius: 3px;
  background: var(--border);
  box-shadow: 0 0 0 3px var(--bg-surface);
  transition: background 0.2s, width 0.2s;
}
.jianpu-live-divider:hover::before {
  background: var(--accent);
}
.jianpu-live-divider:hover::after {
  background: var(--accent);
  width: 72px;
}

.ws-layout {
  flex: 1;
  min-height: 0;
  position: relative;
  display: grid;
  grid-template-columns: var(--workspace-left-width) minmax(0, 1fr);
  grid-template-rows: auto minmax(0, 1fr);
}

.ws-layout-resizing {
  cursor: col-resize;
  user-select: none;
}

.ws-divider {
  position: absolute;
  z-index: 3;
  inset-block: 0;
  left: var(--workspace-left-width);
  width: 10px;
  transform: translateX(-50%);
  cursor: col-resize;
  touch-action: none;
}

.ws-divider::before,
.ws-divider::after {
  content: '';
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  background: var(--border);
  transition: background 0.2s;
}

.ws-divider::before {
  inset-block: 0;
  width: 1px;
}

.ws-divider::after {
  top: 50%;
  width: 5px;
  height: 56px;
  transform: translate(-50%, -50%);
  border-radius: 3px;
  box-shadow: 0 0 0 3px var(--bg-surface);
}

.ws-divider:hover::before,
.ws-divider:hover::after,
.ws-divider:focus-visible::before,
.ws-divider:focus-visible::after,
.ws-layout-resizing .ws-divider::before,
.ws-layout-resizing .ws-divider::after {
  background: var(--accent);
}

.ws-center-guide {
  position: absolute;
  z-index: 4;
  inset-block: 0;
  left: 50%;
  transform: translateX(-50%);
  border-left: 1px dashed var(--accent);
  pointer-events: none;
}

.ws-center-guide-snapped {
  border-left: 2px solid var(--accent);
}

.ws-center-guide-label {
  position: absolute;
  top: 10px;
  left: -1px;
  transform: translateX(-50%);
  padding: 3px 8px;
  border: 1px solid var(--accent);
  border-radius: 4px;
  background: var(--bg-surface);
  color: var(--accent);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

.ws-panel {
  display: grid;
  grid-row: 1 / -1;
  grid-template-rows: subgrid;
  min-width: 0;
  background: var(--bg-elevated);
  overflow: hidden;
}

.ws-panel-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px 8px;
  min-height: 34px;
  padding: 4px 8px 4px 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
  font-size: 11px;
  font-weight: 600;
  color: var(--text-secondary);
  text-transform: uppercase;
  letter-spacing: 0.4px;
}

.panel-head-title {
  flex: 0 0 auto;
  white-space: nowrap;
}

/* 面板标题是大写小标签，按钮文案保持原样，避免英文界面变成全大写 */
.ws-panel-head :deep(.n-button) {
  letter-spacing: 0;
  text-transform: none;
}

.panel-head-label {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 8px;
  white-space: nowrap;
}

.panel-head-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-inline-start: auto;
}

.panel-head-command {
  padding-inline: 8px;
  border-radius: 3px;
}

.pending-recognition-actions {
  display: inline-flex;
  flex: none;
  align-items: center;
  padding-inline-end: 4px;
  border-inline-end: 1px solid var(--border);
}

.pending-recognition-dismiss {
  width: 22px;
  padding: 0;
  border-radius: 3px;
  color: var(--text-tertiary);
}

.pending-recognition-dismiss:hover:not(:disabled) {
  color: var(--text-primary);
}

.panel-action-pending::before {
  content: '';
  position: absolute;
  inset-block-start: 2px;
  inset-inline-start: 2px;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--warning);
  pointer-events: none;
}

.octave-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 4px;
}

.editor-mode-switch {
  display: inline-flex;
  gap: 2px;
}

.editor-mode-button {
  position: relative;
  white-space: nowrap;
  min-height: 24px;
  padding: 2px 8px;
  border: 0;
  border-radius: 3px;
  background: transparent;
  color: var(--text-tertiary);
  cursor: pointer;
  font-size: 11px;
  line-height: 1.5;
}

.editor-mode-button:hover {
  background: color-mix(in srgb, var(--text-primary) 6%, transparent);
  color: var(--text-primary);
}

.editor-mode-button.active {
  color: var(--accent);
}

.editor-mode-button.active::after {
  content: '';
  position: absolute;
  inset-inline: 6px;
  inset-block-end: 0;
  height: 2px;
  background: currentColor;
}

.editor-mode-button:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: -1px;
}

.snapshot-list {
  min-width: 180px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.snapshot-hint {
  padding-bottom: 4px;
  border-bottom: 1px solid var(--border-light);
  color: var(--text-tertiary);
  font-size: 10px;
}

.snapshot-empty {
  padding: 8px 4px;
  color: var(--text-tertiary);
  font-size: 11px;
  text-align: center;
}

.snapshot-item {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 2px 0;
}

.snapshot-source {
  flex-shrink: 0;
  width: 28px;
  height: 16px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 8px;
  background: var(--border-light);
  color: var(--text-tertiary);
  font-size: 10px;
}

.snapshot-source.reset {
  background: rgba(240, 160, 32, 0.16);
  color: var(--warning);
}

.snapshot-time {
  flex: 1;
  color: var(--text-secondary);
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.panel-head-meta {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-right: 6px;
  padding-right: 6px;
  border-right: 1px solid var(--border-light);
}

.meta-label {
  font-weight: 400;
  color: var(--text-tertiary);
  font-size: 10px;
  text-transform: none;
  letter-spacing: 0;
  white-space: nowrap;
}

.panel-filename {
  min-width: 0;
  flex: 1 1 auto;
  overflow: hidden;
  font-weight: 400;
  color: var(--text-tertiary);
  font-size: 10px;
  letter-spacing: 0;
  text-align: right;
  text-overflow: ellipsis;
  text-transform: none;
  white-space: nowrap;
}

.custom-layout-badge {
  display: inline-flex;
  align-items: center;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--accent-light);
  color: var(--accent);
  font-size: 10px;
  font-weight: 500;
  letter-spacing: 0;
  line-height: 16px;
  text-transform: none;
  white-space: nowrap;
}

.discard-confirm-copy {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.discard-confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.ws-panel-body {
  min-width: 0;
  min-height: 0;
  display: flex;
}

.ws-panel-body :deep(.preview-viewport) {
  border-radius: 0;
}

.ws-right :deep(.svg-preview > .zoom-bar) {
  right: 36px;
}

.ws-panel-body > .original-preview {
  flex: 1 1 auto;
  min-width: 0;
}

/* 编辑入口与提交按钮放在面板标题行内，保持单行高度 */
.marker-edit-controls {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 6px;
}

.edited-count {
  padding: 0 7px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--text-primary) 7%, transparent);
  color: var(--text-secondary);
  font-size: 10px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0;
  line-height: 16px;
  text-transform: none;
  white-space: nowrap;
}

.empty-hint {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--text-tertiary);
  font-size: 13px;
}

@media (max-width: 900px) {
  .ws-layout {
    grid-template-columns: 1fr;
    grid-template-rows: repeat(2, minmax(0, 1fr));
  }

  .ws-panel {
    grid-row: auto;
    grid-template-rows: auto minmax(0, 1fr);
  }

  .ws-divider,
  .ws-center-guide {
    display: none;
  }

  .ws-right {
    border-top: 1px solid var(--border);
  }

  .ws-history.open {
    width: 200px;
  }
}
</style>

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
