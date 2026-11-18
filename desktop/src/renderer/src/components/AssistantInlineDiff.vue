<template>
  <section
    class="inline-review"
    aria-label="AI 修改审查"
  >
    <header class="review-file-head">
      <div class="review-file-name">
        <n-icon size="15">
          <DocumentTextOutline />
        </n-icon>
        <span>{{ targetLabel }}</span>
        <span class="review-ai-label">AI</span>
      </div>
      <div class="review-file-stats">
        <span class="added">+{{ review.addedLineCount }}</span>
        <span class="removed">−{{ review.removedLineCount }}</span>
      </div>
    </header>

    <div
      v-if="review.proposalStale"
      class="review-alert error"
      role="alert"
    >
      {{ t('components.aiAssistant.editStale') }}
    </div>
    <div
      v-else-if="review.validation.error"
      class="review-alert error"
      role="alert"
    >
      {{ review.validation.error }}
    </div>
    <div
      v-else-if="review.validation.introducedErrorCount"
      class="review-alert error"
      role="alert"
    >
      {{ t('components.aiAssistant.editSyntaxErrors', { count: review.validation.introducedErrorCount }) }}
    </div>
    <div
      v-else-if="review.validation.errorCount"
      class="review-alert warning"
      role="status"
    >
      {{ t('components.aiAssistant.editExistingSyntaxErrors', { count: review.validation.errorCount }) }}
    </div>
    <div
      v-else-if="review.validation.warningCount"
      class="review-alert warning"
      role="status"
    >
      {{ t('components.aiAssistant.editSyntaxWarnings', { count: review.validation.warningCount }) }}
    </div>

    <div class="inline-diff-scroll">
      <div class="inline-diff-content">
        <template
          v-for="segment in segments"
          :key="segment.key"
        >
          <div
            v-for="row in segment.rows"
            :key="row.key"
            :class="['inline-diff-line', row.kind]"
          >
            <span class="old-line-number">{{ row.oldLine ?? '' }}</span>
            <span class="new-line-number">{{ row.newLine ?? '' }}</span>
            <span class="line-sign">{{ row.kind === 'added' ? '+' : row.kind === 'removed' ? '−' : '' }}</span>
            <code>{{ row.text || ' ' }}</code>
          </div>
          <div
            v-if="segment.hunkIndex !== null"
            class="inline-hunk-actions"
            :data-hunk-index="segment.hunkIndex"
          >
            <span :class="['hunk-state', hunks[segment.hunkIndex]?.status]">
              {{ statusLabel(hunks[segment.hunkIndex]?.status ?? 'pending') }}
            </span>
            <button
              type="button"
              class="hunk-keep"
              :aria-label="t('components.aiAssistant.acceptHunk', { index: segment.hunkIndex + 1 })"
              :aria-pressed="hunks[segment.hunkIndex]?.status === 'accepted'"
              @click="setHunk(segment.hunkIndex, 'accepted')"
            >
              <n-icon size="13">
                <CheckmarkOutline />
              </n-icon>
              {{ t('components.aiAssistant.accept') }}
            </button>
            <button
              type="button"
              class="hunk-discard"
              :aria-label="t('components.aiAssistant.rejectHunk', { index: segment.hunkIndex + 1 })"
              :aria-pressed="hunks[segment.hunkIndex]?.status === 'rejected'"
              @click="setHunk(segment.hunkIndex, 'rejected')"
            >
              <n-icon size="13">
                <CloseOutline />
              </n-icon>
              {{ t('components.aiAssistant.reject') }}
            </button>
          </div>
        </template>
      </div>
    </div>

    <footer class="review-dock">
      <div class="review-progress">
        <span class="review-progress-dot" />
        <span>{{ t('components.aiAssistant.reviewProgress', {
          resolved: review.resolvedHunkCount,
          total: hunks.length,
        }) }}</span>
        <n-spin
          v-if="review.validation.loading"
          size="small"
        />
      </div>
      <div class="review-dock-actions">
        <button
          type="button"
          class="review-discard-all"
          @click="discardAll"
        >
          {{ t('components.aiAssistant.rejectAll') }}
        </button>
        <button
          v-if="review.acceptedHunkCount"
          type="button"
          class="review-keep-selected"
          :disabled="!review.canApplyAccepted"
          @click="applyAccepted"
        >
          {{ t('components.aiAssistant.applyAccepted', { count: review.acceptedHunkCount }) }}
        </button>
        <button
          type="button"
          class="review-keep-all"
          :disabled="review.proposalStale || review.validation.loading || !!review.validation.error || review.validation.introducedErrorCount > 0"
          @click="keepAll"
        >
          <n-icon size="14">
            <CheckmarkOutline />
          </n-icon>
          {{ t('components.aiAssistant.acceptAll') }}
        </button>
      </div>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { NIcon, NSpin, useMessage } from 'naive-ui'
