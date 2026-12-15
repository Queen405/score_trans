<template>
  <n-modal
    v-model:show="show"
    preset="card"
    :style="{ width: 'min(440px, calc(100vw - 48px))' }"
    :title="t('convert.discard.title')"
    :bordered="false"
    :mask-closable="false"
    :closable="false"
    @esc="!busy && $emit('settle', false)"
  >
    <p class="discard-confirm-copy">
      {{ action === 'newJianpu'
        ? t('convert.discard.bodyNewJianpu')
        : t('convert.discard.body', { action: actionLabel }) }}
    </p>
    <template #footer>
      <div class="discard-confirm-actions">
        <n-button
          :disabled="busy"
          @click="$emit('settle', false)"
        >
          {{ t('common.action.cancel') }}
        </n-button>
        <n-button
          type="warning"
          :disabled="busy"
          @click="$emit('settle', true)"
        >
          {{ action === 'newJianpu'
            ? t('convert.discard.discardAndNew')
            : t('common.action.continue') }}
        </n-button>
        <n-button
          v-if="action === 'newJianpu'"
          type="primary"
          :loading="busy"
          @click="$emit('save')"
        >
          {{ t('convert.discard.saveAndNew') }}
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<script setup lang="ts">
import { NButton, NModal } from 'naive-ui'
import { t } from '../i18n'

const show = defineModel<boolean>('show', { required: true })
defineProps<{ action: 'reset' | 'restore' | 'newJianpu'; actionLabel: string; busy: boolean }>()
defineEmits<{ settle: [confirmed: boolean]; save: [] }>()
</script>

<style scoped>
.discard-confirm-copy {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.discard-confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
</style>
