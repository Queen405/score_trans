<template>
  <PathSettingControl
    v-if="field === 'audiverisPath' || field === 'javaHome'"
    v-model="draft[field]"
    :label="label"
    :audiveris="field === 'audiverisPath'"
    :placeholder="t(field === 'audiverisPath' ? 'settings.tools.audiverisPlaceholder' : 'settings.tools.javaHomePlaceholder')"
  />
  <SettingsChoice
    v-else-if="field === 'audiverisMaxHeap'"
    v-model="draft.audiverisMaxHeap"
    :options="heapOptions"
    :label="label"
  />
  <SettingsChoice
    v-else-if="field === 'omrMaxParallelPages'"
    v-model="draft.omrMaxParallelPages"
    :options="parallelOptions"
    :label="label"
  />
  <SettingsNumber
    v-else-if="field === 'copistaConfidence'"
    v-model="draft.copistaConfidence"
    :label="label"
    :min="1"
    :max="50"
    :step="1"
    unit="%"
    @invalid="$emit('invalid', $event)"
  />
  <template v-else-if="field === 'copistaCandidates'">
    <NSwitch
      v-model:value="draft.copistaCandidates"
      :aria-label="label"
      size="small"
    />
    <SettingsNumber
      v-if="draft.copistaCandidates"
      v-model="draft.copistaCandidateFloor"
      :label="t('settings.tools.copistaCandidateFloor')"
      :min="0.1"
      :max="draft.copistaConfidence - 0.1"
      :step="0.1"
      :precision="1"
      unit="%"
      @invalid="$emit('invalid', $event)"
    />
  </template>
  <NSwitch
    v-else-if="field === 'copistaAttention'"
    v-model:value="draft[field]"
    :aria-label="label"
    size="small"
  />
  <NSwitch
    v-else-if="field === 'audiverisScanExtraCandidates' || field === 'audiverisAutoUpscale'"
    v-model:value="draft[field]"
    :aria-label="label"
    size="small"
  />
  <template v-else-if="numeric">
    <NCheckbox
      v-if="numeric.auto"
      v-model:checked="automatic"
      class="sv-auto"
    >
      {{ t('settings.tools.automatic') }}
    </NCheckbox>
    <SettingsNumber
      v-model="numberValue"
      :label="label"
      :class="{ pixels: field === 'audiverisMaxPixelCount' }"
      :min="numeric.min"
      :max="numeric.max"
      :step="numeric.step"
      :disabled="automatic || (field === 'audiverisMinImageEdge' && !draft.audiverisAutoUpscale)"
      :unit="numeric.unit"
      @invalid="$emit('invalid', $event)"
    />
  </template>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { NCheckbox, NSwitch } from 'naive-ui'
import { useSettingsStore } from '../../stores/settings'
import type { SettingId } from './settingsCatalog'
import { useSettingsText } from './useSettingsText'
import PathSettingControl from './PathSettingControl.vue'
import SettingsChoice from './SettingsChoice.vue'
import SettingsNumber from './SettingsNumber.vue'

const props = defineProps<{ field: SettingId; label: string }>()
defineEmits<{ invalid: [string] }>()
const t = useSettingsText()
const { draft } = useSettingsStore()
const heapOptions = [1, 2, 3, 4].map(n => ({ label: n + ' GB', value: n + 'g' }))
const parallelOptions = [1, 2, 3, 4].map(value => ({ label: String(value), value }))

const numeric = computed(() => {
  switch (props.field) {
    case 'audiverisMaxPixelCount': return { min: 0, step: 1_000_000, unit: t('settings.tools.pixels') }
    case 'audiverisStepTimeoutSeconds': return { min: 1, max: 2147483647, step: 30, unit: t('settings.tools.seconds') }
    case 'pdfUploadDpi': return { min: 72, max: 600, auto: true, unit: 'DPI' }
    case 'audiverisBinarizationThreshold': return { min: 1, max: 254, auto: true }
    case 'audiverisMinImageEdge': return { min: 0, max: 10000, step: 100, unit: 'px' }
    default: return null
  }
})
const manual = ref(props.field === 'pdfUploadDpi' ? 300 : 210)
const autoField = computed(() => props.field === 'pdfUploadDpi' || props.field === 'audiverisBinarizationThreshold'
  ? props.field : null)
watch(() => autoField.value && draft[autoField.value], value => {
  if (value && value > 0) manual.value = value
}, { immediate: true })
const automatic = computed({
  get: () => !!autoField.value && draft[autoField.value] === 0,
  set(enabled: boolean) {
    if (autoField.value) draft[autoField.value] = enabled ? 0 : manual.value
  },
})
const numberValue = computed({
  get: () => {
    if (autoField.value) return draft[autoField.value] || manual.value
    if (props.field === 'audiverisMaxPixelCount') return Number(draft.audiverisMaxPixelCount) || 0
    return props.field === 'audiverisMinImageEdge' ? draft.audiverisMinImageEdge : draft.audiverisStepTimeoutSeconds
  },
  set(n: number) {
    if (props.field === 'audiverisMaxPixelCount') draft.audiverisMaxPixelCount = String(n)
    else if (props.field === 'audiverisStepTimeoutSeconds' || props.field === 'audiverisMinImageEdge') draft[props.field] = n
    else if (autoField.value && !automatic.value) draft[autoField.value] = n
  },
})
</script>

<style scoped>
.sv-auto { min-width: 65px; }
.pixels { width: 213px; }
</style>
