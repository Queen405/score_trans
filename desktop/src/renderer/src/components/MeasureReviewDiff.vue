<template>
  <div ref="scroll" class="review-source">
    <div class="editor-gutter">
      <template v-for="(row, i) in rows" :key="i">
        <div class="editor-gutter-line" :class="{ 'page-marker': labels[i]?.startsWith('P'), 'has-number': !!labels[i] }">
          {{ labels[i] }}
        </div>
        <div v-if="row.changes.length" class="editor-gutter-line" aria-hidden="true" />
      </template>
    </div>
    <div class="editor-highlight">
      <template v-for="(row, i) in rows" :key="i">
        <div class="editor-highlight-line" :class="{ original: row.changes.length }">
          <span
            v-for="(segment, j) in row.segments"
            :key="j"
            :class="{ 'review-target': segment.active }"
          ><span v-for="(token, k) in segment.tokens" :key="k" :class="`token-${token.type}`">{{ token.text }}</span></span>
          <input
            class="review-input"
            :value="row.original"
            :aria-label="labels[i] || String(i + 1)"
            spellcheck="false"
            @input="editRow($event, row)"
            @click="cursor($event, row.start)"
            @keyup="cursor($event, row.start)"
            @select="cursor($event, row.start)"
          >
        </div>
        <template v-if="row.changes.length">
          <div class="editor-highlight-line proposed">
            <span>{{ row.proposed }}</span>
            <span class="action-rail">
              <span class="actions">
                <button
                  type="button" class="accept"
                  :aria-label="t('convert.review.accept')" :title="t('convert.review.accept')"
                  @click="emit('decide', row.changes, true)"
                >
                  <svg aria-hidden="true" viewBox="0 0 16 16"><path d="m2.5 8 3.5 3.5 7.5-8" /></svg>
                </button>
                <button
                  type="button" class="reject"
                  :aria-label="t('convert.review.reject')" :title="t('convert.review.reject')"
                  @click="emit('decide', row.changes, false)"
                >
                  <svg aria-hidden="true" viewBox="0 0 16 16"><path d="m3.5 3.5 9 9m0-9-9 9" /></svg>
                </button>
              </span>
            </span>
          </div>
        </template>
      </template>
    </div>
  </div>
  <button
    v-if="entries.length"
    type="button" class="dismiss" :title="t('convert.review.dismiss')"
    :aria-label="t('convert.review.dismiss')" @click="emit('dismiss')"
  >×</button>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { t } from '../i18n'
import { reviewLines, reviewSegments, type Suggestion } from '../utils/measureReview'
import { lyricBlockLineIndexes, tokenizeJianpuLine } from '../utils/jianpuSyntax'

const props = defineProps<{
  targets: number[]
  edit: (start: number, end: number, value: string) => boolean
  entries: Suggestion[]
  text: string
  labels: string[]
  highlight: boolean
  editor: HTMLTextAreaElement | null
}>()
const emit = defineEmits<{ cursor: [offset: number]; decide: [entries: Suggestion[], accept: boolean]; dismiss: [] }>()
const scroll = ref<HTMLElement>()
const rows = computed(() => {
  const lyrics = lyricBlockLineIndexes(props.text)
  return reviewLines(props.text, props.entries).map((row, i) => ({
    ...row,
    segments: reviewSegments(row.original, row.start, props.targets).map(({ text, active }) => ({
      active,
      tokens: props.highlight && !lyrics.has(i) && !row.changes.length ? tokenizeJianpuLine(text)
        : [{ text, type: props.highlight && lyrics.has(i) ? 'lyrics' : 'plain' }],
    })),
  }))
})
function cursor(event: Event, start: number) {
  const field = event.target as HTMLInputElement
  emit('cursor', start + (field.selectionStart ?? 0))
}

function editRow(event: Event, row: { original: string; start: number }) {
  const field = event.target as HTMLInputElement
  const before = row.original
  const after = field.value
  const right = field.selectionEnd ?? after.length
  const end = before.length - (after.length - right)
  let left = 0
  while (left < Math.min(right, end) && before[left] === after[left]) left++
  if (end < 0 || before.slice(end) !== after.slice(right)
    || !props.edit(row.start + left, row.start + end, after.slice(left, right))) {
    field.value = before
    field.setSelectionRange(left, left)
  }
  cursor(event, row.start)
}

