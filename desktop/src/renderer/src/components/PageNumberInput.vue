<template>
  <label
    class="page-field"
    :class="{ invalid: hasError, disabled }"
    :title="hint"
  >
    <span
      v-if="prefix"
      aria-hidden="true"
    >{{ prefix }}</span>
    <input
      ref="field"
      type="text"
      inputmode="numeric"
      pattern="[0-9]*"
      autocomplete="off"
      spellcheck="false"
      :value="draft ?? page"
      :disabled="disabled"
      :aria-label="label"
      :aria-keyshortcuts="shortcuts"
      :aria-invalid="hasError"
      @input="onInput"
      @compositionend="onInput"
      @focus="field?.select()"
      @keydown="onFieldKey"
      @blur="reset"
    >
  </label>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { t } from '../i18n'

const props = defineProps<{
  page: number
  max?: number
  label: string
  prefix?: string
  shortcuts?: string
  description?: string
  disabled?: boolean
  invalid?: boolean
}>()
const emit = defineEmits<{
  preview: [page: number | null]
  confirm: [page: number]
  step: [delta: -1 | 1]
}>()
const field = ref<HTMLInputElement>()
const draft = ref<string | null>(null)
const pageNumber = computed(() => {
  if (draft.value === null) return props.page
  return /^\d+$/.test(draft.value) ? Number(draft.value) : 0
})
const hasError = computed(() =>
  props.invalid || pageNumber.value < 1 || (props.max !== undefined && pageNumber.value > props.max),
)
const hint = computed(() => hasError.value
  ? t('components.pageNumber.invalidPage')
  : [t('components.pageNumber.jumpToPage'), props.description].filter(Boolean).join('\n'),
)

function reset(): void {
  if (draft.value === null) return
  draft.value = null
  emit('preview', null)
}

function onInput(event: Event): void {
  if ('isComposing' in event && event.isComposing) return
  draft.value = (event.target as HTMLInputElement).value.normalize('NFKC').trim()
  emit('preview', pageNumber.value)
}

function onFieldKey(event: KeyboardEvent): void {
  // 选词时方向键、回车和 Esc 都交给输入法。
  if (event.isComposing || !['Enter', 'Escape', 'ArrowUp', 'ArrowDown'].includes(event.key)) return
  event.preventDefault()
  event.stopPropagation()
  if (event.key === 'Escape') field.value?.blur()
  else if (event.key === 'Enter') {
    if (hasError.value) return field.value?.select()
    emit('confirm', pageNumber.value)
    field.value?.blur()
  } else {
    emit('step', event.key === 'ArrowUp' ? -1 : 1)
  }
}

function focus(): boolean {
  if (!field.value?.getClientRects().length) return false
  field.value.focus({ preventScroll: true })
  field.value.select()
  return true
}

watch(() => props.page, reset)
defineExpose({ focus })
</script>

<style scoped>
.page-field {
  display: inline-flex;
  box-sizing: border-box;
  align-items: center;
  width: 48px;
  height: 24px;
  min-width: 0;
  padding-inline: 6px;
  font-size: 13px;
  color: var(--text-tertiary);
  border: 1px solid color-mix(in srgb, var(--text-primary) 22%, transparent);
  border-radius: 3px;
  background: var(--bg-base);
  cursor: text;
}

.page-field:hover:not(.disabled) {
  border-color: color-mix(in srgb, var(--text-primary) 42%, transparent);
}

.page-field:focus-within {
  border-color: var(--accent);
}

.page-field.invalid {
  border-color: var(--danger);
}

input {
  width: 100%;
  min-width: 0;
  padding: 0;
  font: inherit;
  font-weight: 550;
  color: var(--text-primary);
  text-align: center;
  border: 0;
  outline: none;
  background: none;
}

.page-field.disabled {
  cursor: default;
  opacity: .5;
}

@container page-nav (max-width: 310px) {
  .page-field {
    width: 43px;
    padding-inline: 4px;
  }
}

@container page-nav (max-width: 40px) {
  .page-field span {
    display: none;
  }

  .page-field {
    padding-inline: 1px;
  }
}
</style>
