<template>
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
      <div
        v-if="historyHasMore"
        class="hist-pagination"
      >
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
</template>

<script setup lang="ts">
import { NButton, NIcon, NPopconfirm } from 'naive-ui'
import { ChevronForwardOutline, RefreshOutline, TrashOutline } from '@vicons/ionicons5'
import { t } from '../i18n'
import type { useHistoryBrowser } from '../composables/useHistoryBrowser'

/** 面板和工作台共用同一个历史浏览会话，展开状态与选中批次彼此独立。 */
const props = defineProps<{ browser: ReturnType<typeof useHistoryBrowser> }>()
const {
  historyRenameText, historyRenameSaving, pendingHistoryPageId, historyOpen,
  histBatches, histLoading, historyTotal, historyHasMore, historyListPending,
  historyLoadingMore, expandedBatchId, expandedPages, loadingBatchId, draggedPageIndex,
  dragOverIndex, canReorderBatch, loadHistory, onHistoryScroll,
  loadMoreHistory, handleDeleteAll, handleDeleteBatch, toggleBatchExpand,
  handlePageDragStart, handlePageDragOver, handlePageDrop, handlePageDragEnd,
  historyBatchName, historyPageName, handleHistoryBatchNameClick,
  handleHistoryBatchSecondClick, cancelHistoryNameClick, handleHistoryPageNameClick,
  renameHistoryPage, isHistoryRenaming, setHistoryRenameInput, openHistoryRename,
  handleHistoryRenameKey, saveHistoryRename, historySourceLabel, formatTime,
  historyStatusClass, handleHistoryPageClick,
} = props.browser
</script>

<style scoped>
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

@media (max-width: 900px) {
  .ws-history.open { width: 200px; }
}
</style>
