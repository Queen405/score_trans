<template>
  <div class="sv-path-input">
    <NInput
      v-model:value="directory"
      :readonly="allowOpen"
      :input-props="{ 'aria-label': label, spellcheck: false }"
      :placeholder="placeholder"
      size="small"
    />
    <button
      v-if="!allowOpen || directoryField"
      type="button"
      class="sv-action"
      :aria-label="t('common.action.browse') + ' · ' + label"
      @click="browse"
    >
      <NIcon :component="FolderOpenOutline" />
      {{ t('common.action.browse') }}
    </button>
    <button
      v-if="allowOpen"
      type="button"
      class="sv-action sv-open"
      :disabled="!directory.trim()"
      :title="t('common.action.open')"
      :aria-label="t('common.action.open') + ' · ' + label"
      @click="openFolder"
    >
      <NIcon :component="OpenOutline" />
    </button>
    <button
      v-if="directoryField"
      type="button"
      class="sv-action sv-open"
      :title="t('settings.engine.resetPath')"
      :aria-label="t('settings.engine.resetPath') + ' · ' + label"
      @click="choose(directoryField, null)"
    >
      <NIcon :component="RefreshOutline" />
    </button>
  </div>
</template>

<script setup lang="ts">
import { NIcon, NInput, useMessage } from 'naive-ui'
import { FolderOpenOutline, OpenOutline, RefreshOutline } from '@vicons/ionicons5'
import type { DirectoryField } from '../../../../shared/ipc'
import { useDirectoryChoice } from './useDirectoryChoice'
import { useSettingsText } from './useSettingsText'

const props = defineProps<{ label: string; placeholder: string; audiveris?: boolean; allowOpen?: boolean; directoryField?: DirectoryField }>()
const directory = defineModel<string>({ required: true })
const message = useMessage()
const t = useSettingsText()
const choose = useDirectoryChoice()

async function browse(): Promise<void> {
  try {
    const path = props.audiveris ? await window.api.selectAudiveris() : await window.api.selectDirectory()
    if (!path) return
    if (props.directoryField) await choose(props.directoryField, path)
    else directory.value = path
  } catch (error) {
    message.error(error instanceof Error ? error.message : String(error))
  }
}

async function openFolder(): Promise<void> {
  const path = directory.value.trim()
  if (!path) return
  try {
    await window.api.openFolder(path)
  } catch (error) {
    message.error(error instanceof Error ? error.message : String(error))
  }
}
</script>

<style scoped>
.sv-path-input { display: flex; gap: 7px; align-items: center; width: 100%; }
.sv-path-input .n-input { flex: 1; min-width: 0; }
.sv-path-input .sv-open { width: var(--sv-height); padding: 0; }
</style>
