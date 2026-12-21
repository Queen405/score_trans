<template>
  <div
    class="ws-divider"
    role="separator"
    tabindex="0"
    aria-orientation="vertical"
    aria-controls="workspace-original-pane"
    :aria-valuemin="WORKSPACE_PANE_MIN"
    :aria-valuemax="WORKSPACE_PANE_MAX"
    :aria-valuenow="Math.round(workspaceLeftRatio)"
    :aria-label="t('convert.panel.resizeTitle')"
    :title="t('convert.panel.resizeTitle')"
    @pointerdown="startWorkspaceResize"
    @pointermove="moveWorkspaceResize"
    @lostpointercapture="finishWorkspaceResize"
    @keydown="resizeWorkspaceWithKeyboard"
  />

  <div
    v-if="workspaceResize?.showCenterGuide"
    class="ws-center-guide"
    :class="{ 'ws-center-guide-snapped': workspaceLeftRatio === WORKSPACE_CENTER_RATIO }"
    aria-hidden="true"
  >
    <span
      v-if="workspaceLeftRatio === WORKSPACE_CENTER_RATIO"
      class="ws-center-guide-label"
    >{{ t('convert.panel.centered') }}</span>
  </div>
</template>

<script setup lang="ts">
import type { useWorkspacePanes } from '../composables/useWorkspacePanes'
import { t } from '../i18n'

const props = defineProps<{ panes: ReturnType<typeof useWorkspacePanes> }>()
const {
  WORKSPACE_PANE_MIN, WORKSPACE_PANE_MAX, WORKSPACE_CENTER_RATIO, workspaceLeftRatio,
  workspaceResize, startWorkspaceResize, moveWorkspaceResize,
  finishWorkspaceResize, resizeWorkspaceWithKeyboard,
} = props.panes
</script>

<style scoped>
.ws-divider {
  position: absolute;
  z-index: 3;
  inset-block: 0;
  left: var(--workspace-left-width);
  width: 10px;
  transform: translateX(-50%);
  cursor: col-resize;
  touch-action: none;
}

.ws-divider::before,
.ws-divider::after {
  content: '';
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  background: var(--border);
  transition: background 0.2s;
}

.ws-divider::before {
  inset-block: 0;
  width: 1px;
}

.ws-divider::after {
  top: 50%;
  width: 5px;
  height: 56px;
  transform: translate(-50%, -50%);
  border-radius: 3px;
  box-shadow: 0 0 0 3px var(--bg-surface);
}

.ws-divider:hover::before,
.ws-divider:hover::after,
.ws-divider:focus-visible::before,
.ws-divider:focus-visible::after,
.ws-layout-resizing .ws-divider::before,
.ws-layout-resizing .ws-divider::after {
  background: var(--accent);
}

.ws-center-guide {
  position: absolute;
  z-index: 4;
  inset-block: 0;
  left: 50%;
  transform: translateX(-50%);
  border-left: 1px dashed var(--accent);
  pointer-events: none;
}

.ws-center-guide-snapped {
  border-left: 2px solid var(--accent);
}

.ws-center-guide-label {
  position: absolute;
  top: 10px;
  left: -1px;
  transform: translateX(-50%);
  padding: 3px 8px;
  border: 1px solid var(--accent);
  border-radius: 4px;
  background: var(--bg-surface);
  color: var(--accent);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
}

@media (max-width: 900px) {
  .ws-divider,
  .ws-center-guide {
    display: none;
  }
}
</style>
