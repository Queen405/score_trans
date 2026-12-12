<template>
  <div class="sv-panel">
    <section
      v-for="(service, index) in services"
      :key="service.kind"
      class="sv-section"
    >
      <div
        v-if="index"
        class="sv-section-divider"
      />
      <div class="sv-section-heading">
        <h3>{{ service.title }}</h3>
        <span :class="['sv-status', `is-${providerStatus(service.kind).tone}`]">
          <span class="sv-status-dot" />
          {{ providerStatus(service.kind).label }}
        </span>
      </div>

      <div class="sv-form-stack">
        <settings-form-row :label="t('settings.service.provider')">
          <n-select
            v-model:value="settings.draft.providers[service.kind].provider"
            :options="providerOptions(service.kind)"
            :loading="settings.providerDetailLoading[service.kind]"
            size="small"
          />
        </settings-form-row>

        <settings-form-row
          :label="t('settings.service.apiKey')"
        >
          <n-input
            v-model:value="settings.draft.providers[service.kind].apiKey"
            type="password"
            show-password-on="click"
            :placeholder="
              settings.draftProviderDetails[service.kind].apiKeySet
                ? t('settings.service.apiKeyReplacePlaceholder')
                : t('settings.service.apiKeyPlaceholder')
            "
            size="small"
          />
        </settings-form-row>

        <settings-form-row
          v-if="settings.draftProviderDetails[service.kind].model"
          :label="t('settings.service.currentModel')"
        >
          <div class="sv-readonly-value">
            {{ settings.draftProviderDetails[service.kind].model }}
          </div>
        </settings-form-row>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, watch } from 'vue'
import { NInput, NSelect, useMessage } from 'naive-ui'
import { useLogStore } from '../../stores/log'
import { t } from '../../i18n'
import { useSettingsStore } from '../../stores/settings'
import { providerKinds, type ProviderKind } from '../../stores/settingsDraft'
import SettingsFormRow from './SettingsFormRow.vue'

const settings = useSettingsStore()
const log = useLogStore()
const message = useMessage()
const services = computed(() => providerKinds.map(kind => ({ kind, title: t(`settings.service.${kind}`) })))

for (const kind of providerKinds) {
  watch(() => settings.draft.providers[kind].provider, () => refreshProviderDetails(kind))
}

function providerOptions(kind: ProviderKind) {
  return settings.providerOptions[kind].map(({ id, label }) => ({ label, value: id }))
}

function providerStatus(kind: ProviderKind): {
  label: string
  tone: 'saved' | 'pending' | 'empty' | 'loading' | 'error'
} {
  if (settings.providerDetailLoading[kind]) {
    return { label: t('settings.service.statusLoading'), tone: 'loading' }
  }
  if (settings.providerDetailError[kind]) {
    return { label: t('settings.service.statusError'), tone: 'error' }
  }
  if (settings.draft.providers[kind].apiKey !== settings.savedProviders[kind].apiKey) {
    return { label: t('settings.service.statusPending'), tone: 'pending' }
  }
  if (settings.draftProviderDetails[kind].apiKeySet) {
    return { label: t('settings.service.statusSaved'), tone: 'saved' }
  }
  return { label: t('settings.service.statusEmpty'), tone: 'empty' }
}

function refreshProviderDetails(kind: ProviderKind): void {
  if (!settings.draftReady) return
  void settings.loadDraftProviderDetails(kind).catch((error: unknown) => {
    const text = error instanceof Error ? error.message : String(error)
    log.addError(t('settings.service.loadFailed', { text }))
    message.error(text)
  })
}
</script>
