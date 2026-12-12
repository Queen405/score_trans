<template>
  <div
    class="sv-stepper"
    :class="{ disabled, invalid }"
  >
    <input
      ref="input"
      type="text"
      role="spinbutton"
      inputmode="decimal"
      autocomplete="off"
      :aria-label="label"
      :aria-invalid="invalid"
      :aria-valuemin="min"
      :aria-valuemax="max"
      :aria-valuenow="modelValue"
      :value="text"
      :disabled="disabled"
      @focus="focus"
      @input="edit"
      @blur="finish"
      @keydown.enter="input?.blur()"
      @keydown.up.prevent="increment(1)"
      @keydown.down.prevent="increment(-1)"
    >
    <span v-if="unit">{{ unit }}</span>
    <button
      type="button"
      :disabled="disabled || modelValue <= min"
      :aria-label="t('settings.view.decrease') + ' · ' + label"
      @click="increment(-1)"
    >
      <NIcon :component="RemoveOutline" />
    </button>
    <button
      type="button"
      :disabled="disabled || modelValue >= max"
      :aria-label="t('settings.view.increase') + ' · ' + label"
      @click="increment(1)"
    >
      <NIcon :component="AddOutline" />
    </button>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { NIcon } from 'naive-ui'
import { AddOutline, RemoveOutline } from '@vicons/ionicons5'
import { useSettingsText } from './useSettingsText'

const props = withDefaults(defineProps<{
  modelValue: number
  min: number
  max?: number
  label: string
  unit?: string
  step?: number
  precision?: number
  disabled?: boolean
}>(), { max: Number.MAX_SAFE_INTEGER, step: 1, precision: 0, unit: '' })
const emit = defineEmits<{ 'update:modelValue': [number]; invalid: [string] }>()
const input = ref<HTMLInputElement>()
const t = useSettingsText()
const editing = ref<string>()
const value = computed(() => Number(editing.value))
const invalid = computed(() => {
  if (editing.value === undefined || props.disabled) return false
  const n = value.value
  return !/^\d+(?:\.\d*)?$/.test(editing.value) || n < props.min || n > props.max ||
    (!props.precision && !Number.isInteger(n))
})
const text = computed(() => editing.value ?? props.modelValue.toLocaleString('en-US', {
  maximumFractionDigits: props.precision,
}))

const issue = computed(() => {
  if (!invalid.value) return ''
  const { min, max } = props
  return max === Number.MAX_SAFE_INTEGER
    ? t('settings.view.minimum', { min })
    : t('settings.view.range', { min, max })
})
watch(issue, text => emit('invalid', text))
watch(() => props.disabled, () => { editing.value = undefined })
watch(() => props.modelValue, () => {
  if (document.activeElement !== input.value) editing.value = undefined
})

function focus() {
  editing.value ??= String(props.modelValue)
  void nextTick(() => input.value?.select())
}
function edit(event: Event) {
  editing.value = (event.target as HTMLInputElement).value.trim().replaceAll(',', '')
  if (!invalid.value) emit('update:modelValue', Number(value.value.toFixed(props.precision)))
}
function finish() {
  if (!invalid.value) editing.value = undefined
}
function increment(direction: number) {
  editing.value = undefined
  const next = Number((props.modelValue + direction * props.step).toFixed(props.precision))
  emit('update:modelValue', Math.max(props.min, Math.min(props.max, next)))
}
</script>

<style scoped>
.sv-stepper {
  display: flex;
  align-items: center;
  gap: 1px;
  border: 1px solid var(--sv-edge);
  border-radius: 4px;
  width: 174px;
  max-width: 100%;
  height: var(--sv-height);
  padding-right: 3px;
  background: var(--bg-base);
  color: var(--text-primary);
  font-size: 13px;
  transition: border-color 90ms ease;
}
.sv-stepper:where(:not(.disabled)):hover { border-color: light-dark(#969fa9, #7e8288); }
.sv-stepper:focus-within { border-color: var(--accent); }
.sv-stepper.invalid { border-color: var(--danger); }
.sv-stepper.disabled { background: var(--sv-soft); color: var(--sv-weak); border-color: var(--sv-line); }
.sv-stepper input {
  width: 0;
  flex: 1;
  min-width: 0;
  padding: 0 5px 0 10px;
  border: 0;
  background: none;
  color: inherit;
  font: inherit;
  font-variant-numeric: tabular-nums;
  outline: none;
}
.sv-stepper span { font-size: 12px; color: var(--text-tertiary); margin-right: 5px; }
.sv-stepper button {
  display: grid;
  place-items: center;
  width: 23px;
  height: 23px;
  color: var(--sv-icon);
  border: 0;
  background: none;
  border-radius: 3px;
  cursor: pointer;
  font-size: 15px;
}
.sv-stepper button:disabled { opacity: .38; cursor: default; }
.sv-stepper button:not(:disabled):hover { color: var(--text-primary); background: var(--sv-hover); }
.sv-stepper button:not(:disabled):active { color: var(--accent); background: var(--accent-light); }
</style>
