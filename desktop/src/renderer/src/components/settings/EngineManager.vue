<template>
  <section class="engine-manager">
    <header>
      <strong>{{ t('settings.engine.title') }}</strong>
      <NButton size="small" :disabled="!!state.busy" @click="run(selected, 'check')">
        {{ t('settings.engine.check') }}
      </NButton>
    </header>
    <div v-for="key in keys" :key="key" class="engine-item">
      <div>
        <b>{{ names[key] }}</b>
        <small>{{ state.installed?.[key] || t('settings.engine.missing') }}
          <template v-if="state.available?.[key]"> → {{ state.available[key]?.version }}</template>
          <template v-if="key === 'copista-cuda' && state.gpu"> · NVIDIA</template>
        </small>
      </div>
      <div class="engine-directory">
        <span :title="directory(key)" dir="ltr">{{ directory(key) }}</span>
        <NButton
          size="small"
          :disabled="!!state.busy || changing !== null"
          :loading="changing === key"
          :aria-label="names[key] + ' · ' + t('settings.engine.browse')"
          @click="chooseDirectory(key)"
        >
          <template #icon><NIcon :component="FolderOpenOutline" /></template>
          {{ t('settings.engine.browse') }}
        </NButton>
        <NButton
          v-if="state.directories?.[key]"
          size="small" text
          :disabled="!!state.busy || changing !== null"
          @click="chooseDirectory(key, true)"
        >{{ t('settings.engine.resetPath') }}</NButton>
      </div>
      <NButton size="small" :disabled="!!state.busy || selected === key" @click="run(key, 'default')">
        {{ t(selected === key ? 'settings.engine.default' : 'settings.engine.choose') }}
      </NButton>
      <NButton v-if="state.busy === key" size="small" @click="run(key, 'cancel')">
        {{ state.progress }}% · {{ t('settings.engine.cancel') }}
      </NButton>
      <NButton v-else size="small" secondary :disabled="!!state.busy" @click="install(key)">
        {{ t(state.installed?.[key] ? 'settings.engine.update' : 'settings.engine.install') }}
      </NButton>
      <NPopconfirm v-if="state.installed?.[key]" @positive-click="run(key, 'remove')">
        <template #trigger>
          <NButton size="small" text :disabled="!!state.busy">{{ t('settings.engine.remove') }}</NButton>
        </template>
        {{ t('settings.engine.removeConfirm') }}
      </NPopconfirm>
    </div>
    <small>{{ t('settings.engine.hint') }}</small>
  </section>
</template>
<script setup lang="ts">
import { FolderOpenOutline } from '@vicons/ionicons5'
import { NButton, NIcon, NPopconfirm } from 'naive-ui'
import { t } from '../../i18n'
import { useEngines } from '../../composables/useEngines'
const { state, keys, names, selected, run, install, directory, changing, chooseDirectory } = useEngines()
</script>
<style scoped>
.engine-manager { margin: 12px 0 22px; padding: 16px; border: 1px solid var(--border); border-radius: 10px }
header,.engine-item { display:flex; align-items:center; flex-wrap:wrap; gap:10px; justify-content:space-between }
.engine-item { margin: 12px 0; padding-top: 12px; border-top: 1px solid var(--border) }
.engine-item > div:first-child { flex: 0 1 180px }
.engine-directory { display:flex; align-items:center; gap:10px; min-width:0; flex:1 1 310px }
.engine-directory span { flex:1; min-width:0; overflow:hidden; white-space:nowrap; text-overflow:ellipsis; font-size:12px; color:var(--text-secondary) }
@media (max-width: 1120px) {
  .engine-directory { order:1; flex-basis:100% }
  .engine-item > div:first-child { margin-right:auto }
}
small { display:block; opacity:.72 }
</style>
