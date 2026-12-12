<template>
  <div
    class="divider"
    :class="{ dragging }"
    role="separator"
    aria-orientation="vertical"
    :aria-label="label"
    :title="label"
    :aria-valuemin="size.min"
    :aria-valuemax="size.max"
    :aria-valuenow="size.width"
    tabindex="0"
    @pointerdown="start"
    @pointermove="move"
    @pointerup="finish"
    @pointercancel="finish"
    @lostpointercapture="finish"
    @dblclick="emit('resize', undefined)"
    @keydown="key"
  />
</template>

<script setup lang="ts">
import { ref } from 'vue'

const props = defineProps<{
  label: string
  size: { min: number; max: number; width: number }
  direction: 1 | -1
}>()
const emit = defineEmits<{ resize: [number | undefined] }>()
const dragging = ref(false)
let pointer = -1
let startX = 0
let width = 0

function resize(value: number) {
  emit('resize', Math.round(Math.min(props.size.max, Math.max(props.size.min, value))))
}

function start(event: PointerEvent) {
  if (event.button !== 0 || !event.isPrimary) return
  event.preventDefault()
  pointer = event.pointerId
  startX = event.clientX
  width = props.size.width
  ;(event.currentTarget as HTMLElement).setPointerCapture(pointer)
  dragging.value = true
}

function move(event: PointerEvent) {
  if (pointer === event.pointerId) resize(width + props.direction * (event.clientX - startX))
}

function finish(event: PointerEvent) {
  if (pointer !== event.pointerId) return
  pointer = -1
  dragging.value = false
}

function key(event: KeyboardEvent) {
  const step = props.direction * (event.shiftKey ? 32 : 8)
  switch (event.key) {
    case 'ArrowLeft': resize(props.size.width - step); break
    case 'ArrowRight': resize(props.size.width + step); break
    case 'Home': resize(props.size.min); break
    case 'End': resize(props.size.max); break
    case 'Enter': emit('resize', undefined); break
    default: return
  }
  event.preventDefault()
  event.stopPropagation()
}
</script>

<style scoped>
.divider {
  position: absolute;
  inset-block: 0;
  width: 10px;
  z-index: 3;
  cursor: col-resize;
  touch-action: none;
  outline: none;
  user-select: none;
}
.resize-left { right: -8px; }
.resize-right { left: -3px; }
.divider::after {
  content: "";
  position: absolute;
  inset-block: 0;
  width: 3px;
  background: var(--divider-accent, var(--accent));
  opacity: 0;
}
.resize-left::after { right: 6px; }
.resize-right::after { left: 1px; }
.divider:hover::after { opacity: .65; transition: opacity 90ms ease 100ms; }
.divider:focus-visible::after,
.divider.dragging::after { opacity: 1; transition: none; }
</style>
