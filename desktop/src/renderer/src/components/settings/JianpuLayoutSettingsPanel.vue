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
        <settings-form-row :label="t('settings.appearance.pageSpacing')">
          <n-select
            :value="layout.jianpu_balance_systems === false ? 'precise' : 'balanced'"
            :options="spacingOptions"
            size="small"
            @update:value="layout.jianpu_balance_systems = $event === 'balanced'"
          />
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
    <section class="sv-section">
      <div class="sv-section-heading">
        <h3>{{ t('settings.appearance.layoutVoices') }}</h3>
      </div>
      <div class="sv-form-stack">
        <settings-form-row :label="t('settings.appearance.systemGap')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_system_gap_percent"
              :min="20"
              :max="180"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_system_gap_percent"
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
        <settings-form-row :label="t('settings.appearance.partGap')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_part_gap_percent"
              :min="0"
              :max="200"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_part_gap_percent"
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
        <settings-form-row :label="t('settings.appearance.voiceGap')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_voice_gap_percent"
              :min="50"
              :max="200"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_voice_gap_percent"
              :min="50"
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
    <div class="sv-section-divider" />
    <section class="sv-section">
      <div class="sv-section-heading">
        <h3>{{ t('settings.appearance.layoutLyrics') }}</h3>
      </div>
      <div class="sv-form-stack">
        <settings-form-row :label="t('settings.appearance.lyricLineGap')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_lyric_line_gap_percent"
              :min="50"
              :max="200"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_lyric_line_gap_percent"
              :min="50"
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
        <settings-form-row :label="t('settings.appearance.lyricNoteGap')">
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_lyric_note_gap_percent"
              :min="50"
              :max="200"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_lyric_note_gap_percent"
              :min="50"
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
    <div class="sv-section-divider" />
    <section class="sv-section">
      <div class="sv-section-heading">
        <h3>{{ t('settings.appearance.layoutRhythm') }}</h3>
      </div>
      <div class="sv-form-stack">
        <settings-form-row
          :label="t('settings.appearance.shortNoteGap')"
        >
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_short_note_gap_percent"
              :min="20"
              :max="180"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_short_note_gap_percent"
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
        >
          <div class="sv-layout-control">
            <n-slider
              v-model:value="layout.jianpu_beat_gap_percent"
              :min="0"
              :max="200"
              :step="1"
            />
            <n-input-number
              v-model:value="layout.jianpu_beat_gap_percent"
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
        <settings-form-row :label="t('settings.appearance.breakBeamsAtBeat')">
          <n-switch v-model:value="layout.jianpu_break_beams_at_beat" />
        </settings-form-row>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { NInputNumber, NRadioButton, NRadioGroup, NSelect, NSlider, NSwitch } from 'naive-ui'
import { computed } from 'vue'
import { t } from '../../i18n'
import type { JianpuLayoutConfig } from '../../utils/jianpuLayout'
import SettingsFormRow from './SettingsFormRow.vue'

const props = withDefaults(defineProps<{
  modelValue: JianpuLayoutConfig
  compact?: boolean
}>(), {
  compact: false,
})
const emit = defineEmits<{
  'update:modelValue': [value: JianpuLayoutConfig]
}>()

// Keep the existing concise form template while routing every edit through a
// replacement object; neither global settings nor a batch draft is mutated in place.
const spacingOptions = computed(() => [
  { value: 'balanced', label: t('settings.appearance.balancedSpacing') },
  { value: 'precise', label: t('settings.appearance.preciseSpacing') },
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
  set(_target, property: string, value: number | boolean) {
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
