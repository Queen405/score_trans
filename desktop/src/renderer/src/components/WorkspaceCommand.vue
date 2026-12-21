<template>
  <n-button
    class="ws-command"
    :size="size"
    quaternary
    :title="label"
    :aria-label="label"
  >
    <template #icon>
      <slot />
    </template>
    <span class="ws-command-label">{{ label }}</span>
  </n-button>
</template>

<script setup lang="ts">
import { NButton } from 'naive-ui'

withDefaults(defineProps<{
  label: string
  size?: 'small' | 'tiny'
}>(), { size: 'small' })
</script>

<style scoped>
.ws-command {
  flex: none;
  padding-inline: 7px;
  border-radius: 3px;
}

/* 开关的底色只表示开启状态，避免按钮失活后仍显示 Naive UI 的焦点底色。 */
.ws-command[aria-pressed]:not(:disabled) {
  background-color: transparent;
}

.ws-command[aria-pressed='true']:not(:disabled) {
  background-color: color-mix(in srgb, var(--text-primary) 6%, transparent);
}

.ws-command[aria-pressed]:hover:not(:disabled) {
  color: var(--text-primary);
}

.ws-command:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: -1px;
}

.ws-command :deep(.n-button__icon) {
  width: 16px;
  height: 16px;
  font-size: 16px;
  margin-inline-end: 5px;
}

:slotted(svg) {
  display: block;
  width: 16px;
  height: 16px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}

/* 工作台宽度不含活动栏和历史抽屉，两处工具栏共用同一切换条件。 */
@container workspace (max-width: 1152px) {
  .ws-command {
    width: 30px;
    padding-inline: 0;
  }

  .ws-command :deep(.n-button__icon) {
    margin-inline-end: 0;
  }

  .ws-command-label {
    display: none;
  }
}
</style>
