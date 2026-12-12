<template>
  <div class="ws-toolbar">
    <div class="ws-toolbar-left">
      <button
        class="ws-toolbar-icon hist-toggle"
        type="button"
        :disabled="layoutEditorOpen"
        aria-controls="workspace-history"
        :aria-expanded="historyOpen"
        :aria-label="t('convert.history.toggleTitle')"
        :title="t(historyOpen ? 'convert.history.hide' : 'convert.history.show')"
        @click="emit('history')"
      >
        <PanelIcon :expanded="historyOpen" />
      </button>
      <button
        class="ws-toolbar-icon"
        type="button"
        :disabled="!canStartNewJianpu"
        :title="t('convert.toolbar.newJianpu')"
        :aria-label="t('convert.toolbar.newJianpu')"
        @click="emit('newJianpu')"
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
        <span
          class="ws-recognition-spinner"
          aria-hidden="true"
        />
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
        @click="emit('step', -1)"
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
        @click="emit('step', 1)"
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
        @click="emit('toggleLive')"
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
        @click="emit('layout')"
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
        @click="emit('reset')"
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
</template>

<script setup lang="ts">
import { NButton, NIcon, NPopover, NDropdown, NSpin } from 'naive-ui'
import { AddOutline, ChevronBackOutline, ChevronForwardOutline } from '@vicons/ionicons5'
import PanelIcon from './PanelIcon.vue'
import { t } from '../i18n'
import { useWorkspaceStore } from '../stores/workspace'
import type { useJianpuSnapshots } from '../composables/useJianpuSnapshots'
import type { usePublicationState } from '../composables/usePublicationState'
import type { useScoreExport } from '../composables/useScoreExport'

const props = defineProps<{
  publication: ReturnType<typeof usePublicationState>
  exporting: ReturnType<typeof useScoreExport>
  snapshots: ReturnType<typeof useJianpuSnapshots>
  historyOpen: boolean
  canStartNewJianpu: boolean
  isManualJianpu: boolean
  currentBatchLocalIndex: number
  recognitionStageText: string
  liveRenderEnabled: boolean
  canRenderCurrentScore: boolean
  editMode: boolean
}>()
const emit = defineEmits<{
  history: []
  newJianpu: []
  step: [delta: -1 | 1]
  toggleLive: []
  layout: []
  reset: []
}>()
const store = useWorkspaceStore()
// 源页和排版页有各自的光标，翻阅排版结果时不切换当前编辑的源页。
const { layoutEditorOpen, isViewingFinal, isRenderingFinal, finalSvgFileIds, finalRenderPageIndex } = props.publication
const { exportFormat, formatOptions, exportScore, exportMenuOpen, exportFormats } = props.exporting
const {
  snapshotHistoryOpen, snapshotList, snapshotLoading, canOpenSnapshotHistory,
  handleSnapshotHistoryShow, formatSnapshotTime, snapshotSourceLabel, restoreJianpuSnapshot,
} = props.snapshots
</script>

<style scoped>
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
</style>
