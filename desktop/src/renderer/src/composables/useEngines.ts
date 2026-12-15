import { computed, onMounted, ref } from 'vue'
import { useDialog, useMessage } from 'naive-ui'
import { changeEngine, engineStatus, type Engine, type EngineAction } from '../api/engines'
import { t } from '../i18n'

import { engineState as state, selectedEngine as selected } from '../stores/engineState'
const names: Record<Engine, string> = {
  audiveris: 'Audiveris', 'copista-cpu': 'Copista-28m · CPU', 'copista-cuda': 'Copista-28m · CUDA',
}
const keys = Object.keys(names) as Engine[]
const options = computed(() => keys.map(key => ({
  key, label: names[key] + (state.value.installed?.[key] ? '' : ' · ' + t('settings.engine.missing')) + (selected.value === key ? ' · ' + t('settings.engine.default') : ''),
})))

export function useEngines() {
  const message = useMessage()
  const dialog = useDialog()
  async function refresh() {
    const result = await engineStatus()
    if (result.data) state.value = result.data
    else message.error(result.error.message)
  }
  onMounted(refresh)
  async function run(engine: Engine, action: EngineAction['action'], path?: string) {
    const timer = action === 'install' || action === 'directory' ? window.setInterval(refresh, 600) : undefined
    try {
      const result = await changeEngine({ engine, action, directory: path })
      if (result.error) {
        message.error(result.error.message)
        return false
      }
      state.value = result.data
      if (state.value.error) message.error(state.value.error)
      return !state.value.error
    } finally {
      window.clearInterval(timer)
    }
  }
  const changing = ref<Engine | null>(null)
  const directory = (key: Engine) => state.value.directories?.[key] ?? state.value.default_directory ?? ''

  async function chooseDirectory(key: Engine, reset = false) {
    if (changing.value || state.value.busy) return
    changing.value = key
    try {
      const path = reset ? '' : await window.api.selectDirectory()
      if (!reset && !path) return
      if (state.value.installed?.[key]) {
        const confirmed = await new Promise<boolean>(resolve => dialog.info({
          title: names[key],
          content: t('settings.engine.copy', { path: path || state.value.default_directory || '' }),
          positiveText: t('common.action.continue'),
          negativeText: t('common.action.cancel'),
          onPositiveClick: () => resolve(true),
          onAfterLeave: () => resolve(false),
        }))
        if (!confirmed) return
      }
      if (await run(key, 'directory', path || '')) message.success(t('settings.engine.changed'))
    } catch (error) {
      message.error(error instanceof Error ? error.message : String(error))
    } finally {
      changing.value = null
    }
  }

  async function install(engine: Engine) {
    if (!await run(engine, 'check')) return false
    const release = state.value.available?.[engine]
    if (!release) {
      message.warning(t('settings.engine.unsupported'))
      return false
    }
    const parts = Object.values(release.components)
    const mb = (field: 'size' | 'expanded') => Math.ceil(parts.reduce((n, item) => n + item[field], 0) / 1e6)
    const ok = await new Promise<boolean>(resolve => dialog.info({
      title: names[engine] + ' ' + release.version,
      content: t('settings.engine.confirm', { download: mb('size'), space: mb('expanded') }),
      positiveText: t('settings.engine.install'),
      negativeText: t('settings.engine.cancel'),
      onPositiveClick: () => resolve(true),
      onAfterLeave: () => resolve(false),
    }))
    return ok && await run(engine, 'install')
  }
  return { state, names, keys, selected, options, install, run, refresh, directory, changing, chooseDirectory }
}
