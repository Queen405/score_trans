<template>
  <div class="sv-panel">
    <section class="sv-section">
      <div class="sv-section-heading">
        <h3>{{ t('settings.appearance.layoutPage') }}</h3>
      </div>
      <div class="sv-form-stack">
        <settings-form-row
          :label="t('settings.appearance.measuresPerSystem')"
        >
          <div>
            <n-select
              v-if="compact"
              v-model:value="layout.jianpu_measures_per_system"
              :options="measureOptions"
              size="small"
            />
            <n-radio-group
              v-else
              v-model:value="layout.jianpu_measures_per_system"
              class="sv-theme-options"
              size="small"
            >
              <n-radio-button :value="0">
                {{ t('settings.appearance.measuresAutomatic') }}
              </n-radio-button>
              <n-radio-button
                v-for="count in [3, 4, 5, 6, 7, 8]"
                :key="count"
                :value="count"
              >
                {{ t('settings.appearance.measuresFixed', { count }) }}
              </n-radio-button>
            </n-radio-group>
          </div>
        </settings-form-row>
        <settings-form-row
          :label="t('settings.appearance.pageSpacing')"
        >
          <n-select
            v-if="compact"
            :value="layout.jianpu_balance_systems === false ? 'precise' : 'balanced'"
            :options="spacingOptions"
            size="small"
            @update:value="layout.jianpu_balance_systems = $event === 'balanced'"
          />
          <div v-else>
            <n-radio-group
              :value="layout.jianpu_balance_systems === false ? 'precise' : 'balanced'"
              class="sv-theme-options"
              size="small"
              @update:value="layout.jianpu_balance_systems = $event === 'balanced'"
            >
              <n-radio-button
                v-for="option in spacingOptions"
                :key="option.value"
                :value="option.value"
              >
                {{ option.label }}
              </n-radio-button>
            </n-radio-group>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.contentScale')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_content_scale_percent"
              :min="65"
              :max="100"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_content_scale_percent"
              :min="65"
              :max="100"
              :step="1"
              size="small"
            >
              <template #suffix>
                %
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.marginTop')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_margin_top_mm"
              :min="0"
              :max="50"
              :step="0.5"
            />
            <n-input-number
              v-model:value="layout.jianpu_margin_top_mm"
              :min="0"
              :max="50"
              :step="0.5"
              size="small"
            >
              <template #suffix>
                mm
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.marginBottom')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_margin_bottom_mm"
              :min="0"
              :max="50"
              :step="0.5"
            />
            <n-input-number
              v-model:value="layout.jianpu_margin_bottom_mm"
              :min="0"
              :max="50"
              :step="0.5"
              size="small"
            >
              <template #suffix>
                mm
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.marginLeft')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_margin_left_mm"
              :min="0"
              :max="50"
              :step="0.5"
            />
            <n-input-number
              v-model:value="layout.jianpu_margin_left_mm"
              :min="0"
              :max="50"
              :step="0.5"
              size="small"
            >
              <template #suffix>
                mm
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.marginRight')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_margin_right_mm"
              :min="0"
              :max="50"
              :step="0.5"
            />
            <n-input-number
              v-model:value="layout.jianpu_margin_right_mm"
              :min="0"
              :max="50"
              :step="0.5"
              size="small"
            >
              <template #suffix>
                mm
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.headerGap')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_header_gap_mm"
              :min="0"
              :max="30"
              :step="0.5"
            />
            <n-input-number
              v-model:value="layout.jianpu_header_gap_mm"
              :min="0"
              :max="30"
              :step="0.5"
              size="small"
            >
              <template #suffix>
                mm
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.footerProtection')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_footer_protection_mm"
              :min="0"
              :max="30"
              :step="0.5"
            />
            <n-input-number
              v-model:value="layout.jianpu_footer_protection_mm"
              :min="0"
              :max="30"
              :step="0.5"
              size="small"
            >
              <template #suffix>
                mm
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
      </div>
    </section>
    <div class="sv-section-divider" />
    <section class="sv-section">
      <div class="sv-section-heading">
        <h3>{{ t('settings.appearance.layoutTypography') }}</h3>
      </div>
      <div class="sv-form-stack">
        <settings-form-row :label="t('settings.appearance.noteFont')">
          <n-select
            v-model:value="layout.jianpu_note_font"
            :options="noteFontOptions"
            :aria-label="t('settings.appearance.noteFont')"
            size="small"
          />
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.noteWeight')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_note_weight"
              :min="minJianpuNoteWeight"
              :max="maxJianpuNoteWeight"
              :aria-label="t('settings.appearance.noteWeight')"
            />
            <n-input-number
              :value="layout.jianpu_note_weight"
              :min="minJianpuNoteWeight"
              :max="maxJianpuNoteWeight"
              :precision="0"
              :aria-label="t('settings.appearance.noteWeight')"
              size="small"
              @update:value="updateNoteWeight"
            />
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.noteSize')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_note_size_percent"
              :min="70"
              :max="140"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_note_size_percent"
              :min="70"
              :max="140"
              :step="1"
              size="small"
            >
              <template #suffix>
                %
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.lyricSize')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_lyric_size_percent"
              :min="60"
              :max="150"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_lyric_size_percent"
              :min="60"
              :max="150"
              :step="1"
              size="small"
            >
              <template #suffix>
                %
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.titleSize')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_title_size_percent"
              :min="60"
              :max="160"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_title_size_percent"
              :min="60"
              :max="160"
              :step="1"
              size="small"
            >
              <template #suffix>
                %
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row :label="t('settings.appearance.annotationSize')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_annotation_size_percent"
              :min="60"
              :max="150"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_annotation_size_percent"
              :min="60"
              :max="150"
              :step="1"
              size="small"
            >
              <template #suffix>
                %
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
      </div>
    </section>
    <div class="sv-section-divider" />
    <template
      v-for="(group, index) in gapGroups"
      :key="group.label"
    >
      <div
        v-if="index"
        class="sv-section-divider"
      />
      <section class="sv-section">
        <div class="sv-section-heading">
          <h3>{{ t(group.label) }}</h3>
        </div>
        <div class="sv-form-stack">
          <settings-form-row
            v-for="field in group.fields"
            :key="field.key"
            :label="t(field.label)"
          >
            <div class="sv-layout-control">
              <n-slider
                :value="jianpuGapPixels(modelValue, field.key)"
                :min="0"
                :max="maxGapPixels"
                :step="1"
                @update:value="updateGapPixels(field.key, $event)"
              />
              <n-input-number
                :value="jianpuGapPixels(modelValue, field.key)"
                :min="0"
                :max="maxGapPixels"
                :step="1"
                :precision="2"
                size="small"
                @update:value="updateGapPixels(field.key, $event)"
              >
                <template #suffix>
                  px
                </template>
              </n-input-number>
            </div>
          </settings-form-row>
        </div>
      </section>
    </template>
    <div class="sv-section-divider" />
    <section class="sv-section">
      <div class="sv-section-heading">
        <h3>{{ t('settings.appearance.layoutRhythm') }}</h3>
      </div>
      <div class="sv-form-stack">
        <settings-form-row :label="t('settings.appearance.breakBeamsAtBeat')">
          <n-switch v-model:value="layout.jianpu_break_beams_at_beat" />
        </settings-form-row>
        <settings-form-row
          :label="t('settings.appearance.shortNoteGap')"
          :hint="shortNoteGapDisabled ? t(layout.jianpu_measures_per_system
            ? 'settings.appearance.fixedShortNoteGapUnavailable'
            : 'settings.appearance.shortNoteGapUnavailable') : undefined"
        >
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_short_note_gap_percent"
              :disabled="shortNoteGapDisabled"
              :min="20"
              :max="180"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_short_note_gap_percent"
              :disabled="shortNoteGapDisabled"
              :min="20"
              :max="180"
              :step="1"
              size="small"
            >
              <template #suffix>
                %
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
        <settings-form-row
          :label="t('settings.appearance.beatGap')"
          :hint="beatGapDisabled ? t('settings.appearance.beatGapUnavailable') : undefined"
        >
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_beat_gap_percent"
              :disabled="beatGapDisabled"
              :min="0"
              :max="200"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_beat_gap_percent"
              :disabled="beatGapDisabled"
              :min="0"
              :max="200"
              :step="1"
              size="small"
            >
              <template #suffix>
                %
              </template>
            </n-input-number>
          </div>
        </settings-form-row>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { NInputNumber, NRadioButton, NRadioGroup, NSelect, NSlider, NSwitch } from 'naive-ui'
