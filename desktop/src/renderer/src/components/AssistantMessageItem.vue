<!-- AI Markdown is sanitized by renderAssistantMarkdown. -->
<!-- eslint-disable vue/no-v-html -->
<template>
  <div
    :class="['ai-message', message.role]"
    :data-message-id="message.id"
  >
    <button
      class="ai-message-copy"
      type="button"
      :title="t('common.action.copy')"
      @click="copyMessage"
    >
      {{ copied ? t('common.action.copied') : t('common.action.copy') }}
    </button>
    <button
      v-if="message.role === 'assistant' && message.run_id"
      class="ai-message-regenerate"
      type="button"
      @click="emit('regenerate', message.id)"
    >
      {{ t('components.aiAssistant.regenerate') }}
    </button>
    <button
      v-else-if="message.role === 'user'"
      class="ai-message-regenerate"
      type="button"
      @click="emit('edit', message.id)"
    >
      {{ t('common.action.edit') }}
    </button>
    <div
      v-if="message.role === 'assistant'"
      class="ai-message-content ai-md"
    >
      <template
        v-for="(block, index) in blocks"
        :key="index"
      >
        <details
          v-if="block.kind === 'think' && showThinking"
          class="ai-think"
        >
          <summary>{{ t('components.aiAssistant.thinkExpand') }}</summary>
          <div
            class="ai-think-body"
            v-html="block.html"
          />
        </details>
        <div
          v-else-if="block.kind === 'markdown'"
          v-html="block.html"
        />
      </template>
      <button
        v-for="(code, index) in codeBlocks"
        :key="index"
        class="ai-code-copy"
        type="button"
        @click="copyCode(code)"
      >
        {{ t('components.aiAssistant.copyCode', { index: index + 1 }) }}
      </button>
      <button
        v-if="message.run_id && hasEditFence"
        class="ai-edit-proposal"
        type="button"
        @click="emit('preview', message.id)"
      >
        {{ t('components.aiAssistant.previewEdit') }}
      </button>
    </div>
    <div
      v-else
      class="ai-message-content"
    >
      {{ message.content }}
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import type { AiChatMessage } from '../models/types'
import { t } from '../i18n'
import { renderAssistantMarkdown, splitAssistantContent } from '../utils/messageFormatting'

const props = defineProps<{
  message: AiChatMessage
  showThinking: boolean
}>()
const emit = defineEmits<{
  preview: [messageId: number]
  regenerate: [messageId: number]
  edit: [messageId: number]
}>()
const copied = ref(false)
const hasEditFence = computed(() => props.message.content.includes('```jianpu'))
const codeBlocks = computed(() => {
  const newline = String.fromCharCode(10)
  const output: string[] = []
  let current: string[] | null = null
  for (const line of props.message.content.split(newline)) {
    if (line.startsWith('```')) {
      if (current) output.push(current.join(newline))
      current = current ? null : []
    } else if (current) {
      current.push(line)
    }
  }
  if (current) output.push(current.join(newline))
  return output
})
const blocks = computed(() => splitAssistantContent(props.message.content).map((block) => ({
  ...block,
  html: renderAssistantMarkdown(block.content),
})))

async function copyCode(code: string): Promise<void> {
  await window.navigator.clipboard.writeText(code)
  copied.value = true
  setTimeout(() => { copied.value = false }, 1200)
}

async function copyMessage(): Promise<void> {
  await window.navigator.clipboard.writeText(props.message.content)
  copied.value = true
  setTimeout(() => { copied.value = false }, 1200)
}
</script>

<style scoped>
.ai-message {
  position: relative;
  max-width: 86%;
  border-radius: var(--radius-md);
  padding: 9px 11px;
  font-size: 13px;
  line-height: 1.55;
}
.ai-message.user {
  align-self: flex-end;
  color: #fff;
  background: var(--accent);
}
.ai-message.assistant {
  align-self: flex-start;
  color: var(--text-primary);
  background: var(--bg-surface);
  border: 1px solid var(--border);
}
.ai-message-content {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.ai-md { white-space: normal; }
.ai-message-copy {
  position: absolute;
  top: 5px;
  right: 7px;
  padding: 0;
  border: 0;
  color: var(--text-tertiary);
  background: transparent;
  cursor: pointer;
  font-size: 10px;
  opacity: 0;
}
.ai-message:hover .ai-message-copy,
.ai-message-copy:focus-visible { opacity: 1; }
.ai-message-regenerate,
.ai-code-copy {
  margin: 5px 6px 0 0;
  padding: 0;
  border: 0;
  color: var(--text-tertiary);
  background: transparent;
  cursor: pointer;
  font-size: 10px;
}
.ai-md > div > :first-child { margin-top: 0; }
.ai-md > div > :last-child { margin-bottom: 0; }
.ai-md :deep(p) { margin: 5px 0; }
.ai-md :deep(h1), .ai-md :deep(h2), .ai-md :deep(h3) {
  margin: 10px 0 5px;
  font-size: 1.08em;
}
.ai-md :deep(pre) {
  overflow-x: auto;
  padding: 9px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  white-space: pre;
}
.ai-md :deep(code) { font-family: var(--font-mono, monospace); }
.ai-md :deep(table) { border-collapse: collapse; width: 100%; }
.ai-md :deep(th), .ai-md :deep(td) {
  padding: 5px 7px;
  border: 1px solid var(--border);
  text-align: left;
}
.ai-md :deep(a) { color: var(--accent); }
.ai-think { margin: 4px 0 8px; color: var(--text-tertiary); }
.ai-think summary { cursor: pointer; font-size: 11px; }
.ai-think-body { padding: 6px 8px; border-left: 2px solid var(--border); }
.ai-edit-proposal {
  margin-top: 8px;
  padding: 4px 9px;
  border: 1px solid var(--accent);
  border-radius: var(--radius-sm);
  color: var(--accent);
  background: transparent;
  cursor: pointer;
}
</style>