import { CheckmarkOutline, CloseOutline, DocumentTextOutline } from '@vicons/ionicons5'
import { t } from '../i18n'
import { useAssistantEditReviewStore } from '../stores/assistantEditReview'
import type { AssistantHunkStatus } from '../utils/assistantEdits'

interface DiffRow {
  key: string
  kind: 'context' | 'removed' | 'added'
  text: string
  oldLine: number | null
  newLine: number | null
}
interface DiffSegment {
  key: string
  hunkIndex: number | null
  rows: DiffRow[]
}

const review = useAssistantEditReviewStore()
const notification = useMessage()
const hunks = computed(() => review.hunks)
const targetLabel = computed(() => {
  const proposal = review.proposal
  if (!proposal) return ''
  return t('components.aiAssistant.reviewTarget', { page: proposal.targetPageIndex + 1 })
})
const segments = computed<DiffSegment[]>(() => {
  const proposal = review.proposal
  if (!proposal) return []
  const baseLines = proposal.baseText.split('\n')
  const output: DiffSegment[] = []
  let oldCursor = 0
  let newLine = 1
  let sequence = 0

  const contextRows = (lines: string[], oldStart: number | null): DiffRow[] => lines.map((text) => ({
    key: `row-${sequence++}`,
    kind: 'context' as const,
    text,
    oldLine: oldStart === null ? null : oldStart++,
    newLine: newLine++,
  }))

  for (const [hunkIndex, hunk] of hunks.value.entries()) {
    if (hunk.start > oldCursor) {
      output.push({
        key: `context-${sequence}`,
        hunkIndex: null,
        rows: contextRows(baseLines.slice(oldCursor, hunk.start), oldCursor + 1),
      })
    }
    const rows: DiffRow[] = []
    if (hunk.status === 'pending') {
      for (const [index, text] of hunk.baseLines.entries()) {
        rows.push({
          key: `row-${sequence++}`,
          kind: 'removed',
          text,
          oldLine: hunk.start + index + 1,
          newLine: null,
        })
      }
      for (const text of hunk.replacementLines) {
        rows.push({ key: `row-${sequence++}`, kind: 'added', text, oldLine: null, newLine: newLine++ })
      }
    } else if (hunk.status === 'accepted') {
      rows.push(...contextRows(hunk.replacementLines, null))
    } else {
      rows.push(...contextRows(hunk.baseLines, hunk.start + 1))
    }
    output.push({ key: `hunk-${hunk.id}`, hunkIndex, rows })
    oldCursor = hunk.end
  }
  if (oldCursor < baseLines.length) {
    output.push({
      key: `context-${sequence}`,
      hunkIndex: null,
      rows: contextRows(baseLines.slice(oldCursor), oldCursor + 1),
    })
  }
  return output
})

function statusLabel(status: AssistantHunkStatus): string {
  return t(`components.aiAssistant.${status}`)
}
function setHunk(index: number, status: AssistantHunkStatus): void {
  review.setHunkStatus(index, status)
}
function reportError(error: unknown): void {
  notification.error(error instanceof Error ? error.message : String(error))
}
async function applyAccepted(): Promise<void> {
  try {
    const result = await review.applyAccepted()
    if (result === 'applied') notification.success(t('components.aiAssistant.editApplied'))
    if (result === 'remaining') notification.success(t('components.aiAssistant.editAppliedRemaining'))
  } catch (error: unknown) { reportError(error) }
}
async function keepAll(): Promise<void> {
  try {
    const result = await review.keepAll()
    if (result === 'applied') notification.success(t('components.aiAssistant.editApplied'))
  } catch (error: unknown) { reportError(error) }
}
async function discardAll(): Promise<void> {
  try {
    const restored = await review.discardAll()
    notification.info(t(restored
      ? 'components.aiAssistant.allChangesDiscarded'
      : 'components.aiAssistant.reviewClosed'))
  } catch (error: unknown) { reportError(error) }
}
</script>

