<template>
  <div class="sv-panel">
    <section class="sv-section">
      <div class="sv-section-heading">
        <h3>{{ t('settings.storage.location') }}</h3>
      </div>

      <div class="sv-form-stack">
        <settings-form-row
          :label="t('settings.storage.userData')"
        >
          <directory-setting-input
            v-model="settings.draft.dataDir"
            :placeholder="t('settings.storage.userDataPlaceholder')"
          />
        </settings-form-row>

        <settings-form-row
          :label="t('settings.storage.cache')"
        >
          <directory-setting-input
            v-model="settings.draft.cacheDir"
            :placeholder="t('settings.storage.cachePlaceholder')"
          />
        </settings-form-row>
      </div>
    </section>

    <div class="sv-section-divider" />

    <section class="sv-section">
      <div class="sv-section-heading">
        <h3>{{ t('settings.storage.management') }}</h3>
      </div>

      <div class="sv-storage-summary">
        <div>
          <span>{{ t('settings.storage.currentUsage') }}</span>
          <strong>{{ cacheSizeLabel }}</strong>
          <n-button
            v-if="settings.cacheSizeError"
            text
            size="tiny"
            @click="settings.loadCacheSize()"
          >
            {{ t('settings.view.reload') }}
          </n-button>
        </div>
        <n-popconfirm @positive-click="clearCache">
          <template #trigger>
            <n-button
              size="small"
              secondary
              :loading="clearingCache"
            >
              {{ t('settings.storage.clear') }}
            </n-button>
          </template>
          {{ t('settings.storage.clearConfirm') }}
        </n-popconfirm>
      </div>

      <n-alert
        v-if="settings.storageRestartRequired"
        class="sv-inline-alert"
        type="warning"
        size="small"
      >
        <div class="sv-alert-content">
          <span>{{ t('settings.storage.restartNotice') }}</span>
          <n-button
            size="tiny"
            type="warning"
            secondary
            @click="restartApp"
          >
            {{ t('settings.view.restartNow') }}
          </n-button>
        </div>
      </n-alert>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  NAlert,
  NButton,
  NPopconfirm,
  useMessage,
} from 'naive-ui'
import { useLogStore } from '../../stores/log'
import { useSettingsStore } from '../../stores/settings'
import { notice, errorNotice } from '../../i18n/notice'
import { t, present } from '../../i18n'
import SettingsFormRow from './SettingsFormRow.vue'
import DirectorySettingInput from './DirectorySettingInput.vue'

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
