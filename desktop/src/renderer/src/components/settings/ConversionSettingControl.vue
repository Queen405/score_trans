<template>
  <div
    v-if="field === 'targetKey'"
    class="sv-key-pickers"
  >
    <NCheckbox
      v-model:checked="autoKey"
      :title="t('settings.conversion.autoKeyHint')"
    >
      {{ t('settings.conversion.autoKey') }}
    </NCheckbox>
    <NSelect
      v-model:value="accidental"
      :options="accidentalOptions"
      :disabled="autoKey"
      :aria-label="t('settings.conversion.accidentalMode')"
      size="small"
    />
    <NSelect
      v-model:value="baseKey"
      :options="baseKeyOptions"
      :disabled="autoKey"
      :aria-label="label"
      size="small"
    />
  </div>
  <SettingsChoice
    v-else-if="field === 'accidentalMode'"
    v-model="settings.draft.accidentalMode"
    :options="accidentalModeOptions"
    :label="label"
  />
  <SettingsChoice
    v-else-if="field === 'measureNumberMode'"
    v-model="settings.draft.measureNumberMode"
    :options="measureNumberModeOptions"
    :label="label"
  />
  <SettingsChoice
    v-else-if="field === 'polyphonyMode'"
    v-model="settings.draft.polyphonyMode"
    :options="polyphonyModeOptions"
    :label="label"
  />
  <div
    v-else-if="field === 'aiReviewThinking'"
    class="sv-review-thinking"
  >
    <NSwitch
      v-model:value="settings.draft.aiReviewThinking"
      :disabled="!settings.draft.aiReviewEnabled"
      :aria-label="label"
      size="small"
    />
    <SettingsChoice
      v-model="settings.draft.aiReviewEffort"
      :disabled="!settings.draft.aiReviewEnabled || !settings.draft.aiReviewThinking"
      :label="t('settings.conversion.reviewEffort')"
      :options="reviewEfforts"
    />
  </div>
  <SettingsChoice
    v-else-if="field === 'aiReviewConcurrency'"
    v-model="settings.draft.aiReviewConcurrency"
    :disabled="!settings.draft.aiReviewEnabled"
    :label="label"
    :options="reviewLimits"
  />
  <NSwitch
    v-else-if="field === 'aiReviewEnabled' || field === 'enableOmrOcr' || field === 'jianpuSyntaxHighlight' || field === 'jianpuMeasureDurationCheck' || field === 'jianpuAutoTranspose'"
    v-model:value="settings.draft[field]"
    :aria-label="label"
    size="small"
  />
  <PathSettingControl
    v-else-if="field === 'outputDir'"
    v-model="settings.draft.outputDir"
    :label="label"
    :placeholder="t('settings.conversion.defaultExportPlaceholder')"
    directory-field="outputDir"
    allow-open
  />
</template>

<script setup lang="ts">
import { NCheckbox, NSelect, NSwitch } from 'naive-ui'
import { computed, ref, watch } from 'vue'
import { useSettingsStore } from '../../stores/settings'
import type { AccidentalMode, MeasureNumberMode, PolyphonyMode, TargetKey } from '../../models/types'
import PathSettingControl from './PathSettingControl.vue'
import SettingsChoice from './SettingsChoice.vue'
import type { SettingId } from './settingsCatalog'
import { useSettingsText } from './useSettingsText'

defineProps<{ field: SettingId; label: string }>()
const t = useSettingsText()
const settings = useSettingsStore()
const reviewEfforts = (['low', 'high', 'max'] as const).map(value => ({ value, label: value }))
const reviewLimits = [1, 2, 3, 4].map(value => ({ value, label: String(value) }))

type KeyAccidental = 'sharp' | 'flat' | 'natural'
type KeyBase = 'C' | 'D' | 'E' | 'F' | 'G' | 'A' | 'B'

const allBases: KeyBase[] = ['C', 'D', 'E', 'F', 'G', 'A', 'B']

const lastSpecificKey = ref<TargetKey>('C')

watch(
  () => settings.draft.targetKey,
  (key) => {
    if (key !== 'auto') lastSpecificKey.value = key
  },
  { immediate: true },
)

