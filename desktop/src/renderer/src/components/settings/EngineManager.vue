<template>
  <section class="engine-manager">
    <header>
      <span>{{ t('settings.engine.title') }}</span>
      <small>{{ keys.length }}</small>
      <NButton
        size="small"
        quaternary
        :disabled="busy"
        @click="run(selected, 'check')"
      >
        {{ t('settings.engine.check') }}
      </NButton>
    </header>
    <SettingsFormRow
      v-for="key in displayKeys"
      :key="key"
      :label="names[key]"
    >
      <template #description>
        <span class="engine-version">
          {{ state.installed?.[key] || t('settings.engine.missing') }}
          <template v-if="state.available?.[key]"> → {{ state.available[key]?.version }}</template>
          <template v-if="key === 'copista-cuda' && state.gpu"> · NVIDIA</template>
        </span>
      </template>
      <div class="engine-directory">
        <PathSettingControl
          :model-value="directory(key)"
          :label="names[key]"
          placeholder=""
          allow-open
        />
        <div class="engine-actions">
          <NButton
            v-if="state.busy === key"
            size="small"
            type="primary"
            text
            @click="run(key, 'cancel')"
          >
            {{ state.progress }}% · {{ t('settings.engine.cancel') }}
          </NButton>
          <NButton
            v-else-if="!state.installed?.[key]"
            text
            type="primary"
            size="small"
            :disabled="busy"
            @click="install(key)"
          >
            {{ t('settings.engine.install') }}
          </NButton>
          <span
            v-if="selected === key"
            class="engine-default"
          >
            <span aria-hidden="true">✓</span>{{ t('settings.engine.default') }}
          </span>
          <NButton
            v-else
            size="small"
            quaternary
            :disabled="busy"
            @click="run(key, 'default')"
          >
            {{ t('settings.engine.choose') }}
          </NButton>
          <NButton
            size="small"
            quaternary
            @click="emit('configure', key === 'audiveris' ? 'audiveris' : 'copista')"
          >
            {{ t('settings.engine.configure') }}
          </NButton>
          <NDropdown
            trigger="click"
            :options="actions(key)"
            :disabled="busy"
            @select="action(key, $event)"
          >
            <NButton
              size="small"
              quaternary
              :disabled="busy"
              :loading="changing === key"
              :aria-label="names[key] + ' · ' + t('settings.engine.more')"
            >
              •••
            </NButton>
          </NDropdown>
        </div>
      </div>
    </SettingsFormRow>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { NButton, NDropdown, useDialog } from 'naive-ui'
import type { Engine } from '../../api/engines'
import { t } from '../../i18n'
import { useEngines } from '../../composables/useEngines'
import PathSettingControl from './PathSettingControl.vue'
import SettingsFormRow from './SettingsFormRow.vue'

const emit = defineEmits<{ configure: [tab: 'audiveris' | 'copista'] }>()
const dialog = useDialog()
const { state, keys, names, selected, run, install, directory, changing, chooseDirectory } = useEngines()
const displayKeys: Engine[] = [...keys.filter(key => key !== 'audiveris'), 'audiveris']
const busy = computed(() => !!state.value.busy || changing.value !== null)

function actions(key: Engine) {
  const items = [{ key: 'browse', label: t('settings.engine.browse') }]
  if (state.value.directories?.[key]) items.push({ key: 'reset', label: t('settings.engine.resetPath') })
  if (state.value.installed?.[key]) {
    items.push({ key: 'update', label: t('settings.engine.update') }, { key: 'remove', label: t('settings.engine.remove') })
  }
  return items
}

function action(key: Engine, item: string) {
  if (busy.value) return
  if (item === 'browse' || item === 'reset') void chooseDirectory(key, item === 'reset')
  if (item === 'update') void install(key)
  if (item === 'remove') dialog.warning({
    title: names[key],
    content: t('settings.engine.removeConfirm'),
    positiveText: t('settings.engine.remove'),
    negativeText: t('common.action.cancel'),
    onPositiveClick: () => run(key, 'remove'),
  })
}
</script>

<style scoped>
header {
  display: flex;
  align-items: center;
  gap: 7px;
  min-height: 36px;
  padding: 3px var(--sv-pad);
  background: var(--sv-soft);
  border-bottom: 1px solid var(--sv-line);
  color: var(--text-secondary);
  font-size: 13.5px;
  font-weight: 610;
}
header .n-button { margin-left: auto; }
header small, .engine-version {
  color: var(--sv-muted);
  font-size: 12px;
  font-weight: 400;
  font-variant-numeric: tabular-nums;
}
.engine-version { display: block; margin-top: 2px; }
.engine-directory, .engine-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.engine-directory { width: 100%; min-width: 0; }
.engine-directory .sv-path-input { flex: 1; min-width: 0; }
.engine-actions { flex-wrap: wrap; justify-content: flex-end; gap: 4px; }
.engine-default {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-width: 72px;
  height: 24px;
  border-radius: 5px;
  background: color-mix(in srgb, var(--accent) 14%, transparent);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 25%, transparent);
  font-size: 12px;
  font-weight: 600;
  color: var(--accent);
}
@container (max-width: 900px) {
  .engine-directory { flex-direction: column; align-items: stretch; gap: 5px; }
  .engine-actions { justify-content: flex-start; }
}
@container (max-width: 575px) {
  .engine-version { display: inline; margin-left: 10px; }
}
</style>
