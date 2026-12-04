<template>
  <div class="sv-panel">
    <section class="sv-section">
      <div class="sv-section-heading">
        <div>
          <h3>{{ t('settings.about.title') }}</h3>
          <p>{{ t('settings.about.subtitle') }}</p>
        </div>
      </div>

      <div class="sv-form-stack">
        <settings-form-row :label="t('settings.about.version')">
          <span class="sv-readonly-value">{{ version ? `v${version}` : '—' }}</span>
        </settings-form-row>
        <settings-form-row :label="t('settings.about.copyright')">
          <span class="sv-readonly-value">© 2026 Queen405</span>
        </settings-form-row>
      </div>
    </section>

    <div class="sv-section-divider" />

    <section class="sv-section">
      <div class="sv-section-heading">
        <div>
          <h3>{{ t('settings.about.licenseTitle') }}</h3>
          <p>{{ t('settings.about.licenseSummary') }}</p>
        </div>
      </div>

      <ul class="about-license-list">
        <li>
          <span>{{ t('settings.about.desktopLicense') }}</span>
          <span class="about-badge about-badge-mit">{{ t('settings.about.mit') }}</span>
        </li>
        <li>
          <span>{{ t('settings.about.backendLicense') }}</span>
          <span class="about-badge">{{ t('settings.about.agpl') }}</span>
        </li>
        <li>
          <span>{{ t('settings.about.audiverisLicense') }}</span>
          <span class="about-badge">{{ t('settings.about.agpl') }}</span>
        </li>
      </ul>
    </section>

    <div class="sv-section-divider" />

    <section class="sv-section">
      <div class="sv-section-heading">
        <div>
          <h3>{{ t('settings.about.sourceTitle') }}</h3>
          <p>{{ t('settings.about.sourceSummary') }}</p>
        </div>
      </div>

      <div class="about-link-list">
        <button
          v-for="link in links"
          :key="link.url"
          type="button"
          class="about-link"
          @click="openLink(link.url)"
        >
          <span class="about-link-label">{{ link.label }}</span>
          <span class="about-link-url">{{ link.display }}</span>
        </button>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useMessage } from 'naive-ui'
import { t } from '../../i18n'
import SettingsFormRow from './SettingsFormRow.vue'

const REPO = 'https://github.com/Queen405/score_trans'
const version = ref('')
const message = useMessage()

const links = computed(() => {
  const tag = version.value ? `v${version.value}` : ''
  return [
    {
      label: t('settings.about.sourceRepo'),
      display: 'github.com/Queen405/score_trans',
      url: REPO,
    },
    {
      label: t('settings.about.sourceTag'),
      display: tag || 'releases',
      url: tag ? `${REPO}/tree/${tag}` : `${REPO}/releases`,
    },
    {
      label: t('settings.about.licensingDoc'),
      display: 'docs/licensing.md',
      url: `${REPO}/blob/main/docs/licensing.md`,
    },
    {
      label: t('settings.about.noticesDoc'),
      display: 'THIRD_PARTY_NOTICES.md',
      url: `${REPO}/blob/main/THIRD_PARTY_NOTICES.md`,
    },
    {
      label: t('settings.about.modificationsDoc'),
      display: 'third_party/audiveris/MODIFICATIONS.md',
      url: `${REPO}/blob/main/third_party/audiveris/MODIFICATIONS.md`,
    },
    {
      label: t('settings.about.audiverisUpstream'),
      display: 'github.com/Audiveris/audiveris',
      url: 'https://github.com/Audiveris/audiveris',
    },
  ]
})

onMounted(async () => {
  try {
    version.value = await window.api.getVersion()
  } catch {
    version.value = ''
  }
})

function openLink(url: string): void {
  void window.api.openExternal(url).catch((error: unknown) => {
    const text = error instanceof Error ? error.message : String(error)
    message.error(t('settings.about.openFailed', { text }))
  })
}
</script>

<style scoped>
.about-license-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.about-license-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 34px;
  padding: 0 12px;
  color: var(--text-secondary);
  font-size: 13px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: 8px;
}

.about-badge {
  flex-shrink: 0;
  padding: 2px 8px;
  color: var(--text-secondary);
  font-family: 'Cascadia Code', 'SFMono-Regular', Consolas, monospace;
  font-size: 11px;
  line-height: 1.6;
  border: 1px solid var(--border);
  border-radius: 999px;
}

.about-badge-mit {
  color: var(--success);
  border-color: color-mix(in srgb, var(--success) 45%, transparent);
}

.about-link-list {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.about-link {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 24px;
  width: 100%;
  padding: 10px 12px;
  color: var(--text-primary);
  font: inherit;
  font-size: 13px;
  text-align: left;
  background: transparent;
  border: 0;
  border-radius: 8px;
  cursor: pointer;
}

.about-link:hover {
  background: var(--bg-elevated);
}

.about-link:focus-visible {
  outline: 2px solid var(--sv-accent, #5f739f);
  outline-offset: 1px;
}

.about-link-label {
  font-weight: 550;
}

.about-link-url {
  color: var(--text-tertiary);
  font-family: 'Cascadia Code', 'SFMono-Regular', Consolas, monospace;
  font-size: 11px;
  overflow-wrap: anywhere;
  text-align: right;
}
</style>
