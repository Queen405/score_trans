<template>
  <div
    role="radiogroup"
    :class="tiles ? 'sv-theme-tiles' : 'sv-choice'"
    :aria-label="label"
  >
    <button
      v-for="(option, index) in options"
      :key="String(option.value)"
      type="button"
      role="radio"
      :disabled="disabled"
      :aria-checked="option.value === modelValue"
      :tabindex="option.value === modelValue ? 0 : -1"
      @click="emit('update:modelValue', option.value)"
      @keydown="onKey($event, index)"
    >
      <span
        v-if="tiles"
        class="sv-theme-sample"
        :class="'sample-' + option.value"
        aria-hidden="true"
      >
        <span class="sample-title" />
        <span class="sample-rail"><i /><i /><i /></span>
        <span class="sample-tree"><i /><i /><i /></span>
        <span class="sample-editor"><i /><i /><i /><i /></span>
      </span>
      {{ option.label }}
    </button>
  </div>
</template>

<script setup lang="ts" generic="T extends string | number | boolean">
const props = defineProps<{
  label: string
  modelValue: T
  options: readonly { label: string; value: T }[]
  disabled?: boolean
  tiles?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [value: T] }>()

function onKey(event: KeyboardEvent, index: number) {
  const count = props.options.length
  let next: number
  switch (event.key) {
    case 'ArrowLeft':
    case 'ArrowUp': next = (index + count - 1) % count; break
    case 'ArrowRight':
    case 'ArrowDown': next = (index + 1) % count; break
    case 'Home': next = 0; break
    case 'End': next = count - 1; break
    default: return
  }
  event.preventDefault()
  const group = (event.currentTarget as HTMLElement).parentElement
  group?.querySelectorAll('button')[next]?.focus()
  emit('update:modelValue', props.options[next].value)
}
</script>

<style scoped>
.sv-choice {
  display: flex;
  width: min(100%, 388px);
  min-height: var(--sv-height);
  overflow: hidden;
  border: 1px solid var(--sv-edge);
  border-radius: 4px;
  background: var(--bg-base);
}
.sv-choice button,
.sv-theme-tiles button {
  flex: 1 1 0;
  min-width: 0;
  border: 0;
  color: var(--text-secondary);
  background: transparent;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
}
.sv-choice button {
  padding: 4px 9px;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
}
.sv-choice button + button { border-left: 1px solid var(--sv-line); }
.sv-choice button:enabled[aria-checked=false]:hover {
  color: var(--text-primary);
  background: light-dark(#f0f1f3, #303135);
}
.sv-choice button:enabled[aria-checked=false]:active { background: light-dark(#e2e5e9, #414349); }
.sv-choice button[aria-checked=true] {
  color: light-dark(#075caa, #a5d5ff);
  background: light-dark(#e6f0fb, #233d54);
  cursor: default;
}
.sv-choice button:disabled { opacity: 0.5; cursor: not-allowed; }
.sv-choice button:focus-visible { outline: 1px solid var(--accent); outline-offset: -2px; }
.sv-theme-tiles {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  width: min(100%, 470px);
  padding: 11px 0;
}
.sv-theme-tiles button[aria-checked=true] { color: var(--accent); }
.sv-theme-sample {
  display: grid;
  grid-template-columns: 12% 24% 1fr;
  grid-template-rows: 13% 1fr;
  margin-bottom: 7px;
  aspect-ratio: 1.65;
  border-radius: 4px;
  border: 1px solid var(--sv-edge);
  overflow: hidden;
  --bar: #1e2228;
  --tree: #e9ebef;
  --dash: #bec5cd;
  background: white;
}
.sv-theme-sample.sample-system { background: linear-gradient(115deg, #fff 43%, #2b2d33 43%); }
.sv-theme-sample.sample-dark {
  --bar: #151619;
  --tree: #242629;
  --dash: #747982;
  background: #303236;
}
.sv-theme-tiles button:hover .sv-theme-sample { border-color: var(--text-tertiary); }
.sv-theme-tiles [aria-checked=true] .sv-theme-sample {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}
.sample-title { grid-column: 1 / -1; background: var(--bar); }
.sample-rail, .sample-tree, .sample-editor { display: flex; flex-direction: column; gap: 11%; }
.sample-rail { background: var(--bar); align-items: center; padding-top: 40%; }
.sample-tree { background: var(--tree); padding: 20% 12%; }
.sample-editor { padding: 10%; }
.sv-theme-sample i { height: 5%; width: 76%; background: var(--dash); border-radius: 2px; }
.sv-theme-sample i:nth-child(even) { width: 51%; }
.sample-rail i { height: auto; width: 40%; aspect-ratio: 1; }
.sample-tree i:first-child, .sample-editor i:nth-child(2) { background: #4286c4; }
@media (forced-colors: active) {
  .sv-choice button[aria-checked=true] { outline: 2px solid Highlight; outline-offset: -2px; }
}
</style>
