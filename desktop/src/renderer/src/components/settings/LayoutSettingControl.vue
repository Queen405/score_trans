<template>
  <NSelect
    v-if="field === 'jianpu_measures_per_system'"
    :value="modelValue.jianpu_measures_per_system"
    :options="measureOptions"
    :aria-label="label"
    size="small"
    @update:value="update"
  />
  <template v-else-if="field === 'jianpu_balance_systems'">
    <NSelect
      v-if="compact"
      :value="modelValue.jianpu_balance_systems ? 'balanced' : 'precise'"
      :options="spacingOptions"
      :aria-label="label"
      size="small"
      @update:value="update($event === 'balanced')"
    />
    <SettingsChoice
      v-else
      :model-value="modelValue.jianpu_balance_systems ? 'balanced' : 'precise'"
      :label="label"
      :options="spacingOptions"
      @update:model-value="update($event === 'balanced')"
    />
  </template>
  <NSelect
    v-else-if="field === 'jianpu_note_font'"
    :value="modelValue.jianpu_note_font"
    :options="fontOptions"
    :aria-label="label"
    size="small"
    @update:value="update"
  />
  <NSwitch
    v-else-if="field === 'jianpu_break_beams_at_beat'"
    :value="modelValue.jianpu_break_beams_at_beat"
    :aria-label="label"
    :size="compact ? 'medium' : 'small'"
    @update:value="update"
  />
  <div
    v-else-if="number"
    class="sv-layout-control"
    :title="field === 'jianpu_content_scale_percent' ? t('settings.appearance.scaleHint') : undefined"
  >
    <NSlider
      :value="number.value"
      :min="number.min"
      :max="number.max"
      :step="number.step"
      :aria-label="label"
      :disabled="disabled"
      :format-tooltip="format"
      @update:value="update"
    />
    <NInputNumber
      v-if="compact"
      :value="display.value"
      :min="display.min"
      :max="display.max"
      :step="display.step"
      :precision="number.precision"
      :disabled="disabled"
      :aria-label="label"
      size="small"
      @update:value="setDisplay"
    >
      <template
        v-if="number.unit"
        #suffix
      >
        {{ number.unit }}
      </template>
    </NInputNumber>
    <SettingsNumber
      v-else
      :model-value="display.value"
      :min="display.min"
      :max="display.max"
      :step="display.step"
      :precision="number.precision"
      :unit="number.unit"
      :label="label"
      @update:model-value="setDisplay"
      @invalid="emit('invalid', $event)"
    />
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { NInputNumber, NSelect, NSlider, NSwitch } from 'naive-ui'
import { t as translate } from '../../i18n'
import {
  jianpuDistanceFields,
  jianpuGapPixels,
  jianpuLayoutDistance,
  jianpuPercentFromDistance,
  maxGapPixels,
  minJianpuNoteWeight,
  maxJianpuNoteWeight,
  type JianpuDistanceField,
  type JianpuLayoutConfig,
} from '../../utils/jianpuLayout'
import { isPixelGap, type LayoutField } from './settingsCatalog'
import SettingsChoice from './SettingsChoice.vue'
import SettingsNumber from './SettingsNumber.vue'
import { useSettingsText } from './useSettingsText'

const props = defineProps<{
  field: LayoutField
  modelValue: JianpuLayoutConfig
  label: string
  compact?: boolean
  disabled?: boolean
}>()
const emit = defineEmits<{
  'update:modelValue': [value: JianpuLayoutConfig]
  invalid: [string]
}>()

const t = props.compact ? translate : useSettingsText()
const measureOptions = computed(() => [
  { label: t('settings.appearance.measuresAutomatic'), value: 0 },
  ...[3, 4, 5, 6, 7, 8].map(count => ({ label: t('settings.appearance.measuresFixed', { count }), value: count })),
])
const spacingOptions = computed(() => [
  { value: 'balanced', label: t('settings.appearance.balancedSpacing') },
  { value: 'precise', label: t('settings.appearance.preciseSpacing') },
])
const fontOptions = [
  { label: 'Arial', value: 'arial' },
  { label: 'Arimo', value: 'arimo' },
  { label: 'Noto Serif SC', value: 'noto-serif' },
]

const percent = computed(() => Object.hasOwn(jianpuDistanceFields, props.field)
  ? props.field as JianpuDistanceField : null)

const number = computed(() => {
  const { field, modelValue: config } = props
  if (field === 'jianpu_page_fill_percent') {
    return { min: 50, max: 100, step: 1, precision: 0, unit: '%', value: config[field] }
  }
  if (field === 'jianpu_content_scale_percent') {
    return { min: 25, max: 150, step: 1, precision: 0, unit: '%', value: config[field] }
  }
  if (percent.value) {
    return { ...jianpuDistanceFields[percent.value], step: 1, precision: 2, value: config[percent.value] }
  }
  if (isPixelGap(field)) {
    return { min: 0, max: maxGapPixels, step: 1, precision: 2, unit: 'px', value: jianpuGapPixels(config, field) }
  }
  if (field === 'jianpu_note_weight') {
    return { min: minJianpuNoteWeight, max: maxJianpuNoteWeight, step: 1, precision: 0, unit: '', value: config[field] }
  }
  if (field.endsWith('_mm')) {
    const max = field.startsWith('jianpu_margin_') ? 50 : 30
    return { min: 0, max, step: 0.5, precision: 2, unit: 'mm', value: Number(config[field]) }
  }
  return null
})
const display = computed(() => percent.value ? jianpuLayoutDistance(props.modelValue, percent.value) : number.value!)

function format(n: number) {
  const value = percent.value ? jianpuLayoutDistance(props.modelValue, percent.value, n).value : n
  return [value, number.value?.unit].filter(part => part !== '').join(' ')
}

function setDisplay(value: number | null) {
  if (value !== null) update(percent.value ? jianpuPercentFromDistance(props.modelValue, percent.value, value) : value)
}

function update(value: string | number | boolean) {
  const { field, modelValue } = props
  const current = isPixelGap(field) ? jianpuGapPixels(modelValue, field) : modelValue[field]
  if (value !== current) emit('update:modelValue', { ...modelValue, [field]: value })
}
</script>

<style scoped>
.sv-layout-control {
  display: grid;
  grid-template-columns: minmax(0, 1fr) min(128px, 70%);
  align-items: center;
  gap: 16px;
  max-width: 560px;
}
</style>
