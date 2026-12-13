<!-- AGPL-3.0-or-later · Queen405 · See ADDITIONAL_TERMS.md in the repository root (§7b–c). -->
<template>
  <div class="sv-footnote">
    <span>Score Trans {{ version ? 'v' + version : '' }} · AGPL-3.0-or-later · </span>
    <button
      type="button"
      class="sv-footnote-link"
      aria-haspopup="dialog"
      @click="dialog?.showModal()"
    >
      {{ t('settings.view.licenseAbout') }}
    </button>
    <dialog
      ref="dialog"
      aria-labelledby="license-heading"
      @click.self="dialog?.close()"
    >
      <div class="license-body">
        <header>
          <h2 id="license-heading">
            Score Trans {{ version ? 'v' + version : '' }}
          </h2>
          <button
            type="button"
            class="sv-action"
            @click="dialog?.close()"
          >
            {{ t('common.action.close') }}
          </button>
        </header>
        <p>Copyright © 2026 Queen405 · AGPL-3.0-or-later</p>
        <p>{{ t('settings.view.licenseSummary') }}</p>
        <button
          type="button"
          class="sv-action"
          @click="openSource"
        >
          {{ t('settings.view.licenseSource') }} ↗
        </button>
        <details
          v-for="item in documents"
          :key="item.label"
        >
          <summary>{{ t(item.label) }}</summary>
          <pre tabindex="0">{{ item.text }}</pre>
        </details>
      </div>
    </dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useSettingsText } from './useSettingsText'
import license from '../../../../../../LICENSE?raw'
import notice from '../../../../../../NOTICE?raw'
import terms from '../../../../../../ADDITIONAL_TERMS.md?raw'
import thirdParty from '../../../../../../THIRD_PARTY_NOTICES.md?raw'

const props = defineProps<{ active: boolean }>()
const t = useSettingsText()
const version = ref('')
const dialog = ref<InstanceType<typeof window.HTMLDialogElement>>()
const documents = [
  { label: 'settings.view.licenseAttribution', text: notice + '\n' + terms },
  { label: 'settings.view.licenseText', text: license },
  { label: 'settings.view.licenseThirdParty', text: thirdParty },
]

function openSource(): void {
  const repo = 'https://github.com/Queen405/score_trans'
  void window.api.openExternal(version.value ? repo + '/tree/v' + encodeURIComponent(version.value) : repo)
}

onMounted(async () => { version.value = await window.api.getVersion() })
watch(() => props.active, active => { if (!active) dialog.value?.close() })
</script>

<style scoped>
dialog {
  margin: auto;
  width: min(640px, 90vw);
  max-height: 82vh;
  color: var(--text-primary);
  background: var(--bg-base);
  border: 1px solid var(--sv-line);
  border-radius: 10px;
  white-space: normal;
  font-size: 14px;
}
dialog::backdrop { background: #0006; }
.license-body { padding: 22px; }
header { display: flex; align-items: center; justify-content: space-between; }
h2 { font-size: 19px; }
p { margin: 12px 0; line-height: 1.7; }
details { margin-top: 14px; border-top: 1px solid var(--sv-line); }
summary { cursor: pointer; padding-top: 12px; color: var(--accent); }
pre { margin-top: 12px; padding: 12px; max-height: 32vh; overflow: auto; white-space: pre-wrap;
  overflow-wrap: anywhere; background: var(--sv-soft); font: 13px/1.55 monospace; user-select: text; }
</style>
