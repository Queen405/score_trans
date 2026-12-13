<template>
  <WorkspacePageNavigator
    :aria-label="t('convert.panel.originalStaff')"
    :label="t('convert.toolbar.originalPage')"
    :index="index"
    :count="store.pageCount"
    :can-prev="store.canPrevPage"
    :can-next="store.canNextPage"
    :disabled="disabled"
    @confirm="selectPage"
    @step="$event < 0 ? store.prevPage() : store.nextPage()"
  >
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
          <n-icon size="16">
            <WarningOutline />
          </n-icon>
        </button>
      </template>
      <div
        v-for="warning in warnings"
        :key="warning"
      >
        {{ warning }}
      </div>
    </n-popover>
  </WorkspacePageNavigator>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { WarningOutline } from '@vicons/ionicons5'
import { NIcon, NPopover } from 'naive-ui'
import { present, t } from '../i18n'
import { movementWarnings } from '../utils/recognitionResults'
import { useWorkspaceStore } from '../stores/workspace'
import WorkspacePageNavigator from './WorkspacePageNavigator.vue'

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
</style>
