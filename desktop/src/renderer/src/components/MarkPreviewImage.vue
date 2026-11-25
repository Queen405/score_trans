<template>
  <span
    ref="triggerRef"
    class="mark-preview-trigger"
    tabindex="0"
    @mouseenter="show"
    @mouseleave="hide"
    @focus="show"
    @blur="hide"
  >
    <slot />
  </span>
  <teleport to="body">
    <transition name="mark-preview-fade">
      <span
        v-if="visible && src"
        class="mark-preview-card"
        :style="position"
        role="tooltip"
      >
        <img
          v-if="!failed"
          :src="src"
          :alt="alt"
          @error="failed = true"
        >
        <span
          v-else
          class="mark-preview-unavailable"
        >{{ t('syntax.preview.unavailable') }}</span>
      </span>
    </transition>
  </teleport>
</template>

<script setup lang="ts">
import { nextTick, onUnmounted, ref, watch } from 'vue'
import { t } from '../i18n'

const props = withDefaults(defineProps<{
  src?: string
  alt: string
}>(), {
  src: undefined,
})

const visible = ref(false)
const failed = ref(false)
const triggerRef = ref<HTMLElement>()
const position = ref({ left: '0px', top: '0px' })
const CARD_WIDTH = 260
const CARD_HEIGHT = 190

function updatePosition(): void {
  const rect = triggerRef.value?.getBoundingClientRect()
  if (!rect) return
  const left = Math.max(
    12,
    Math.min(rect.left, window.innerWidth - CARD_WIDTH - 12),
  )
  const below = rect.bottom + 8
  const top = below + CARD_HEIGHT <= window.innerHeight - 12
    ? below
    : Math.max(12, rect.top - CARD_HEIGHT - 8)
  position.value = { left: `${left}px`, top: `${top}px` }
}

function show(): void {
  if (!props.src) return
  failed.value = false
  visible.value = true
  void nextTick(updatePosition)
  window.addEventListener('resize', updatePosition)
  window.addEventListener('scroll', updatePosition, true)
}

function hide(): void {
  visible.value = false
  window.removeEventListener('resize', updatePosition)
  window.removeEventListener('scroll', updatePosition, true)
}

watch(() => props.src, () => {
  failed.value = false
  if (visible.value) void nextTick(updatePosition)
})

onUnmounted(hide)
</script>

<style scoped>
.mark-preview-trigger {
  display: inline-flex;
  max-width: 100%;
  cursor: help;
  outline: none;
}

.mark-preview-trigger:focus-visible {
  border-radius: 3px;
  box-shadow: 0 0 0 2px var(--accent-light);
}

.mark-preview-card {
  position: fixed;
  z-index: 4000;
  display: block;
  width: 260px;
  max-width: calc(100vw - 24px);
  padding: 7px;
  border: 1px solid var(--border, #e9ecef);
  border-radius: 8px;
  background: var(--bg-elevated, #fff);
  box-shadow: 0 8px 24px rgba(15, 23, 42, 0.16);
  pointer-events: none;
}

.mark-preview-card img {
  display: block;
  width: 100%;
  max-height: 166px;
  border-radius: 4px;
  background: #fff;
  object-fit: contain;
}

.mark-preview-unavailable {
  display: grid;
  min-height: 48px;
  place-items: center;
  color: var(--text-tertiary, #868e96);
  font-size: 12px;
}

.mark-preview-fade-enter-active,
.mark-preview-fade-leave-active {
  transition: opacity 0.1s ease;
}

.mark-preview-fade-enter-from,
.mark-preview-fade-leave-to {
  opacity: 0;
}
</style>
