<template>
  <template v-if="field === 'provider'">
    <NSelect
      class="sv-provider-select"
      :value="config.provider"
      :options="options"
      :loading="loading"
      :aria-label="label"
      size="small"
      @update:value="onProvider"
    />
    <div class="sv-provider-links">
      <button
        type="button"
        class="sv-icon-button"
        :disabled="!links.keys"
        :title="keyTitle"
        :aria-label="keyTitle"
        @click="links.keys && openLink(links.keys)"
      >
        <NIcon :component="OpenOutline" />
      </button>
      <button
        type="button"
        class="sv-icon-button"
        :title="t('settings.service.keyGuide')"
        :aria-label="t('settings.service.keyGuide')"
        @click="openLink(links.guide)"
      >
        <NIcon :component="HelpCircleOutline" />
      </button>
    </div>
  </template>
  <template v-else-if="field === 'model'">
    <button
      v-if="settings.providerDetailError[kind]"
      class="sv-action"
      @click="reload"
    >
      {{ t('settings.view.reload') }}
    </button>
    <span
      v-else
      class="sv-readonly-value"
    >{{ loading ? t('settings.view.loading') : details.model || '—' }}</span>
  </template>
  <div
    v-else
    class="sv-key"
  >
    <NInput
      :value="config.apiKey"
      type="password"
      show-password-on="click"
      :disabled="loading || !!settings.providerDetailError[kind]"
      :input-props="{ 'aria-label': label, autocomplete: 'new-password' }"
      :placeholder="t('settings.service.apiKeyPlaceholder')"
      size="small"
      @update:value="settings.setDraftApiKey(kind, $event)"
    />
    <NPopconfirm
      v-if="config.apiKey"
      :positive-text="t('settings.service.remove')"
      :negative-text="t('common.action.cancel')"
      @positive-click="settings.setDraftApiKey(kind, '')"
    >
      <template #trigger>
        <button
          type="button"
          class="sv-action"
        >
          {{ t('settings.service.remove') }}
        </button>
      </template>
      {{ t(settings.sharedProviderKinds(kind).length > 1 ? 'settings.service.removeShared' : 'settings.service.removeConfirm') }}
    </NPopconfirm>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { HelpCircleOutline, OpenOutline } from '@vicons/ionicons5'
import { NIcon, NInput, NPopconfirm, NSelect, useMessage } from 'naive-ui'
import { notice, errorNotice } from '../../i18n/notice'
import { present } from '../../i18n'
import { useLogStore } from '../../stores/log'
import { useSettingsStore } from '../../stores/settings'
import type { ProviderKind } from '../../stores/settingsDraft'
import { useSettingsTranslation } from './useSettingsText'
import { englishProviderName, providerKeyLinks, type SettingId } from './settingsCatalog'

const props = defineProps<{ kind: ProviderKind; field: SettingId; label: string }>()
const settings = useSettingsStore()
const log = useLogStore()
const message = useMessage()
const { language, t } = useSettingsTranslation()
const config = computed(() => settings.draft.providers[props.kind])
const details = computed(() => settings.draftProviderDetails[props.kind])
const loading = computed(() => settings.providerDetailLoading[props.kind])
const options = computed(() => settings.providerOptions[props.kind].map(option => ({
  value: option.id,
  label: language.value === 'en-US' ? englishProviderName(option) : option.label,
})))

const links = computed(() => providerKeyLinks(config.value.provider, language.value))
const keyTitle = computed(() => {
  const provider = options.value.find(option => option.value === config.value.provider)?.label
  return links.value.keys
    ? t('settings.service.getKey', { provider: provider ?? config.value.provider })
    : t('settings.service.noKeyLink')
})

function openLink(url: string) {
  void window.api.openExternal(url).catch(error => message.error(present(errorNotice(error))))
}

function onProvider(id: string) {
  if (id === config.value.provider) return
  config.value.provider = id
  reload()
}

function reload() {
  void settings.loadDraftProviderDetails(props.kind).catch((error: unknown) => {
    const text = errorNotice(error)
    log.addError(notice('settings.service.loadFailed', { text }))
    message.error(present(text))
  })
}
</script>

<style scoped>
.sv-provider-select { min-width: 0; }
.sv-provider-links { display: flex; flex: none; gap: 4px; }
.sv-key { display: flex; align-items: center; gap: 10px; width: 100%; }
.sv-key .n-input { min-width: 0; flex: 1; }
.sv-readonly-value { font: 13px 'Cascadia Mono', Consolas, monospace; overflow-wrap: anywhere; }
</style>
