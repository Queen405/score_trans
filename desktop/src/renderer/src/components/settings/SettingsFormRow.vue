<template>
  <div
    class="sv-form-row"
    :class="{ 'is-modified': modified, 'is-invalid': invalid }"
  >
    <div class="sv-form-label">
      <SyntaxHighlightText
        :text="label"
        :query="query"
      />
      <slot name="description" />
    </div>
    <div class="sv-form-control">
      <slot />
    </div>
    <button
      v-if="modified || invalid"
      type="button"
      class="sv-icon-button sv-undo"
      :aria-label="undoLabel + ' · ' + label"
      :title="undoLabel"
      @click="$emit('reset')"
    >
      <NIcon
        :component="ArrowUndoOutline"
        :size="16"
      />
    </button>
    <p
      v-if="invalid"
      class="sv-issue"
      role="alert"
    >
      {{ invalid }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { NIcon } from 'naive-ui'
import { ArrowUndoOutline } from '@vicons/ionicons5'
import SyntaxHighlightText from '../SyntaxHighlightText.vue'

withDefaults(defineProps<{
  label: string
  query?: string
  modified?: boolean
  invalid?: string
  undoLabel?: string
}>(), { query: '', invalid: '', undoLabel: '' })

defineEmits<{ reset: [] }>()
</script>

<style scoped>
.sv-form-row { display: grid; min-width: 0; align-items: center; }
.sv-form-label { color: var(--text-secondary); font-size: 13px; font-weight: 500; line-height: 1.45; }
.sv-form-control { min-width: 0; }
</style>
