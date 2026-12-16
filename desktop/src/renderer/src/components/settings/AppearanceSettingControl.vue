<template>
  <SettingsChoice
    v-if="field === 'locale'"
    v-model="draft.locale"
    :label="label"
    :options="LOCALE_OPTIONS"
  />
  <SettingsChoice
    v-else-if="field === 'startupPage'"
    v-model="draft.startupPage"
    :label="label"
    :options="startupPages"
  />
  <SettingsChoice
    v-else-if="field === 'themeMode'"
    v-model="draft.themeMode"
    :label="label"
    :options="themes"
    tiles
  />
  <NSwitch
    v-else-if="field === 'showRecognitionOverlay' || field === 'showOcrOverlay'"
    v-model:value="draft[field]"
    size="small"
    :aria-label="label"
  />
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { NSwitch } from 'naive-ui'
import { LOCALE_OPTIONS } from '../../i18n'
import { useSettingsStore } from '../../stores/settings'
import SettingsChoice from './SettingsChoice.vue'
import type { SettingId } from './settingsCatalog'
import { useSettingsText } from './useSettingsText'

defineProps<{ field: SettingId; label: string }>()
const { draft } = useSettingsStore()
const t = useSettingsText()
const startupPages = computed(() => [
  { label: t('app.nav.recognize'), value: 'recognize' },
  { label: t('app.nav.convert'), value: 'convert' },
] as const)
const themes = computed(() => [
  { label: t('settings.appearance.themeSystem'), value: 'system' },
  { label: t('settings.appearance.themeLight'), value: 'light' },
  { label: t('settings.appearance.themeDark'), value: 'dark' },
] as const)
</script>
