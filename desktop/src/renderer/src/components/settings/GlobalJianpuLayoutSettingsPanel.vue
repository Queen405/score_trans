<template>
  <jianpu-layout-settings-panel v-model="settings.draft.layout" />
</template>

<script setup lang="ts">
import { useSettingsStore } from '../../stores/settings'
import JianpuLayoutSettingsPanel from './JianpuLayoutSettingsPanel.vue'

const settings = useSettingsStore()
</script>
