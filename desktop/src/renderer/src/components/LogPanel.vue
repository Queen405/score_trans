<template>
  <div
    ref="logContainer"
    class="log-panel"
  >
    <div
      v-for="entry in logStore.entries"
      :key="entry.id"
      class="log-line"
      :class="entry.level"
    >
      <span
        class="log-dot"
        :class="entry.level"
      />
      <span class="log-ts">{{ clock.format(entry.timestamp) }}</span>
      <div class="log-msg">
        {{ present(entry.message) }}
        <message-details :detail="technicalDetail(entry.message)" />
      </div>
      <copy-text-button :text="`${clock.format(entry.timestamp)} ${present(entry.message)}`" />
    </div>
    <div
      v-if="!logStore.entries.length"
      class="log-line info"
    >
      <span class="log-dot info" />
      <span class="log-msg empty">{{ t('components.logPanel.noLog') }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, nextTick } from 'vue'
import { useLogStore } from '../stores/log'
import { t, locale, present } from '../i18n'
import { technicalDetail } from '../i18n/notice'
import MessageDetails from './MessageDetails.vue'
import CopyTextButton from './CopyTextButton.vue'

const clock = computed(() => new Intl.DateTimeFormat(locale.value, {
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
}))
const logStore = useLogStore()
const logContainer = ref<HTMLDivElement>()

watch(
  () => logStore.entries.at(-1)?.id,
  async () => {
    const list = logContainer.value
    if (list && list.scrollHeight - list.scrollTop - list.clientHeight > 28) return
    await nextTick()
    if (logContainer.value) {
      logContainer.value.scrollTop = logContainer.value.scrollHeight
    }
  },
)
</script>

<style scoped>
.log-panel {
  font-family: 'Cascadia Code', 'Consolas', monospace;
  font-size: 11.5px;
  line-height: 1.7;
}

.log-line {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 1px 0;
}

.log-dot {
  flex-shrink: 0;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  margin-top: 7px;
  background: var(--text-tertiary);
}

.log-dot.info { background: var(--success); }
.log-dot.error { background: var(--danger); }
.log-dot.warn { background: var(--warning); }

.log-ts {
  flex-shrink: 0;
  font-size: 10px;
  color: var(--text-tertiary);
}

.log-msg {
  min-width: 0;
  flex: 1;
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}

.log-line :deep(.copy-text-button) {
  margin-top: -2px;
}

.log-msg.empty {
  color: var(--text-tertiary);
}

.log-line.error .log-msg {
  color: var(--danger);
}

.log-line.warn .log-msg {
  color: var(--warning);
}
</style>
