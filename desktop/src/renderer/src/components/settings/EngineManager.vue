<template>
  <section class="engine-manager">
    <header>
      <strong>{{ t('settings.engine.title') }}</strong>
      <NButton size="small" :disabled="busy" @click="run(selected, 'check')">
        {{ t('settings.engine.check') }}
      </NButton>
    </header>
    <SettingsFormRow v-for="key in keys" :key="key" :label="names[key]">
      <div class="engine-directory">
        <PathSettingControl :model-value="directory(key)" :label="names[key]" placeholder="" allow-open />
        <div class="engine-actions">
          <span>
            {{ state.installed?.[key] || t('settings.engine.missing') }}
            <template v-if="state.available?.[key]"> → {{ state.available[key]?.version }}</template>
            <template v-if="key === 'copista-cuda' && state.gpu"> · NVIDIA</template>
          </span>
          <NButton v-if="state.busy === key" size="small" text @click="run(key, 'cancel')">
            {{ state.progress }}% · {{ t('settings.engine.cancel') }}
          </NButton>
          <NButton v-else-if="!state.installed?.[key]" text size="small" :disabled="busy" @click="install(key)">
            {{ t('settings.engine.install') }}
          </NButton>
          <b v-if="selected === key">{{ t('settings.engine.default') }}</b>
          <NButton v-else size="small" text :disabled="busy" @click="run(key, 'default')">
            {{ t('settings.engine.choose') }}
          </NButton>
          <NButton size="small" text @click="emit('configure', key === 'audiveris' ? 'audiveris' : 'copista')">
            {{ t('settings.engine.configure') }}
          </NButton>
          <NDropdown trigger="click" :options="actions(key)" :disabled="busy" @select="action(key, $event)">
            <NButton
              size="small" quaternary :disabled="busy" :loading="changing === key"
              :aria-label="names[key] + ' · ' + t('settings.engine.more')"
            >•••</NButton>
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
header, .engine-actions { display: flex; align-items: center; justify-content: space-between; gap: 14px; flex-wrap: wrap; }
header { padding: 10px var(--sv-pad); border-bottom: 1px solid var(--sv-edge); }
.engine-directory { width: 100%; min-width: 0; }
.engine-actions { margin-top: 4px; font-size: 12px; color: var(--text-secondary); justify-content: flex-end; row-gap: 5px; }
.engine-actions span { margin-right: auto; overflow-wrap: anywhere; }
.engine-actions b { color: var(--accent); background: var(--sv-soft); border-radius: 4px; padding: 1px 7px; }
</style>
