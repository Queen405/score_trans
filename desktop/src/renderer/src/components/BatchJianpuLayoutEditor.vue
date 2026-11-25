<template>
  <div class="batch-layout-editor">
    <header class="batch-layout-header">
      <div>
        <h3>{{ t('convert.layout.title') }}</h3>
        <span class="batch-layout-mode">
          {{ mode === 'global' ? t('convert.layout.followGlobal') : t('convert.layout.independent') }}
        </span>
      </div>
      <n-button
        size="tiny"
        quaternary
        :disabled="applying"
        @click="emit('restore-global')"
      >
        {{ t('convert.layout.restoreGlobal') }}
      </n-button>
    </header>

    <div class="batch-layout-body">
      <jianpu-layout-settings-panel
        :model-value="modelValue"
        compact
        @update:model-value="emit('update:modelValue', $event)"
      />
    </div>

    <footer class="batch-layout-footer">
      <div
        class="batch-layout-status"
        :class="{ error: !!error }"
        role="status"
      >
        <n-spin
          v-if="loading"
          size="small"
        />
        <span>{{ statusText }}</span>
      </div>
      <div class="batch-layout-actions">
        <n-button
          size="small"
          :disabled="applying"
          @click="emit('cancel')"
        >
          {{ t('common.action.cancel') }}
        </n-button>
        <n-button
          size="small"
          type="primary"
          :loading="applying"
          :disabled="!canApply"
          @click="emit('apply')"
        >
          {{ t('common.action.apply') }}
        </n-button>
      </div>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { NButton, NSpin } from 'naive-ui'
import { t } from '../i18n'
import type { JianpuLayoutConfig } from '../utils/jianpuLayout'
import JianpuLayoutSettingsPanel from './settings/JianpuLayoutSettingsPanel.vue'

const props = defineProps<{
  modelValue: JianpuLayoutConfig
  mode: 'override' | 'global'
  loading: boolean
  applying: boolean
  canApply: boolean
  error: string
}>()
const emit = defineEmits<{
  'update:modelValue': [value: JianpuLayoutConfig]
  cancel: []
  apply: []
  'restore-global': []
}>()

const statusText = computed(() => {
  if (props.error) return props.error
  if (props.loading) return t('convert.layout.previewLoading')
  if (props.mode === 'global') return t('convert.layout.applyGlobalHint')
  return t('convert.layout.previewHint')
})
</script>

<style scoped>
.batch-layout-editor {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  background: var(--bg-elevated);
}

.batch-layout-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
}

.batch-layout-header h3 {
  margin: 0 0 4px;
  color: var(--text-primary);
  font-size: 14px;
}

.batch-layout-mode {
  color: var(--text-tertiary);
  font-size: 11px;
}

.batch-layout-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 4px 14px 16px;
}

.batch-layout-body :deep(.sv-section) {
  padding: 14px 0;
}

.batch-layout-body :deep(.sv-section-heading) {
  margin-bottom: 10px;
}

.batch-layout-body :deep(.sv-form-stack) {
  gap: 12px;
}

.batch-layout-body :deep(.sv-form-row) {
  grid-template-columns: minmax(108px, 0.42fr) minmax(0, 1fr);
  gap: 12px;
}

.batch-layout-body :deep(.sv-form-control) {
  min-width: 0;
}

.batch-layout-body :deep(.sv-layout-control) {
  grid-template-columns: minmax(64px, 1fr) 112px;
  gap: 10px;
}


.batch-layout-footer {
  flex-shrink: 0;
  padding: 10px 14px;
  border-top: 1px solid var(--border);
  background: var(--bg-surface);
}

.batch-layout-status {
  min-height: 24px;
  display: flex;
  align-items: center;
  gap: 7px;
  margin-bottom: 8px;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.5;
}

.batch-layout-status.error {
  color: var(--error);
}

.batch-layout-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

@media (max-width: 1100px) {
  .batch-layout-body :deep(.sv-layout-control) {
    grid-template-columns: 1fr;
  }
}
</style>
