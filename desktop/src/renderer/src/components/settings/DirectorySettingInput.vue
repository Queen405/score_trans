<template>
  <n-input
    v-model:value="directory"
    :placeholder="placeholder"
    size="small"
  >
    <template #suffix>
      <n-button
        size="tiny"
        quaternary
        @click="browse"
      >
        {{ t('common.action.browse') }}
      </n-button>
      <n-button
        size="tiny"
        quaternary
        :disabled="!directory.trim()"
        @click="openFolder"
      >
        {{ t('common.action.open') }}
      </n-button>
    </template>
  </n-input>
</template>

<script setup lang="ts">
import { NButton, NInput, useMessage } from 'naive-ui'
import { t } from '../../i18n'

defineProps<{ placeholder: string }>()
const directory = defineModel<string>({ required: true })
const message = useMessage()

async function browse(): Promise<void> {
  try {
    const path = await window.api.selectDirectory()
    if (path) directory.value = path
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