const autoKey = computed<boolean>({
  get: () => settings.draft.targetKey === 'auto',
  set: (value: boolean) => {
    settings.draft.targetKey = value ? 'auto' : lastSpecificKey.value
  },
})

const baseLabels: Record<KeyBase, string> = {
  C: 'C',
  D: 'D',
  E: 'E',
  F: 'F',
  G: 'G',
  A: 'A',
  B: 'B',
}

function splitTargetKey(key: TargetKey): { accidental: KeyAccidental; base: KeyBase } {
  if (key === 'auto') return { accidental: 'natural', base: 'C' }
  if (key.endsWith('#')) {
    return { accidental: 'sharp', base: key.slice(0, 1) as KeyBase }
  }
  if (key.endsWith('b')) {
    return { accidental: 'flat', base: key.slice(0, 1) as KeyBase }
  }
  return { accidental: 'natural', base: key as KeyBase }
}

function allowedBases(accidental: KeyAccidental): KeyBase[] {
  if (accidental === 'sharp') {
    return allBases.filter((b) => b === 'C' || b === 'F')
  }
  if (accidental === 'flat') {
    return allBases.filter((b) => b !== 'F')
  }
  return allBases
}

function buildTargetKey(accidental: KeyAccidental, base: KeyBase): TargetKey {
  if (accidental === 'sharp') return `${base}#` as TargetKey
  if (accidental === 'flat') return `${base}b` as TargetKey
  return base as TargetKey
}

const accidental = computed<KeyAccidental>({
  get: () => splitTargetKey(settings.draft.targetKey).accidental,
  set: (value) => {
    const currentBase = splitTargetKey(settings.draft.targetKey).base
    const bases = allowedBases(value)
    const base = bases.includes(currentBase) ? currentBase : bases[0]
    settings.draft.targetKey = buildTargetKey(value, base)
  },
})

const baseKey = computed<KeyBase>({
  get: () => splitTargetKey(settings.draft.targetKey).base,
  set: (value) => {
    settings.draft.targetKey = buildTargetKey(accidental.value, value)
  },
})

const accidentalOptions = computed(() => [
  { label: t('settings.conversion.optionNone'), value: 'natural' as KeyAccidental },
  { label: t('settings.conversion.optionSharp'), value: 'sharp' as KeyAccidental },
  { label: t('settings.conversion.optionFlat'), value: 'flat' as KeyAccidental },
])

const baseKeyOptions = computed(() =>
  allowedBases(accidental.value).map((b) => ({ label: baseLabels[b], value: b })),
)

const accidentalModeOptions = computed<{ label: string; value: AccidentalMode }[]>(() => [
  { label: t('settings.conversion.optionAuto'), value: 'auto' },
  { label: t('settings.conversion.optionSharp'), value: 'sharp' },
  { label: t('settings.conversion.optionFlat'), value: 'flat' },
])

const polyphonyModeOptions = computed<{ label: string; value: PolyphonyMode }[]>(() => [
  { label: t('settings.conversion.optionAuto'), value: 'auto' },
  { label: t('settings.conversion.polyphonyPreserve'), value: 'preserve' },
  { label: t('settings.conversion.polyphonyFlatten'), value: 'flatten' },
])

const measureNumberModeOptions = computed<{ label: string; value: MeasureNumberMode }[]>(() => [
  { label: t('settings.conversion.measureAll'), value: 'all' },
  { label: t('settings.conversion.measureRowStart'), value: 'row_start' },
  { label: t('settings.conversion.measureHide'), value: 'none' },
])

</script>

<style scoped>
.sv-review-thinking {
  justify-items: start;
  display: grid;
  grid-template-columns: 1fr minmax(0, 3fr);
  align-items: center;
  column-gap: 12px;
  width: min(100%, 388px);
}

.sv-key-pickers {
  display: grid;
  align-items: center;
  gap: 12px;
  grid-template-columns: auto minmax(80px, 1fr) minmax(64px, 1fr);
  width: min(100%, 354px);
}
</style>
