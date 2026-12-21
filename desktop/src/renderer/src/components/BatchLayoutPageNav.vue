<template>
  <div
    v-if="pageCount"
    class="batch-layout-page-nav"
  >
    <n-button
      size="small"
      quaternary
      circle
      :disabled="pageIndex <= 0"
      :aria-label="t('convert.layout.previousPage')"
      @click="emit('update:pageIndex', pageIndex - 1)"
    >
      <template #icon>
        <n-icon><ChevronBackOutline /></n-icon>
      </template>
    </n-button>
    <n-input-number
      class="batch-layout-page-input"
      :value="pageIndex + 1"
      :min="1"
      :max="Math.max(1, pageCount)"
      :show-button="false"
      size="small"
      @update:value="jumpToPage"
    />
    <span class="batch-layout-page-count">/ {{ pageCount }}</span>
    <n-button
      size="small"
      quaternary
      circle
      :disabled="pageIndex >= pageCount - 1"
      :aria-label="t('convert.layout.nextPage')"
      @click="emit('update:pageIndex', pageIndex + 1)"
    >
      <template #icon>
        <n-icon><ChevronForwardOutline /></n-icon>
      </template>
    </n-button>
  </div>
</template>

<script setup lang="ts">
import { NButton, NIcon, NInputNumber } from 'naive-ui'
import { ChevronBackOutline, ChevronForwardOutline } from '@vicons/ionicons5'
import { t } from '../i18n'

const props = defineProps<{ pageIndex: number; pageCount: number }>()
const emit = defineEmits<{ 'update:pageIndex': [value: number] }>()

function jumpToPage(value: number | null): void {
  if (value === null) return
  const page = Math.max(1, Math.min(props.pageCount, Math.trunc(value)))
  emit('update:pageIndex', page - 1)
}
</script>

<style scoped>
.batch-layout-page-nav {
  display: flex;
  align-items: center;
  gap: 5px;
}

.batch-layout-page-input {
  width: 52px;
  text-align: center;
}

.batch-layout-page-count {
  min-width: 28px;
  color: var(--text-tertiary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}
</style>
