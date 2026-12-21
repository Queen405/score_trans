<template>
  <details
    v-if="detail"
    class="message-details"
    @click.stop
  >
    <summary>{{ t('issue.details') }}</summary>
    <div>
      <pre>{{ detail }}</pre>
      <copy-text-button
        :text="detail"
        :aria-label="t('issue.copyDetail')"
      />
    </div>
  </details>
</template>

<script setup lang="ts">
import { t } from '../i18n'
import CopyTextButton from './CopyTextButton.vue'

defineProps<{ detail?: string | null }>()
</script>

<style scoped>
.message-details { color: var(--text-secondary); font-size: 12px; }
summary { cursor: pointer; width: fit-content; }
.message-details div { display: flex; gap: 8px; padding: 4px 8px; border-left: 2px solid var(--border); }
pre { margin: 0; min-width: 0; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
