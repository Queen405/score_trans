<template>
  <div class="music">
    <div
      v-if="title"
      class="stitle"
    >
      {{ title }}
    </div>
    <div
      v-if="entry.header"
      class="scorehead"
    >
      <span v-if="entry.header === 'key' || full">{{ key }}</span>
      <span
        v-if="entry.header === 'meter' || full"
        class="meter"
      ><i>{{ beats }}</i><i>{{ unit }}</i></span>
      <span
        v-if="entry.header === 'tempo' || full"
        class="bpm"
      >♩ = {{ tempo }}</span>
    </div>
    <div ref="host" />
    <slot />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch, onMounted } from 'vue'
import type { GuideEntry } from './guide'
import { sanitizeSvg } from '../../utils/svgSanitizer'

const props = defineProps<{ svg: string; entry: GuideEntry; group: number }>()
const emit = defineEmits<{ invalid: [] }>()
const host = ref<HTMLElement>()
const full = computed(() => props.entry.header === 'all')
const title = computed(() => props.entry.example.match(/^title=(.+)$/m)?.[1])
const key = computed(() => props.entry.example.match(/^1=\S+/m)?.[0])
const meter = computed(() => props.entry.example.match(/(?:^|\s)(\d+)\/(\d+)(?:\s|$)/))
const beats = computed(() => meter.value?.[1])
const unit = computed(() => meter.value?.[2])
const tempo = computed(() => props.entry.example.match(/^tempo=(\d+)/m)?.[1])

function highlight() {
  host.value?.querySelectorAll('[data-note-group]').forEach(node => {
    node.classList.toggle('playing', Number(node.getAttribute('data-note-group')) === props.group)
  })
}

function render() {
  if (!host.value) return
  try {
    const svg = sanitizeSvg(props.svg)
    // The guide supplies its own scoped ink colors and only the metadata being taught.
    svg.querySelectorAll('style, .page-background, .page-number, .score-title, .score-meta, text[opacity="0"]')
      .forEach(node => node.remove())
    svg.removeAttribute('width')
    svg.removeAttribute('height')
    svg.classList.add('score')
    svg.setAttribute('role', 'img')
    svg.setAttribute('aria-label', props.entry.name)
    host.value.replaceChildren(svg)
    const box = svg.getBBox()
    if (!box.width || !box.height) throw new Error('Empty example')
    const width = Math.max(430, box.width + 18)
    svg.setAttribute('viewBox', [box.x - (width - box.width) / 2, box.y - 10, width, box.height + 20].join(' '))
    highlight()
  } catch {
    host.value.replaceChildren()
    emit('invalid')
  }
}

onMounted(render)
watch([() => props.svg, () => props.entry.name], render, { flush: 'post' })
watch(() => props.group, highlight)
</script>
