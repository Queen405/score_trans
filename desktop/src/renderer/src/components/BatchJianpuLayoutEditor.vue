<template>
  <teleport to=".app-shell">
    <div
      ref="modalRef"
      class="batch-layout-modal"
      role="dialog"
      aria-modal="true"
      :aria-label="t('convert.layout.title')"
      tabindex="-1"
      @keydown.esc="emit('cancel')"
    >
      <div class="batch-layout-backdrop" />
      <section class="batch-layout-frame">
        <header class="batch-layout-header">
          <div class="batch-layout-heading">
            <h2 id="batch-layout-title">
              {{ t('convert.layout.title') }}
            </h2>
          </div>
          <div class="batch-layout-header-actions">
            <n-button
              size="small"
              quaternary
              :disabled="applying"
              @click="emit('restore-global')"
            >
              {{ t('convert.layout.restoreGlobal') }}
            </n-button>
            <n-button
              size="small"
              quaternary
              circle
              :disabled="applying"
              :aria-label="t('common.action.close')"
              @click="emit('cancel')"
            >
              <template #icon>
                <n-icon><CloseOutline /></n-icon>
              </template>
            </n-button>
          </div>
        </header>

        <div class="batch-layout-content">
          <aside class="batch-layout-settings">
            <div class="batch-layout-body">
              <jianpu-layout-settings-panel
                :model-value="modelValue"
                :disabled-rhythm-gaps="unavailableRhythmGaps"
                compact
                @update:model-value="emit('update:modelValue', $event)"
              />
            </div>
          </aside>

          <section class="batch-layout-preview-panel">
            <header class="batch-layout-preview-header">
              <span>{{ t('convert.panel.finalRender') }}</span>
              <div class="batch-layout-page-nav">
                <n-button
                  size="small"
                  quaternary
                  circle
                  :disabled="pageIndex <= 0"
                  :aria-label="t('convert.layout.previousPage')"
                  @click="emit('update:pageIndex', pageIndex - 1)"
                >
                  <template #icon>
                    <n-icon><ChevronBackOutline /></n-icon>
                  </template>
                </n-button>
                <n-input-number
                  class="batch-layout-page-input"
                  :value="pageIndex + 1"
                  :min="1"
                  :max="Math.max(1, pageCount)"
                  :show-button="false"
                  size="small"
                  @update:value="jumpToPage"
                />
                <span class="batch-layout-page-count">/ {{ pageCount }}</span>
                <n-button
                  size="small"
                  quaternary
                  circle
                  :disabled="pageIndex >= pageCount - 1"
                  :aria-label="t('convert.layout.nextPage')"
                  @click="emit('update:pageIndex', pageIndex + 1)"
                >
                  <template #icon>
                    <n-icon><ChevronForwardOutline /></n-icon>
                  </template>
                </n-button>
              </div>
            </header>
            <div class="batch-layout-preview">
              <publication-preview
                v-if="svgFileId"
                :svg-file-id="svgFileId"
                :persist-view-state="false"
                :ocr-text="ocrText"
                :editable-ocr="false"
                :ocr-overlay-allowed="false"
                :source-interactions-enabled="false"
                :layout-guide="bottomGuide"
              />
              <div
                v-else
                class="batch-layout-preview-empty"
              >
                {{ t('convert.panel.noRender') }}
              </div>
            </div>
          </section>
        </div>

        <footer class="batch-layout-footer">
          <div
            v-if="statusText"
            class="batch-layout-status"
            :class="{ error: !!error }"
            role="status"
          >
            <n-spin
              v-if="loading"
              size="small"
            />
            <span>{{ statusText }}</span>
          </div>
          <div class="batch-layout-actions">
            <n-button
              :disabled="applying"
              @click="emit('cancel')"
            >
              {{ t('common.action.cancel') }}
            </n-button>
            <n-button
              type="primary"
              :loading="applying"
              :disabled="!canApply"
              @click="emit('apply')"
            >
              {{ t('common.action.apply') }}
            </n-button>
          </div>
        </footer>
      </section>
    </div>
  </teleport>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { NButton, NIcon, NInputNumber, NSpin } from 'naive-ui'
import { ChevronBackOutline, ChevronForwardOutline, CloseOutline } from '@vicons/ionicons5'
import { t } from '../i18n'
import type { JianpuLayoutConfig } from '../utils/jianpuLayout'
import { disabledRhythmGaps, layoutPreviewEffect, type LayoutPagePreview } from '../utils/layoutPreview'
import JianpuLayoutSettingsPanel from './settings/JianpuLayoutSettingsPanel.vue'
import PublicationPreview from './PublicationPreview.vue'

