<template>
  <div class="editor-commands">
    <WorkspaceCommand
      size="tiny"
      :label="t('convert.toolbar.liveRender')"
      :aria-pressed="liveRenderEnabled"
      :disabled="layoutEditorOpen"
      @click="emit('toggleLive')"
    >
      <svg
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
    </WorkspaceCommand>
    <n-button
      size="tiny"
      quaternary
      :disabled="!canTranspose || layoutEditorOpen"
      @click="emit('transpose', 1)"
    >
      {{ t('convert.editor.octaveUp') }}
    </n-button>
    <n-button
      size="tiny"
      quaternary
      :disabled="!canTranspose || layoutEditorOpen"
      @click="emit('transpose', -1)"
    >
      {{ t('convert.editor.octaveDown') }}
    </n-button>
  </div>
</template>

<script setup lang="ts">
import { NButton } from 'naive-ui'
import { t } from '../i18n'
import WorkspaceCommand from './WorkspaceCommand.vue'

defineProps<{
  liveRenderEnabled: boolean
  layoutEditorOpen: boolean
  canTranspose: boolean
}>()

const emit = defineEmits<{
  toggleLive: []
  transpose: [direction: 1 | -1]
}>()
</script>

<style scoped>
.editor-commands {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 4px;
}

@container jianpu-editor (max-width: 300px) {
  .editor-commands {
    gap: 0;
  }

  .editor-commands .n-button {
    padding-inline: 2px;
    font-size: 11px;
  }
}
</style>
