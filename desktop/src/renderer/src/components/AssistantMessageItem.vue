<!-- AI Markdown is sanitized by renderAssistantMarkdown. -->
<!-- eslint-disable vue/no-v-html -->
<template>
  <div
    :class="['ai-message', message.role]"
    :data-message-id="message.id"
  >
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
          <summary>{{ t('components.aiAssistant.thinkingProcess') }}</summary>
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
        v-if="message.run_id && hasEditFence"
        class="ai-edit-proposal"
        type="button"
        @click="emit('preview', message.id)"
      >
        <n-icon size="17">
          <DocumentTextOutline />
        </n-icon>
        <span class="ai-edit-proposal-text">
          <strong>{{ t('components.aiAssistant.editProposalTitle') }}</strong>
          <small>{{ activeProposal ? t('components.aiAssistant.continueReview') : t('components.aiAssistant.editProposalHint') }}</small>
        </span>
        <n-icon
          size="14"
          class="ai-edit-proposal-arrow"
        >
          <ChevronForwardOutline />
        </n-icon>
      </button>
    </div>
    <div
      v-else
      class="ai-message-content"
    >
      {{ message.content }}
    </div>
    <div class="ai-message-actions">
      <n-dropdown
        v-if="message.role === 'assistant' && codeBlocks.length"
        :options="codeCopyOptions"
        @select="copyCodeByIndex"
      >
        <button
          class="ai-icon-action"
          type="button"
          :title="t('components.aiAssistant.copyCodeMenu')"
          :aria-label="t('components.aiAssistant.copyCodeMenu')"
        >
          <n-icon size="14">
            <CodeSlashOutline />
          </n-icon>
        </button>
      </n-dropdown>
      <button
        class="ai-icon-action"
        type="button"
        :title="copied ? t('common.action.copied') : t('common.action.copy')"
        :aria-label="copied ? t('common.action.copied') : t('common.action.copy')"
        @click="copyMessage"
      >
        <n-icon size="14">
          <CopyOutline />
        </n-icon>
      </button>
      <button
        v-if="message.role === 'assistant' && message.run_id"
        class="ai-icon-action"
        type="button"
        :title="t('components.aiAssistant.regenerate')"
        :aria-label="t('components.aiAssistant.regenerate')"
        @click="emit('regenerate', message.id)"
      >
        <n-icon size="14">
          <RefreshOutline />
        </n-icon>
      </button>
      <button
        v-else-if="message.role === 'user'"
        class="ai-icon-action"
        type="button"
        :title="t('common.action.edit')"
        :aria-label="t('common.action.edit')"
        @click="emit('edit', message.id)"
      >
        <n-icon size="14">
          <CreateOutline />
        </n-icon>
      </button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import { NDropdown, NIcon } from 'naive-ui'
import {
  ChevronForwardOutline,
  CodeSlashOutline,
  CopyOutline,
  CreateOutline,
  DocumentTextOutline,
  RefreshOutline,
} from '@vicons/ionicons5'
import type { AiChatMessage } from '../models/types'
import { t } from '../i18n'
import { renderAssistantMarkdown, splitAssistantContent } from '../utils/messageFormatting'
import { useAssistantEditReviewStore } from '../stores/assistantEditReview'

const props = defineProps<{
  message: AiChatMessage
  showThinking: boolean
}>()
const emit = defineEmits<{
  preview: [messageId: number]
  regenerate: [messageId: number]
  edit: [messageId: number]
}>()
const editReview = useAssistantEditReviewStore()
const copied = ref(false)
const activeProposal = computed(() => editReview.proposal?.messageId === props.message.id)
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
const codeCopyOptions = computed(() => codeBlocks.value.map((_code, index) => ({
  label: codeBlocks.value.length > 1
    ? t('components.aiAssistant.copyCode', { index: index + 1 })
    : t('components.aiAssistant.copyCodeMenu'),
  key: index,
})))
const blocks = computed(() => {
  const parts = splitAssistantContent(props.message.content)
  const thoughts = parts
    .filter((block) => block.kind === 'think')
    .map((block) => block.content)
    .join(String.fromCharCode(10, 10))
  const grouped = [
    ...(thoughts ? [{ kind: 'think', content: thoughts }] : []),
    ...parts.filter((block) => block.kind === 'markdown'),
  ]
  return grouped.map((block) => ({
    ...block,
    html: renderAssistantMarkdown(block.content),
  }))
})

async function copyCodeByIndex(index: number): Promise<void> {
  const code = codeBlocks.value[index]
  if (code === undefined) return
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
  width: 100%;
  max-width: 100%;
  color: var(--text-primary);
  background: var(--bg-surface);
  border: 1px solid var(--border);
}
.ai-message-content {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.ai-md { white-space: normal; }
.ai-message-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  min-height: 26px;
  margin: 5px -4px -5px;
  padding: 2px 0 0;
  opacity: 0.68;
  transition: opacity 120ms ease;
}
.ai-message.assistant .ai-message-actions { justify-content: flex-start; }
.ai-message.user .ai-message-actions { justify-content: flex-end; }
.ai-message:hover .ai-message-actions,
.ai-message:focus-within .ai-message-actions { opacity: 1; }
.ai-icon-action {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  border: 0;
  border-radius: 5px;
  color: var(--text-tertiary);
  background: transparent;
  cursor: pointer;
}
.ai-icon-action:hover,
.ai-icon-action:focus-visible {
  color: var(--accent);
  background: var(--accent-light);
}
.ai-message.user .ai-icon-action { color: rgba(255, 255, 255, 0.82); }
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
.ai-think {
  margin: 4px 0 8px;
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  color: var(--text-tertiary);
  background: var(--bg-elevated);
}
.ai-think summary {
  padding: 6px 8px;
  cursor: pointer;
  font-size: 11px;
  user-select: none;
}
.ai-think-body {
  max-height: 168px;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 7px 9px;
  border-top: 1px dashed var(--border);
  scrollbar-width: thin;
  white-space: normal;
}
.ai-edit-proposal {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  padding: 8px 9px;
  border: 1px solid var(--border);
  border-radius: 6px;
  color: var(--text-secondary);
  background: var(--bg-elevated);
  cursor: pointer;
  text-align: left;
  transition: border-color 120ms ease, background 120ms ease;
}
.ai-edit-proposal:hover { border-color: var(--accent); background: var(--accent-light); }
.ai-edit-proposal-text { flex: 1; min-width: 0; display: grid; gap: 1px; }
.ai-edit-proposal-text strong { color: var(--text-primary); font-size: 12px; font-weight: 600; }
.ai-edit-proposal-text small { color: var(--text-tertiary); font-size: 10px; }
.ai-edit-proposal-arrow { flex-shrink: 0; color: var(--text-tertiary); }
</style>