const props = defineProps<{
  modelValue: JianpuLayoutConfig
  mode: 'override' | 'global'
  loading: boolean
  applying: boolean
  canApply: boolean
  error: string
  svgFileId: string
  ocrText: string
  pageIndex: number
  pageCount: number
  layoutPages: (LayoutPagePreview | null)[]
  hasCurrentLayoutPreview: boolean
  previousLayoutPages: (LayoutPagePreview | null)[]
}>()
const emit = defineEmits<{
  'update:modelValue': [value: JianpuLayoutConfig]
  'update:pageIndex': [value: number]
  cancel: []
  apply: []
  'restore-global': []
}>()
const modalRef = ref<HTMLElement>()
const editedField = ref<keyof JianpuLayoutConfig | null>(null)
const unavailableRhythmGaps = computed(() => props.hasCurrentLayoutPreview && !props.error
  ? disabledRhythmGaps(props.layoutPages, props.pageCount)
  : [])
watch(() => props.modelValue, (next, previous) => {
  const changed = (Object.keys(next) as (keyof JianpuLayoutConfig)[])
    .filter((field) => next[field] !== previous[field])
  editedField.value = changed.length === 1 ? changed[0]! : null
})

const bottomGuide = computed(() => {
  if (editedField.value !== 'jianpu_margin_bottom_mm'
    && editedField.value !== 'jianpu_footer_protection_mm') return null
  return props.layoutPages[props.pageIndex] ?? null
})

const statusText = computed(() => {
  if (props.error) return props.error
  if (props.loading) return t('convert.layout.previewLoading')
  if (props.mode === 'global') return t('convert.layout.applyGlobalHint')
  if (!editedField.value) return ''
  const effect = layoutPreviewEffect(
    editedField.value, props.pageIndex, props.layoutPages, props.previousLayoutPages,
  )
  let hint = ''
  if (effect?.kind === 'other-pages') {
    hint = t('convert.layout.previewOtherPages', { pages: effect.pages.join(', ') })
  } else if (effect?.kind === 'page-count') {
    hint = t('convert.layout.previewPageCount', { count: effect.count })
  } else if (effect?.kind === 'inapplicable') {
    hint = t(`convert.layout.previewFeatures.${effect.feature}`)
  } else if (effect?.kind === 'unchanged') {
    hint = t('convert.layout.previewNoEffect')
  }
  if (bottomGuide.value) {
    const { marginY, footerY } = bottomGuide.value
    const limit = t(marginY <= footerY ? 'convert.layout.bottomMarginLimit' : 'convert.layout.footerLimit')
    return hint ? `${hint} · ${limit}` : limit
  }
  return hint
})

function jumpToPage(value: number | null): void {
  if (value === null) return
  const page = Math.max(1, Math.min(props.pageCount, Math.trunc(value)))
  emit('update:pageIndex', page - 1)
}

onMounted(() => {
  void nextTick(() => modalRef.value?.focus())
})
</script>

<style scoped>
.batch-layout-modal {
  position: fixed;
  inset: 0;
  z-index: 1000;
  display: grid;
  place-items: center;
  padding: 24px;
  outline: none;
}

.batch-layout-backdrop {
  position: absolute;
  inset: 0;
  background: rgba(24, 28, 34, 0.3);
  backdrop-filter: grayscale(82%) blur(3px);
  -webkit-backdrop-filter: grayscale(82%) blur(3px);
}

.batch-layout-frame {
  position: relative;
  width: min(1440px, calc(100vw - 48px));
  height: min(920px, calc(100vh - 48px));
  min-height: 480px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.42);
  border-radius: 18px;
  background: transparent;
  box-shadow: 0 28px 90px rgba(15, 23, 42, 0.24);
}

.batch-layout-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 18px 22px;
  border-bottom: 1px solid rgba(127, 137, 149, 0.2);
  background: rgba(248, 250, 252, 0.84);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
}

.batch-layout-heading {
  min-width: 0;
}

.batch-layout-eyebrow {
  display: block;
  overflow: hidden;
  margin-bottom: 3px;
  color: var(--text-tertiary);
  font-size: 10px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.batch-layout-heading h2 {
  display: inline;
  margin: 0 12px 0 0;
  color: var(--text-primary);
  font-size: 20px;
  font-weight: 650;
  letter-spacing: -0.02em;
}

.batch-layout-mode {
  color: var(--text-tertiary);
  font-size: 11px;
}

.batch-layout-header-actions {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  gap: 8px;
}

.batch-layout-content {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(310px, 380px) minmax(0, 1fr);
  gap: 12px;
  padding: 12px;
  background: rgba(235, 238, 241, 0.5);
}

.batch-layout-settings,
.batch-layout-preview-panel {
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  border: 1px solid rgba(127, 137, 149, 0.2);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.82);
  backdrop-filter: blur(16px);
  -webkit-backdrop-filter: blur(16px);
}