<style scoped>
.inline-review {
  position: relative;
  flex: 1;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  color: var(--text-primary);
  background: var(--bg-base);
  font-family: 'Cascadia Code', 'Consolas', monospace;
}
.review-file-head {
  height: 36px;
  flex: 0 0 36px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 12px;
  border-bottom: 1px solid var(--border);
  background: var(--bg-surface);
  font-family: var(--font-sans, sans-serif);
  font-size: 12px;
}
.review-file-name,
.review-file-stats,
.review-dock-actions,
.review-progress {
  display: flex;
  align-items: center;
}
.review-file-name { gap: 7px; min-width: 0; }
.review-file-name > span:first-of-type {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.review-ai-label {
  padding: 1px 5px;
  border-radius: 3px;
  color: var(--accent);
  background: var(--accent-light);
  font-size: 10px;
  font-weight: 700;
}
.review-file-stats { gap: 8px; font-family: 'Cascadia Code', 'Consolas', monospace; }
.added { color: var(--success, #1a7f37); }
.removed { color: var(--error, #cf222e); }
.review-alert {
  flex-shrink: 0;
  padding: 6px 12px;
  border-bottom: 1px solid var(--border);
  font-family: var(--font-sans, sans-serif);
  font-size: 11px;
}
.review-alert.error { color: var(--error, #cf222e); background: rgba(207, 34, 46, 0.07); }
.review-alert.warning { color: var(--warning, #9a6700); background: rgba(154, 103, 0, 0.07); }
.inline-diff-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  overscroll-behavior: contain;
  background: var(--bg-base);
}
.inline-diff-content { min-width: max-content; padding: 4px 0 12px; }
.inline-diff-line {
  display: grid;
  grid-template-columns: 46px 46px 22px minmax(320px, 1fr);
  min-height: 22px;
  font-size: 12px;
  line-height: 22px;
}
.inline-diff-line code {
  min-width: 0;
  padding-right: 24px;
  color: inherit;
  white-space: pre;
}
.old-line-number,
.new-line-number {
  padding-right: 10px;
  color: var(--text-tertiary);
  text-align: right;
  user-select: none;
}
.inline-diff-line.removed .old-line-number { background: rgba(207, 34, 46, 0.1); }
.inline-diff-line.added .new-line-number { background: rgba(26, 127, 55, 0.12); }
.line-sign { text-align: center; user-select: none; }
.inline-diff-line.removed { color: var(--error, #cf222e); background: rgba(207, 34, 46, 0.1); }
.inline-diff-line.added { color: var(--success, #1a7f37); background: rgba(26, 127, 55, 0.12); }
.inline-hunk-actions {
  position: sticky;
  left: 0;
  width: max-content;
  display: flex;
  align-items: center;
  gap: 4px;
  margin: 3px 0 3px 114px;
  padding: 3px 5px;
  border: 1px solid var(--border);
  border-radius: 5px;
  background: var(--bg-elevated);
  box-shadow: 0 2px 8px rgba(20, 27, 45, 0.08);
  font-family: var(--font-sans, sans-serif);
}
.inline-hunk-actions button {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border: 0;
  border-radius: 3px;
  background: transparent;
  cursor: pointer;
  font-size: 11px;
}
.inline-hunk-actions button:hover,
.inline-hunk-actions button[aria-pressed='true'] { background: var(--accent-light); }
.hunk-keep { color: var(--success, #1a7f37); }
.hunk-discard { color: var(--error, #cf222e); }
.hunk-state { margin: 0 4px; color: var(--text-tertiary); font-size: 10px; }
.hunk-state.accepted { color: var(--success, #1a7f37); }
.hunk-state.rejected { color: var(--error, #cf222e); }
.review-dock {
  min-height: 46px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 10px 6px 14px;
  border-top: 1px solid var(--border);
  background: var(--bg-elevated);
  box-shadow: 0 -4px 14px rgba(20, 27, 45, 0.06);
  font-family: var(--font-sans, sans-serif);
}
.review-progress { gap: 7px; color: var(--text-secondary); font-size: 11px; }
.review-progress-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
}
.review-dock-actions { gap: 6px; }
.review-dock-actions button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 28px;
  padding: 3px 10px;
  border: 1px solid var(--border);
  border-radius: 4px;
  color: var(--text-secondary);
  background: var(--bg-surface);
  cursor: pointer;
  font-size: 11px;
}
.review-dock-actions button:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.review-dock-actions button:disabled { cursor: not-allowed; opacity: 0.45; }
.review-dock-actions .review-keep-all {
  border-color: var(--accent);
  color: #fff;
  background: var(--accent);
}
.review-dock-actions .review-keep-all:hover:not(:disabled) { color: #fff; filter: brightness(1.05); }
.review-discard-all { color: var(--error, #cf222e) !important; }
.theme-dark .inline-diff-line.removed { color: #ffa198; background: rgba(248, 81, 73, 0.13); }
.theme-dark .inline-diff-line.added { color: #7ee787; background: rgba(46, 160, 67, 0.15); }
.theme-dark .review-file-stats .added,
.theme-dark .hunk-keep,
.theme-dark .hunk-state.accepted { color: #7ee787; }
.theme-dark .review-file-stats .removed,
.theme-dark .hunk-discard,
.theme-dark .hunk-state.rejected,
.theme-dark .review-discard-all { color: #ffa198 !important; }
@media (max-width: 720px) {
  .review-dock { align-items: flex-start; flex-direction: column; }
  .review-dock-actions { width: 100%; flex-wrap: wrap; justify-content: flex-end; }
  .inline-diff-line { grid-template-columns: 38px 38px 18px minmax(280px, 1fr); }
  .inline-hunk-actions { margin-left: 94px; }
}
@media (prefers-reduced-motion: reduce) {
  .inline-review * { scroll-behavior: auto !important; }
}
</style>
