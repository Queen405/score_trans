<template>
  <div class="sv-panel">
    <template
      v-for="(group, index) in layoutSections"
      :key="group.title"
    >
      <div
        v-if="index"
        class="sv-section-divider"
      />
      <section class="sv-section">
        <div class="sv-section-heading">
          <h3>{{ t('settings.' + group.title) }}</h3>
        </div>
        <div class="sv-form-stack">
          <SettingsFormRow
            v-for="field in group.fields"
            v-show="field.id !== 'jianpu_page_fill_percent' || modelValue.jianpu_balance_systems"
            :key="field.id"
            :label="t('settings.' + field.label)"
          >
            <LayoutSettingControl
              :field="field.id"
              :label="t('settings.' + field.label)"
              :model-value="modelValue"
              :disabled="disabledRhythmGaps?.some(gap => gap === field.id)"
              compact
              @update:model-value="$emit('update:modelValue', $event)"
            />
          </SettingsFormRow>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { t } from '../../i18n'
import type { JianpuLayoutConfig } from '../../utils/jianpuLayout'
import type { RhythmGapSetting } from '../../utils/layoutPreview'
import { layoutSections } from './settingsCatalog'
import LayoutSettingControl from './LayoutSettingControl.vue'
import SettingsFormRow from './SettingsFormRow.vue'

defineProps<{
  modelValue: JianpuLayoutConfig
  disabledRhythmGaps?: readonly RhythmGapSetting[]
}>()
defineEmits<{ 'update:modelValue': [value: JianpuLayoutConfig] }>()
</script>

<style scoped>
.sv-section-heading h3 { font-size: 16px; font-weight: 650; line-height: 1.4; }
.sv-form-stack { display: flex; flex-direction: column; }
.sv-section-divider { height: 1px; background: var(--border); }
</style>