.batch-layout-settings {
  overflow-y: auto;
}

.batch-layout-body {
  min-height: 100%;
  padding: 4px 18px 20px;
}

.batch-layout-body :deep(.sv-section) {
  padding: 16px 0;
}

.batch-layout-body :deep(.sv-section-heading) {
  margin-bottom: 12px;
}

.batch-layout-body :deep(.sv-form-stack) {
  gap: 14px;
}

.batch-layout-body :deep(.sv-form-row) {
  grid-template-columns: minmax(104px, 0.42fr) minmax(0, 1fr);
  gap: 12px;
}

.batch-layout-body :deep(.sv-form-control) {
  min-width: 0;
}

.batch-layout-body :deep(.sv-layout-control) {
  grid-template-columns: minmax(60px, 1fr) 112px;
  gap: 10px;
}

.batch-layout-preview-panel {
  display: flex;
  flex-direction: column;
  background: rgba(250, 251, 252, 0.9);
}

.batch-layout-preview-header {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 48px;
  padding: 7px 12px 7px 16px;
  border-bottom: 1px solid rgba(127, 137, 149, 0.18);
  color: var(--text-secondary);
  font-size: 12px;
  font-weight: 600;
}

.batch-layout-page-nav {
  display: flex;
  align-items: center;
  gap: 5px;
}

.batch-layout-page-input {
  width: 52px;
  text-align: center;
}

.batch-layout-page-count {
  min-width: 28px;
  color: var(--text-tertiary);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.batch-layout-preview {
  flex: 1;
  min-height: 0;
  display: flex;
  padding: 10px;
}

.batch-layout-preview :deep(.svg-preview) {
  width: 100%;
}

.batch-layout-preview :deep(.preview-viewport) {
  background: rgba(229, 232, 235, 0.64);
}

.batch-layout-preview-empty {
  flex: 1;
  display: grid;
  place-items: center;
  color: var(--text-tertiary);
}

.batch-layout-footer {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 12px 22px;
  border-top: 1px solid rgba(127, 137, 149, 0.2);
  background: rgba(248, 250, 252, 0.84);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
}

.batch-layout-status {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-tertiary);
  font-size: 11px;
  line-height: 1.5;
}

.batch-layout-status.error {
  color: var(--danger);
}

.batch-layout-actions {
  display: flex;
  flex-shrink: 0;
  gap: 10px;
  margin-left: auto;
}

.theme-dark .batch-layout-backdrop {
  background: rgba(0, 0, 0, 0.55);
  backdrop-filter: blur(2px);
}

.theme-dark .batch-layout-frame {
  border-color: var(--border);
  border-radius: 12px;
  background: var(--bg-base);
  color: var(--text-primary);
  box-shadow: 0 24px 72px rgba(0, 0, 0, 0.48);
}

.theme-dark .batch-layout-content {
  background: transparent;
}

.theme-dark .batch-layout-header,
.theme-dark .batch-layout-footer,
.theme-dark .batch-layout-settings,
.theme-dark .batch-layout-preview-panel {
  border-color: var(--border);
  background: var(--bg-elevated);
  backdrop-filter: none;
}

.theme-dark .batch-layout-settings,
.theme-dark .batch-layout-preview-panel {
  border-radius: 10px;
}

.theme-dark .batch-layout-preview-header {
  border-color: var(--border);
}

.theme-dark .batch-layout-preview :deep(.preview-viewport),
.theme-dark .batch-layout-preview-empty {
  background: var(--bg-surface);
}

.theme-dark .batch-layout-body :deep(.sv-section-divider) {
  margin-block: 8px;
}

@media (max-width: 900px) {
  .batch-layout-modal {
    padding: 12px;
  }

  .batch-layout-frame {
    width: calc(100vw - 24px);
    height: calc(100vh - 24px);
  }

  .batch-layout-content {
    grid-template-columns: minmax(270px, 320px) minmax(0, 1fr);
    gap: 8px;
    padding: 8px;
  }

  .batch-layout-body {
    padding-inline: 12px;
  }

  .batch-layout-body :deep(.sv-form-row) {
    grid-template-columns: 1fr;
    gap: 6px;
  }

  .batch-layout-mode {
    display: none;
  }
}
</style>
