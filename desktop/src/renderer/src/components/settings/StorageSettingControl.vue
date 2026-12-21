<template>
  <PathSettingControl
    v-if="field === 'dataDir' || field === 'cacheDir'"
    v-model="settings.draft[field]"
    :label="label"
    :placeholder="t(field === 'dataDir' ? 'settings.storage.userDataPlaceholder' : 'settings.storage.cachePlaceholder')"
    :directory-field="field"
    allow-open
  />
  <template v-else>
    <span class="sv-usage">{{ cacheSizeLabel }}</span>
    <button
      type="button"
      class="sv-icon-button"
      :disabled="settings.cacheSizeLoading || clearingCache"
      :aria-label="t('settings.storage.refresh')"
      :title="t('settings.storage.refresh')"
      @click="settings.loadCacheSize()"
    >
      <NIcon :component="RefreshOutline" />
    </button>
    <NPopconfirm
      :positive-text="t('settings.storage.clear')"
      :negative-text="t('common.action.cancel')"
      @positive-click="clearCache"
    >
      <template #trigger>
        <button
          class="sv-action"
          type="button"
          :disabled="clearingCache || settings.cacheSizeLoading"
        >
          <NIcon :component="TrashOutline" />
          {{ t('settings.storage.clear') }}
        </button>
      </template>
      {{ t('settings.storage.clearConfirm') }}
    </NPopconfirm>
    <button
      v-if="settings.storageRestartRequired"
      type="button"
      class="sv-action"
      :title="t('settings.storage.restartNotice')"
      @click="restartApp"
    >
      {{ t('settings.view.restartNow') }}
    </button>
  </template>
</template>

<script setup lang="ts">
import { notice, errorNotice } from '../../i18n/notice'
import { computed, ref } from 'vue'
import { NIcon, NPopconfirm, useMessage } from 'naive-ui'
import { RefreshOutline, TrashOutline } from '@vicons/ionicons5'
import { useLogStore } from '../../stores/log'
import { useSettingsStore } from '../../stores/settings'
import { present } from '../../i18n'
import { useSettingsText } from './useSettingsText'
import type { SettingId } from './settingsCatalog'
import PathSettingControl from './PathSettingControl.vue'

defineProps<{ field: SettingId; label: string }>()
const t = useSettingsText()
const settings = useSettingsStore()
const log = useLogStore()
const message = useMessage()
const clearingCache = ref(false)

const cacheSizeLabel = computed(() =>
  settings.cacheSizeLoading && !settings.cacheSizeAvailable
    ? t('settings.view.loading')
    : settings.cacheSizeError
      ? t('settings.storage.usageFailed')
      : settings.cacheSizeAvailable
        ? formatBytes(settings.cacheSizeBytes)
        : t('settings.storage.usageUnknown'),
)

async function clearCache(): Promise<void> {
  clearingCache.value = true
  try {
    const result = await settings.clearCache()
    log.addLog(notice('settings.storage.clearedLog', { size: formatBytes(result.freed_bytes) }))
    message.success(t('settings.storage.cleared', { size: formatBytes(result.freed_bytes) }))
  } catch (error: unknown) {
    const text = errorNotice(error)
    log.addError(notice('settings.storage.clearFailed', { text }))
    message.error(present(text))
  } finally {
    clearingCache.value = false
  }
}

async function restartApp(): Promise<void> {
  await settings.relaunchApp()
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  let value = bytes
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(value >= 10 || unit === 0 ? 0 : 1)} ${units[unit]}`
}
</script>
