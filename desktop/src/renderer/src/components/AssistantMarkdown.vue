<template>
  <!-- eslint-disable-next-line vue/no-v-html -- micromark escapes raw HTML and unsafe protocols. -->
  <div v-html="html" />
</template>

<script setup lang="ts">
import { computed, useId } from 'vue'
import { renderAssistantMarkdown } from '../utils/assistantMarkdown'

const props = defineProps<{ source: string }>()
const instanceId = useId()
const html = computed(() => renderAssistantMarkdown(props.source, instanceId))
</script>
