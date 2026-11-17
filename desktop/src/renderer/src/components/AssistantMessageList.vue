<template>
  <assistant-message-item
    v-for="message in messages"
    :key="message.id"
    :message="message"
    :show-thinking="showThinking"
    @preview="emit('preview', $event)"
    @regenerate="emit('regenerate', $event)"
    @edit="emit('edit', $event)"
  />
</template>

<script setup lang="ts">
import type { AiChatMessage } from '../models/types'
import AssistantMessageItem from './AssistantMessageItem.vue'

defineProps<{
  messages: AiChatMessage[]
  showThinking: boolean
}>()
const emit = defineEmits<{
  preview: [messageId: number]
  regenerate: [messageId: number]
  edit: [messageId: number]
}>()
</script>
