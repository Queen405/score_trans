<template>
  <section class="recognition-timeline">
    <header>
      <h3>{{ t('recognize.timeline.title') }}</h3>
      <div v-if="!store.connected && active" class="connection-status" role="status">
        {{ t('recognize.timeline.connecting') }}
      </div>
    </header>
    <div v-if="summary" class="timeline-summary">{{ summary }}</div>
    <div v-if="visibleEvents.length" ref="scroller" class="timeline-scroll" @scroll.passive="onScroll">
      <ol class="timeline-events">
        <li v-for="(event, index) in visibleEvents" :key="event.id" :class="['timeline-row', event.status]">
          <time>{{ formatTime(event.time) }}</time>
          <div class="timeline-message">
            <span>{{ event.message }}</span>
            <span
              v-if="event.id === activeEvent?.id"
              class="timeline-spinner"
              aria-hidden="true"
            />
          </div>
          <span class="timeline-duration">{{ eventDuration(event, index) }}</span>
        </li>
      </ol>
    </div>
    <p v-else class="timeline-empty">{{ t('recognize.timeline.empty') }}</p>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import type { RecognitionEvent } from '../api/recognition'
import { t } from '../i18n'
import { recognitionEventActive, useRecognitionStore } from '../stores/recognition'

const props = withDefaults(defineProps<{
  active?: boolean
  batchId: number | null
  pageId: number | null
}>(), { active: true })
const store = useRecognitionStore()
const scroller = ref<HTMLElement>()
const now = ref(Date.now() / 1000)
let followLatest = true

const selectedAttempt = computed(() => {
  if (props.pageId === null) return undefined
  const event = store.latestByPage.get(props.pageId)
  return event?.batch_id === props.batchId ? event?.task_id : undefined
})
const visibleEvents = computed(() => store.events.filter(event => event.task_id === selectedAttempt.value))
const activeEvent = computed(() => {
  const latest = visibleEvents.value.at(-1)
  return props.active && latest && recognitionEventActive(latest) ? latest : undefined
})
const summary = computed(() => {
  if (props.batchId === null) return ''
  const statuses = [...store.latestByPage.values()].filter(event => event.batch_id === props.batchId)
  if (!statuses.length) return ''
  const count = (status: RecognitionEvent['status']) => statuses.filter(event => event.status === status).length
  return t('recognize.timeline.summary', {
    queued: count('queued'), running: count('running'), waiting: count('waiting'),
    saved: count('saved'), failed: count('failed'),
  })
})

function formatTime(seconds: number): string {
  return new Date(seconds * 1000).toLocaleTimeString([], { hour12: false })
}

function eventDuration(event: RecognitionEvent, index: number): string {
  const next = visibleEvents.value[index + 1]
  if (!recognitionEventActive(event)) return ''
  return formatDuration((next?.time ?? now.value) - event.time)
}

function formatDuration(seconds: number): string {
  return t('recognize.timeline.elapsed', { duration: Math.max(0, seconds).toFixed(1) })
}

function onScroll(): void {
  const list = scroller.value
  if (list) followLatest = list.scrollHeight - list.scrollTop - list.clientHeight < 28
}

watch(selectedAttempt, () => { followLatest = true })
watch(visibleEvents, async () => {
  if (!followLatest) return
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
})
watch(activeEvent, (event, _, onCleanup) => {
  if (!event) return
  const updateClock = () => { now.value = Date.now() / 1000 }
  updateClock()
  const clock = window.setInterval(updateClock, 100)
  onCleanup(() => window.clearInterval(clock))
}, { immediate: true })
</script>

<style scoped>
.recognition-timeline { display: flex; flex: 1; flex-direction: column; gap: 12px; min-height: 0; min-width: 0; color: var(--text-primary); }
header { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; }
h3 { margin: 0; font-size: 16px; }
.connection-status, .timeline-summary, .timeline-empty { font-size: 12px; color: var(--text-secondary); }
.timeline-scroll {
  overflow: auto;
  min-height: 0;
  flex: 1;
  padding-inline-end: 12px;
}
.timeline-events { list-style: none; padding: 0; margin: 0; }
.timeline-row { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 12px; padding: 8px 0; border-bottom: 1px solid var(--border); font-size: 12px; }
.timeline-row.saved .timeline-message { color: var(--success); }
.timeline-row.failed .timeline-message { color: var(--danger); }
.timeline-row:last-child.running .timeline-message { color: var(--accent); }
time, .timeline-duration { color: var(--text-tertiary); font-variant-numeric: tabular-nums; white-space: nowrap; }
.timeline-message { display: flex; align-items: baseline; gap: 6px; overflow-wrap: anywhere; }
.timeline-message > span:first-child { min-width: 0; }
.timeline-spinner {
  display: inline-block;
  flex: 0 0 auto;
  align-self: center;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: conic-gradient(from 30deg, transparent 12%, var(--accent));
  mask: radial-gradient(closest-side, transparent calc(100% - 1.7px), #000 calc(100% - 1.2px));
  animation: timeline-spin 1s linear infinite;
}
@keyframes timeline-spin { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) {
  .timeline-spinner { animation: none; }
}
.timeline-empty { margin: auto; }
</style>