import { computed } from 'vue'
import { t } from '../../i18n'
import { jianpuGapPixels, maxGapPixels, minJianpuNoteWeight, maxJianpuNoteWeight, type JianpuGapPixelField, type JianpuLayoutConfig } from '../../utils/jianpuLayout'
import type { RhythmGapSetting } from '../../utils/layoutPreview'
import SettingsFormRow from './SettingsFormRow.vue'

const props = withDefaults(defineProps<{
  modelValue: JianpuLayoutConfig
  compact?: boolean
  disabledRhythmGaps?: readonly RhythmGapSetting[]
}>(), {
  compact: false,
  disabledRhythmGaps: () => [],
})
const emit = defineEmits<{
  'update:modelValue': [value: JianpuLayoutConfig]
}>()

const shortNoteGapDisabled = computed(() => props.disabledRhythmGaps.includes('jianpu_short_note_gap_percent'))
const beatGapDisabled = computed(() => props.disabledRhythmGaps.includes('jianpu_beat_gap_percent'))

const gapGroups = [
  {
    label: 'settings.appearance.layoutVoices',
    fields: [
      { key: 'jianpu_system_gap_px', label: 'settings.appearance.systemGap' },
      { key: 'jianpu_part_gap_px', label: 'settings.appearance.partGap' },
      { key: 'jianpu_voice_gap_px', label: 'settings.appearance.voiceGap' },
    ],
  },
  {
    label: 'settings.appearance.layoutLyrics',
    fields: [
      { key: 'jianpu_lyric_line_gap_px', label: 'settings.appearance.lyricLineGap' },
      { key: 'jianpu_lyric_note_gap_px', label: 'settings.appearance.lyricNoteGap' },
    ],
  },
] as const

