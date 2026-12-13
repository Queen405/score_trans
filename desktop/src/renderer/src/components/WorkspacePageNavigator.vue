<template>
  <div role="group">
    <n-button
      size="small"
      quaternary
      :aria-label="t('convert.layout.previousPage')"
      :disabled="!canPrev || disabled"
      @click="emit('step', -1)"
    >
      <template #icon>
        <n-icon>
          <ChevronBackOutline />
        </n-icon>
      </template>
    </n-button>
    <PageNumberInput
      class="page-input"
      :page="index + 1"
      :label="label"
      :max="count"
      :disabled="disabled"
      @confirm="emit('confirm', $event)"
      @step="emit('step', $event)"
    />
    <span class="page-total">/ {{ count }}</span>
    <n-button
      size="small"
      quaternary
      :aria-label="t('convert.layout.nextPage')"
      :disabled="!canNext || disabled"
      @click="emit('step', 1)"
    >
      <template #icon>
        <n-icon>
          <ChevronForwardOutline />
        </n-icon>
      </template>
    </n-button>
    <slot />
  </div>
</template>

<script setup lang="ts">
import { ChevronBackOutline, ChevronForwardOutline } from '@vicons/ionicons5'
import { NButton, NIcon } from 'naive-ui'
import { t } from '../i18n'
import PageNumberInput from './PageNumberInput.vue'

defineProps<{
  index: number
  count: number
  label: string
  canPrev: boolean
  canNext: boolean
  disabled: boolean
}>()
const emit = defineEmits<{
  confirm: [page: number]
  step: [delta: -1 | 1]
}>()
</script>

<style scoped>
.page-input {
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
