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
          <span :class="['hist-dot', reviewPage(batch.id) !== undefined ? 'review-active' : historyStatusClass(batch.status)]" />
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
          <ReviewProgress :batch="batch.id" />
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
            <span :class="['hist-dot small', reviewPage(batch.id) === String(page.id) ? 'review-active' : historyStatusClass(page.status)]" />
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
import { useReviewJobs } from '../stores/reviewJobs'
import ReviewProgress from './ReviewProgress.vue'
import { NButton, NIcon, NPopconfirm } from 'naive-ui'
import { ChevronForwardOutline, RefreshOutline, TrashOutline } from '@vicons/ionicons5'
import { t, present } from '../i18n'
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

const reviews = useReviewJobs()
function reviewPage(batchId: number): string | undefined {
  const job = reviews.jobs.get(String(batchId))
  return job?.pending.length && !job.paused ? job.page : undefined
}
</script>

<style scoped src="../styles/HistoryDrawer.css"></style>