function updateGapPixels(field: JianpuGapPixelField, value: number | null): void {
  if (value === null || value === jianpuGapPixels(props.modelValue, field)) return
  emit('update:modelValue', { ...props.modelValue, [field]: value })
}

function updateNoteWeight(value: number | null): void {
  if (value !== null && value !== layout.jianpu_note_weight) layout.jianpu_note_weight = value
}

// Keep the existing concise form template while routing every edit through a
// replacement object; neither global settings nor a batch draft is mutated in place.
const spacingOptions = computed(() => [
  { value: 'balanced', label: t('settings.appearance.balancedSpacing') },
  { value: 'precise', label: t('settings.appearance.preciseSpacing') },
])

const noteFontOptions = computed(() => [
  { label: t('settings.appearance.noteFontArial'), value: 'arial' },
  { label: 'Arimo', value: 'arimo' },
  { label: 'Noto Serif SC', value: 'noto-serif' },
])

const measureOptions = computed(() => [
  { label: t('settings.appearance.measuresAutomatic'), value: 0 },
  ...[3, 4, 5, 6, 7, 8].map((count) => ({
    label: t('settings.appearance.measuresFixed', { count }),
    value: count,
  })),
])

const layout = new Proxy({} as JianpuLayoutConfig, {
  get(_target, property: string) {
    return props.modelValue[property as keyof JianpuLayoutConfig]
  },
  set(_target, property: string, value: number | boolean | string) {
    emit('update:modelValue', {
      ...props.modelValue,
      [property]: value,
    } as JianpuLayoutConfig)
    return true
  },
})
</script>

<style scoped>
.sv-layout-control {
  display: grid;
  grid-template-columns: minmax(160px, 1fr) 108px;
  align-items: center;
  gap: 16px;
  max-width: 560px;
}

@media (max-width: 720px) {
  .sv-layout-control {
    grid-template-columns: minmax(0, 1fr) 96px;
  }
}
</style>
