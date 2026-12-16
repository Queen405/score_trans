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
      <OriginalPageNavigator
        v-if="store.pageCount && !isManualJianpu"
        :key="store.currentBatchId ?? undefined"
        class="page-nav"
        :index="currentBatchLocalIndex"
        :disabled="store.isBusy || layoutEditorOpen"
      />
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
    <WorkspacePageNavigator
      v-if="isViewingFinal && finalSvgFileIds.length"
      :key="store.currentBatchId ?? undefined"
      class="page-nav render-page-nav"
      :aria-label="t('convert.panel.finalRender')"
      :label="t('convert.toolbar.renderPage')"
      :index="finalRenderPageIndex"
      :count="finalSvgFileIds.length"
      :can-prev="finalRenderPageIndex > 0"
      :can-next="finalRenderPageIndex < finalSvgFileIds.length - 1"
      :disabled="store.isBusy || layoutEditorOpen || isRenderingFinal"
      @confirm="emit('renderPage', $event - 1)"
      @step="emit('renderPage', finalRenderPageIndex + $event)"
    />
    <div class="ws-toolbar-actions" :inert="reviewing">
      <WorkspaceCommand
        :label="t('convert.toolbar.layout')"
        :aria-expanded="layoutEditorOpen"
        :loading="isRenderingFinal && !layoutEditorOpen"
        :disabled="!store.currentBatchId || !canRenderCurrentScore || store.isBusy || store.backgroundTaskCount > 0 || editMode"
        @click="emit('layout')"
      >
        <svg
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
      </WorkspaceCommand>
      <n-popover
        trigger="click"
        placement="bottom"
        :show="snapshotHistoryOpen"
        :disabled="!canOpenSnapshotHistory || layoutEditorOpen"
        @update:show="handleSnapshotHistoryShow"
      >
        <template #trigger>
          <WorkspaceCommand
            :label="t('convert.toolbar.snapshots')"
            :aria-expanded="snapshotHistoryOpen"
            :disabled="store.isBusy || !canOpenSnapshotHistory || layoutEditorOpen"
          >
            <svg
              viewBox="0 0 16 16"
              aria-hidden="true"
            >
              <path d="M2.1 5.7a6.1 6.1 0 1 1-.2 4.1M2 2.3v3.5h3.5M8 4.7v3.5l2.2 1.5" />
            </svg>
          </WorkspaceCommand>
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
      <WorkspaceCommand
        :label="t('convert.toolbar.reset')"
        color="var(--text-secondary)"
        :loading="store.isBusy"
        :disabled="!store.hasMusicxml || isManualJianpu || layoutEditorOpen"
        @click="emit('reset')"
      >
        <svg
          viewBox="0 0 16 16"
          aria-hidden="true"
        >
          <path d="M5.5 2.5 2 6l3.5 3.5M2 6h7.5a3.5 3.5 0 0 1 0 7H7" />
        </svg>
      </WorkspaceCommand>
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
import { AddOutline } from '@vicons/ionicons5'
import PanelIcon from './PanelIcon.vue'
import WorkspacePageNavigator from './WorkspacePageNavigator.vue'
import OriginalPageNavigator from './OriginalPageNavigator.vue'
import WorkspaceCommand from './WorkspaceCommand.vue'
import { t } from '../i18n'
import { useWorkspaceStore } from '../stores/workspace'
import type { useJianpuSnapshots } from '../composables/useJianpuSnapshots'
import type { usePublicationState } from '../composables/usePublicationState'
import type { useScoreExport } from '../composables/useScoreExport'

const props = defineProps<{
  reviewing?: boolean
  publication: ReturnType<typeof usePublicationState>
  exporting: ReturnType<typeof useScoreExport>
  snapshots: ReturnType<typeof useJianpuSnapshots>
  historyOpen: boolean
  canStartNewJianpu: boolean
  isManualJianpu: boolean
  currentBatchLocalIndex: number
  recognitionStageText: string
  canRenderCurrentScore: boolean
  editMode: boolean
}>()
const emit = defineEmits<{
  history: []
  newJianpu: []
  renderPage: [index: number]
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

<style scoped src="../styles/WorkspaceToolbar.css"></style>