onMounted(() => {
  if (scroll.value) scroll.value.scrollTop = props.editor?.scrollTop ?? 0
})
watch([scroll, () => props.targets, () => props.entries.length], () => {
  if (scroll.value?.contains(document.activeElement)) return
  const target = scroll.value?.querySelector('.review-target') ?? scroll.value?.querySelector('.proposed')
  target?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
}, { flush: 'post' })
</script>

<style scoped src="../styles/JianpuEditor.css"></style>
<style scoped>
.editor-highlight-line { position: relative; }
.review-input {
  position: absolute; inset: 0; width: 100%; height: 100%; padding: 0; border: 0;
  outline: none; background: transparent; font: inherit; color: transparent;
  caret-color: var(--text-primary); min-width: 0;
}
.review-input::selection { background: #5093e74d; }
.original .review-input { padding-inline: 10px; }
.review-target { position: relative; scroll-margin: 30px 75px; }
.review-target::after {
  content: '';
  position: absolute;
  inset: -3px -4px;
  padding: 2px;
  border-radius: 5px;
  pointer-events: none;
  background: linear-gradient(105deg, #ff436c, #ff9900, #e6cf00, #00c986, #00acf6, #8455ff, #ff436c) 0 0 / 200% 100%;
  mask: linear-gradient(#fff 0 0) content-box, linear-gradient(#fff 0 0);
  mask-composite: exclude;
  animation: review-flow 1.6s linear infinite alternate;
}
@keyframes review-flow { to { background-position: 100% 0; } }
.review-source { position: absolute; inset: 0; display: flex; align-items: flex-start; overflow: auto; background: var(--bg-base); }
.editor-gutter { position: sticky; left: 0; z-index: 2; min-height: 100%; }
.editor-highlight { position: static; flex: 1 0 max-content; overflow: visible; pointer-events: auto; }
.original, .proposed { margin-inline: -10px; padding-inline: 10px; }
.original { background: #ef44441c; color: #a52330; box-shadow: inset 2px 0 #d45454; }
.proposed { background: #22b66b22; color: #116b40; display: flex; align-items: center; gap: 10px; box-shadow: inset 2px 0 #29945b; }
.theme-dark .original { color: #ffabb2; }
.theme-dark .proposed { color: #91e7b3; }
.action-rail {
  position: sticky;
  right: 0;
  margin-left: auto;
  margin-right: -10px;
  padding-inline: 8px;
  display: flex;
  align-items: center;
  align-self: stretch;
  background: linear-gradient(#22b66b22, #22b66b22), var(--bg-base);
}
.actions {
  display: inline-flex;
  flex: none;
  align-items: center;
  border: 1px solid color-mix(in srgb, var(--text-primary) 18%, transparent);
  border-radius: 5px;
  background: var(--bg-base);
  box-shadow: 0 1px 3px #0001;
}
.actions::before { content: ''; order: 1; height: 12px; width: 1px; background: var(--border); }
button { cursor: pointer; border: none; border-radius: 4px; font-family: inherit; padding: 0 7px; }
.actions button {
  display: grid;
  place-items: center;
  width: 26px;
  height: 20px;
  padding: 0;
  color: var(--text-secondary);
  background: transparent;
}
.actions svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 1.5; }
.actions .accept { color: #117641; }
.theme-dark .actions .accept { color: #89d9a3; }
.actions .reject { order: 2; }
.actions .accept:hover { background: #167c48; color: white; }
.actions .reject:hover { background: #bd3434; color: white; }
.actions button:focus-visible { outline: 1px solid var(--accent); outline-offset: -2px; }
.dismiss:hover { filter: brightness(.91); }
.dismiss { position: absolute; right: 15px; top: 4px; color: var(--text-secondary); background: var(--bg-soft); font-size: 16px; }
</style>
