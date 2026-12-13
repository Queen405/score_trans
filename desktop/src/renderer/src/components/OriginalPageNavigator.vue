<template>
  <div
    role="group"
    :aria-label="t('convert.panel.originalStaff')"
  >
    <n-button
      size="small"
      quaternary
      :aria-label="t('convert.layout.previousPage')"
      :disabled="!store.canPrevPage || disabled"
      @click="store.prevPage()"
    >
      <template #icon>
        <n-icon><ChevronBackOutline /></n-icon>
      </template>
    </n-button>
    <PageNumberInput
      class="original-page-input"
      :page="index + 1"
      :label="t('convert.toolbar.originalPage')"
      :max="store.pageCount"
      :disabled="disabled"
      @confirm="selectPage"
      @step="$event < 0 ? store.prevPage() : store.nextPage()"
    />
    <span class="page-total">/ {{ store.pageCount }}</span>
    <n-button
      size="small"
      quaternary
      :aria-label="t('convert.layout.nextPage')"
      :disabled="!store.canNextPage || disabled"
      @click="store.nextPage()"
    >
      <template #icon>
        <n-icon><ChevronForwardOutline /></n-icon>
      </template>
    </n-button>
    <n-popover
      v-if="warnings.length"
      trigger="click"
      placement="bottom-start"
      :width="280"
    >
      <template #trigger>
        <button
          class="part-warning"
          type="button"
          :title="warnings.join(' · ')"
          :aria-label="t('recognize.status.review')"
        >
          <n-icon size="16"><WarningOutline /></n-icon>
        </button>
      </template>
      <div
        v-for="warning in warnings"
        :key="warning"
      >{{ warning }}</div>
    </n-popover>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { ChevronBackOutline, ChevronForwardOutline, WarningOutline } from '@vicons/ionicons5'
import { NButton, NIcon, NPopover } from 'naive-ui'
import { present, t } from '../i18n'
import { movementWarnings } from '../utils/recognitionResults'
import { useWorkspaceStore } from '../stores/workspace'
import PageNumberInput from './PageNumberInput.vue'

const props = defineProps<{ index: number; disabled: boolean }>()
const store = useWorkspaceStore()
const warnings = computed(() => movementWarnings(store.currentPage?.errorMessage).map(present))

function selectPage(pageNumber: number): void {
  // 原谱页码从当前批次的第 1 页开始，不能直接用作工作台的全局下标。
  const page = store.currentBatchPages[pageNumber - 1]
  if (page && !props.disabled) store.selectPageById(page.id)
}
</script>

<style scoped>
.part-warning {
  display: inline-flex;
  padding: 4px;
  border: 0;
  background: transparent;
  color: var(--warning);
  cursor: pointer;
}

.original-page-input {
  width: 38px;
  padding-inline: 3px;
}

.page-total {
  margin-left: 2px;
  font-size: 12px;
  color: var(--text-tertiary);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
</style>
