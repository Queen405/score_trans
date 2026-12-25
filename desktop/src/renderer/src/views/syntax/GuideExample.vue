<template>
  <div class="blocktop">
    <strong>{{ labels.example }}</strong>
    <button
      class="textAct copy-example"
      @click="$emit('copy')"
    >
      <NIcon
        :component="CopyOutline"
        :size="15"
      />
      {{ labels.copy }}
    </button>
  </div>
  <div class="source">
    <div
      v-for="(tokens, line) in lines"
      :key="line"
      class="line"
    >
      <span
        class="num"
        aria-hidden="true"
      >{{ line + 1 }}</span>
      <code class="value"><span
        v-for="(token, index) in tokens"
        :key="index"
        :class="'token-' + token.type"
      >{{ token.text }}</span></code>
    </div>
  </div>
  <div class="blocktop">
    <strong>{{ labels.preview }}</strong>
    <button
      v-if="!entry.silent"
      class="textAct listen"
      :aria-pressed="state !== 'idle'"
      @click="toggle(entry.example)"
    >
      <NIcon
        :component="state === 'idle' ? PlayOutline : StopOutline"
        :size="15"
      />
      {{ playLabel }}
    </button>
  </div>
  <div
    v-if="error || invalid"
    class="music status"
    role="alert"
  >
    {{ labels.renderError }}
    <button
      class="textAct"
      @click="request"
    >
      {{ labels.retry }}
    </button>
  </div>
  <GuideScore
    v-else-if="svg"
    role="button"
    tabindex="0"
    :title="labels.zoom"
    :aria-label="labels.zoom"
    :svg="svg"
    :entry="entry"
    :group="group"
    @invalid="invalid = true"
    @click="zoom"
    @keydown.enter.stop.prevent="zoom"
    @keydown.space.stop.prevent="zoom"
  >
    <NIcon
      :component="ExpandOutline"
      :size="15"
    />
  </GuideScore>
  <div
    v-else
    class="music status"
    role="status"
  >
    {{ labels.loading }}
  </div>
  <dialog
    ref="reader"
    :aria-label="labels.zoom"
    @click.self="reader?.close()"
    @close="enlarged = false"
  >
    <div class="dlg-top">
      <strong>{{ entry.name }}</strong>
      <button
        v-if="!entry.silent"
        class="textAct listen"
        @click="toggle(entry.example)"
      >
        <NIcon :component="state === 'idle' ? PlayOutline : StopOutline" />
        {{ playLabel }}
      </button>
      <button
        class="icon-button"
        :aria-label="labels.close"
        @click="reader?.close()"
      >
        <NIcon :component="CloseOutline" />
      </button>
    </div>
    <GuideScore
      v-if="enlarged && svg"
      :svg="svg"
      :entry="entry"
      :group="group"
      @invalid="reader?.close()"
    />
  </dialog>
</template>

<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import { NIcon, useMessage } from 'naive-ui'
import { CloseOutline, CopyOutline, ExpandOutline, PlayOutline, StopOutline } from '@vicons/ionicons5'
import { useLiveJianpuPreview } from '../../composables/useLiveJianpuPreview'
import { chordBlockLineIndexes, lyricBlockLineIndexes, tokenizeJianpuLine, type JianpuSyntaxToken } from '../../utils/jianpuSyntax'
import { useExampleAudio } from './useExampleAudio'
import GuideScore from './GuideScore.vue'
import type { GuideEntry, GuideMessages } from './guide'

const props = defineProps<{ entry: GuideEntry; labels: GuideMessages; active: boolean }>()
defineEmits<{ copy: [] }>()
const reader = ref<InstanceType<typeof window.HTMLDialogElement>>()
const enlarged = ref(false)
const invalid = ref(false)
const message = useMessage()
const { state, group, toggle, stop } = useExampleAudio(() => message.error(props.labels.playError))
const playLabel = computed(() => state.value === 'idle' ? props.labels.play
  : state.value === 'playing' ? props.labels.stop : props.labels.loading)
const { svg, error, update, dispose } = useLiveJianpuPreview()

function exampleTokens(token: JianpuSyntaxToken): { text: string; type: string }[] {
  if (!['note', 'rest', 'chord'].includes(token.type)) return [token]
  // Highlight duration prefixes without splitting the microtonal accidentals qs and qf.
  const split = token.text.match(/^([(~]*)([whs]|q(?![sf])|d+)?(.*?)([)~]*)$/)
  if (!split) return [token]
  return [
    { text: split[1], type: 'mark' },
    { text: split[2], type: 'prefix' },
    { text: split[3], type: token.type },
    { text: split[4], type: 'mark' },
  ].filter(part => part.text)
}

const lines = computed(() => {
  const lyrics = lyricBlockLineIndexes(props.entry.example)
  const chords = chordBlockLineIndexes(props.entry.example)
  return props.entry.example.split('\n').map((text, index) => {
    if (lyrics.has(index)) return [{ text, type: 'lyrics' }]
    if (chords.has(index)) return [{ text, type: 'chords' }]
    if (text.startsWith('instrument=')) return [{ text, type: 'metadata' }]
    return tokenizeJianpuLine(text).flatMap(exampleTokens)
  })
})

function zoom() {
  reader.value?.showModal()
  enlarged.value = true
}

function request() {
  invalid.value = false
  update({
    documentId: props.entry.id + ':' + props.entry.example,
    enabled: props.active,
    // Two short measures fit in 436 layout units plus the live renderer's side margins.
    request: { jianpu_text: props.entry.example, preview_width: 484, measure_number_mode: 'none' },
  })
}

watch([() => props.active, () => props.entry.id, () => props.entry.example, () => props.labels], () => {
  stop()
  reader.value?.close()
  request()
}, { immediate: true })
onUnmounted(dispose)
</script>
