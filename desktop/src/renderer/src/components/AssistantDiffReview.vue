<template>
  <div class="diff-review">
    <div class="diff-toolbar">
      <div
        class="diff-summary"
        aria-live="polite"
      >
        <strong>{{ t('components.aiAssistant.reviewCount', { count: hunks.length }) }}</strong>
        <span class="pending">{{ counts.pending }} {{ t('components.aiAssistant.pending') }}</span>
        <span class="accepted">{{ counts.accepted }} {{ t('components.aiAssistant.accepted') }}</span>
        <span class="rejected">{{ counts.rejected }} {{ t('components.aiAssistant.rejected') }}</span>
      </div>
      <div class="diff-toolbar-actions">
        <button
          type="button"
          @click="emit('all', 'accepted')"
        >
          {{ t('components.aiAssistant.acceptAll') }}
        </button>
        <button
          type="button"
          @click="emit('all', 'rejected')"
        >
          {{ t('components.aiAssistant.rejectAll') }}
        </button>
      </div>
    </div>

    <section
      v-for="(hunk, index) in hunks"
      :key="hunk.id"
      :class="['diff-hunk', hunk.status]"
      :data-hunk-id="hunk.id"
    >
      <header class="diff-hunk-head">
        <div>
          <strong>{{ t('components.aiAssistant.hunkTitle', { index: index + 1 }) }}</strong>
          <span>{{ hunkLocation(hunk) }}</span>
        </div>
        <div class="diff-hunk-actions">
          <span :class="['diff-status', hunk.status]">{{ statusLabel(hunk.status) }}</span>
          <button
            type="button"
            class="accept"
            :aria-label="t('components.aiAssistant.acceptHunk', { index: index + 1 })"
            :aria-pressed="hunk.status === 'accepted'"
            @click="emit('set', index, 'accepted')"
          >
            <span aria-hidden="true">✓</span> {{ t('components.aiAssistant.accept') }}
          </button>
          <button
            type="button"
            class="reject"
            :aria-label="t('components.aiAssistant.rejectHunk', { index: index + 1 })"
            :aria-pressed="hunk.status === 'rejected'"
            @click="emit('set', index, 'rejected')"
          >
            <span aria-hidden="true">×</span> {{ t('components.aiAssistant.reject') }}
          </button>
        </div>
      </header>
      <div
        class="diff-code"
        role="group"
        :aria-label="hunkLocation(hunk)"
      >
        <div
          v-for="(line, lineIndex) in hunk.baseLines"
          :key="`old-${lineIndex}`"
          class="diff-code-line removed"
        >
          <span class="line-number">{{ hunk.start + lineIndex + 1 }}</span>
          <span class="line-sign">−</span>
          <code>{{ line || ' ' }}</code>
        </div>
        <div
          v-for="(line, lineIndex) in hunk.replacementLines"
          :key="`new-${lineIndex}`"
          class="diff-code-line added"
        >
          <span
            class="line-number"
            aria-hidden="true"
          />
          <span class="line-sign">+</span>
          <code>{{ line || ' ' }}</code>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { t } from '../i18n'
import type { AssistantEditHunk, AssistantHunkStatus } from '../utils/assistantEdits'

const props = defineProps<{ hunks: AssistantEditHunk[] }>()
const emit = defineEmits<{
  set: [index: number, status: AssistantHunkStatus]
  all: [status: AssistantHunkStatus]
}>()
const counts = computed(() => ({
  pending: props.hunks.filter((hunk) => hunk.status === 'pending').length,
  accepted: props.hunks.filter((hunk) => hunk.status === 'accepted').length,
  rejected: props.hunks.filter((hunk) => hunk.status === 'rejected').length,
}))

function statusLabel(status: AssistantHunkStatus): string {
  return t(`components.aiAssistant.${status}`)
}

function hunkLocation(hunk: AssistantEditHunk): string {
  const start = hunk.start + 1
  const end = Math.max(start, hunk.end)
  return t('components.aiAssistant.originalLines', { start, end })
}
</script>

<style scoped>
.diff-review {
  display: grid;
  gap: 10px;
  margin-top: 12px;
}
.diff-toolbar {
  position: sticky;
  top: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg-elevated);
}
.diff-summary,
.diff-toolbar-actions,
.diff-hunk-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
.diff-summary { font-size: 11px; color: var(--text-tertiary); }
.diff-summary strong { color: var(--text-primary); font-weight: 600; }
.diff-summary .accepted, .diff-status.accepted { color: var(--success, #18a058); }
.diff-summary .rejected, .diff-status.rejected { color: var(--error, #d03050); }
.diff-toolbar-actions { gap: 6px; }
.diff-toolbar-actions button,
.diff-hunk-actions button {
  padding: 3px 8px;
  border: 1px solid var(--border);
  border-radius: 5px;
  color: var(--text-secondary);
  background: var(--bg-surface);
  cursor: pointer;
  font-size: 11px;
}
.diff-toolbar-actions button:hover,
.diff-hunk-actions button:hover { border-color: var(--accent); color: var(--accent); }
.diff-hunk {
  overflow: hidden;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg-surface);
}
.diff-hunk.accepted { border-color: color-mix(in srgb, var(--success, #18a058) 50%, var(--border)); }
.diff-hunk.rejected { opacity: 0.58; }
.diff-hunk-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 10px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-elevated);
  font-size: 11px;
}
.diff-hunk-head > div:first-child { display: flex; gap: 10px; align-items: center; }
.diff-hunk-head strong { font-weight: 600; }
.diff-hunk-head > div:first-child span { color: var(--text-tertiary); }
.diff-status { font-size: 10px; }
.diff-status.pending { color: var(--text-tertiary); }
.diff-hunk-actions button.accept { color: var(--success, #18a058); }
.diff-hunk-actions button.reject { color: var(--error, #d03050); }
.diff-code {
  overflow-x: auto;
  padding: 4px 0;
  font-family: var(--font-mono, monospace);
  font-size: 12px;
  line-height: 1.6;
}
.diff-code-line {
  display: grid;
  grid-template-columns: 42px 20px minmax(0, 1fr);
  align-items: start;
  min-height: 22px;
}
.diff-code-line code {
  padding-right: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.diff-code-line.removed {
  color: var(--error, #d03050);
  background: rgba(208, 48, 80, 0.1);
}
.diff-code-line.added {
  color: var(--success, #188038);
  background: rgba(24, 128, 56, 0.11);
}
.line-number {
  padding-right: 8px;
  color: var(--text-tertiary);
  text-align: right;
  user-select: none;
}
.line-sign { text-align: center; user-select: none; }
@media (max-width: 620px) {
  .diff-toolbar, .diff-hunk-head { align-items: flex-start; flex-direction: column; }
  .diff-summary, .diff-hunk-actions { flex-wrap: wrap; }
}
</style>
