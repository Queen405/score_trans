<template>
  <div class="settings-view">
    <aside
      class="sv-sidebar"
      :aria-label="t('settings.view.categoriesAria')"
    >
      <div class="sv-sidebar-header">
        <span class="sv-sidebar-eyebrow">{{ t('settings.view.eyebrow') }}</span>
        <h2>{{ t('settings.view.title') }}</h2>
      </div>

      <nav class="sv-category-list">
        <button
          v-for="category in categories"
          :key="category.key"
          type="button"
          :class="['sv-category-button', { active: activeCategory === category.key }]"
          :aria-current="activeCategory === category.key ? 'page' : undefined"
          @click="activeCategory = category.key"
        >
          <n-icon size="18">
            <component :is="category.icon" />
          </n-icon>
          <span>{{ category.label }}</span>
        </button>
      </nav>
    </aside>

    <section class="sv-main">
      <header class="sv-page-header">
        <div>
          <h1>{{ activeCategoryMeta.label }}</h1>
        </div>
        <span
          v-if="settings.draftDirty"
          class="sv-dirty-indicator"
        >
          <span />
          {{ t('settings.view.dirtyIndicator') }}
        </span>
      </header>

      <div class="sv-page-body">
        <div
          v-if="settings.loading"
          class="sv-state-view"
        >
          <n-spin size="small" />
          <span>{{ t('settings.view.loading') }}</span>
        </div>

        <div
          v-else-if="settings.loadError || !settings.loaded"
          class="sv-state-view"
        >
          <n-alert
            type="error"
            :title="t('settings.view.loadFailed')"
          >
            {{ settings.loadError || t('settings.view.notLoaded') }}
          </n-alert>
          <n-button
            size="small"
            secondary
            @click="retryLoad"
          >
            {{ t('settings.view.reload') }}
          </n-button>
        </div>

        <div
          v-else-if="settings.draftReady"
          class="sv-panel-container"
        >
          <component :is="activePanel" />
        </div>
      </div>

      <footer class="sv-footer">
        <div
          class="sv-footer-status"
          role="status"
        >
          <span
            v-if="settings.saveError"
            class="is-error"
          >{{ settings.saveError }}</span>
          <span v-else-if="settings.draftDirty">{{ t('settings.view.statusUnsaved') }}</span>
          <span v-else-if="settings.storageRestartRequired">{{ t('settings.view.statusStorageRestart') }}</span>
          <span v-else>{{ t('settings.view.statusAllSaved') }}</span>
        </div>
        <p class="sv-footnote">
          <span class="sv-footnote-version">Score Trans<template v-if="appVersion"> v{{ appVersion }}</template></span>
          <span class="sv-footnote-dot">·</span>
          <span class="sv-footnote-summary">{{ t('settings.view.licenseSummary') }}</span>
          <span class="sv-footnote-dot">·</span>
          <button
            type="button"
            class="sv-footnote-link"
            @click="openSourceRepo"
          >
            {{ t('settings.view.licenseSource') }}
          </button>
        </p>
        <div class="sv-footer-actions">
          <n-button
            :disabled="settings.saving"
            @click="cancel"
          >
            {{ t('common.action.cancel') }}
          </n-button>
          <n-button
            type="primary"
            :disabled="!settings.draftDirty || settings.saving"
            :loading="settings.saving"
            @click="save"
          >
            {{ t('settings.view.save') }}
          </n-button>
        </div>
      </footer>
    </section>

    <n-modal
      v-model:show="restartModalVisible"
      preset="card"
      class="sv-modal-card"
      :title="t('settings.view.restartTitle')"
      :bordered="false"
      :mask-closable="false"
    >
      <p class="sv-modal-copy">
        {{ t('settings.view.restartBody') }}
      </p>
      <template #footer>
        <div class="sv-modal-actions">
          <n-button @click="restartLater">
            {{ t('settings.view.restartLater') }}
          </n-button>
          <n-button
            type="primary"
            @click="restartNow"
          >
            {{ t('settings.view.restartNow') }}
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch, type Component } from 'vue'
import {
  NAlert,
  NButton,
  NIcon,
  NModal,
  NSpin,
  useMessage,
} from 'naive-ui'
import {
  CloudOutline,
  ColorPaletteOutline,
  GridOutline,
  SettingsOutline,
  SwapHorizontalOutline,
} from '@vicons/ionicons5'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import { t } from '../i18n'
import AppearanceSettingsPanel from '../components/settings/AppearanceSettingsPanel.vue'
import ConversionSettingsPanel from '../components/settings/ConversionSettingsPanel.vue'
import JianpuLayoutSettingsPanel from '../components/settings/GlobalJianpuLayoutSettingsPanel.vue'
import ServiceSettingsPanel from '../components/settings/ServiceSettingsPanel.vue'
import ToolStorageSettingsPanel from '../components/settings/ToolStorageSettingsPanel.vue'

type SettingsCategory = 'services' | 'tools-storage' | 'conversion' | 'jianpu-layout' | 'appearance'

interface CategoryDefinition {
  key: SettingsCategory
  label: string
  icon: Component
  panel: Component
}

const props = defineProps<{
  active: boolean
}>()

const emit = defineEmits<{
  close: []
}>()

const settings = useSettingsStore()
const log = useLogStore()
const message = useMessage()
const activeCategory = ref<SettingsCategory>('services')
const restartModalVisible = ref(false)
const appVersion = ref('')

const SOURCE_REPO_URL = 'https://github.com/Queen405/score_trans'

onMounted(() => {
  void window.api.getVersion().then((version) => {
    appVersion.value = version
  })
})

function openSourceRepo(): void {
  void window.api.openExternal(SOURCE_REPO_URL)
}

const categories = computed<CategoryDefinition[]>(() => [
  {
    key: 'services',
    label: t('settings.category.services'),
    icon: CloudOutline,
    panel: ServiceSettingsPanel,
  },
  {
    key: 'tools-storage',
    label: t('settings.category.toolsStorage'),
    icon: SettingsOutline,
    panel: ToolStorageSettingsPanel,
  },
  {
    key: 'conversion',
    label: t('settings.category.conversion'),
    icon: SwapHorizontalOutline,
    panel: ConversionSettingsPanel,
  },
  {
    key: 'jianpu-layout',
    label: t('settings.category.jianpuLayout'),
    icon: GridOutline,
    panel: JianpuLayoutSettingsPanel,
  },
  {
    key: 'appearance',
    label: t('settings.category.appearance'),
    icon: ColorPaletteOutline,
    panel: AppearanceSettingsPanel,
  },
])

const activeCategoryMeta = computed(
  () => categories.value.find((category) => category.key === activeCategory.value) ?? categories.value[0],
)
const activePanel = computed(() => activeCategoryMeta.value.panel)

watch(
  () => props.active && settings.loaded && activeCategory.value === 'tools-storage',
  (visible) => { if (visible) void settings.loadCacheSize() },
  { immediate: true },
)

watch(
  () => props.active,
  (active) => {
    if (active) void prepareSettings()
  },
  { immediate: true },
)

watch(
  () => settings.loaded,
  (loaded) => {
    if (props.active && loaded && !settings.draftReady) {
      settings.beginEdit()
    }
  },
)

watch(
  () => settings.pendingSettingsCategory,
  (category) => {
    if (!category) return
    if (categories.value.some((c) => c.key === category)) {
      activeCategory.value = category as SettingsCategory
    }
    settings.pendingSettingsCategory = null
  },
)

async function prepareSettings(): Promise<void> {
  if (!settings.loaded) await settings.load()
  if (settings.loaded && (!settings.draftReady || !settings.draftDirty)) {
    settings.beginEdit()
  }
}

async function retryLoad(): Promise<void> {
  await settings.load()
  if (settings.loaded) settings.beginEdit()
}

function cancel(): void {
  settings.discardDraft()
  emit('close')
}

async function save(): Promise<void> {
  try {
    const restartNeeded = await settings.applyDraft()
    log.addLog(t('settings.view.saved'))
    message.success(restartNeeded ? t('settings.view.savedRestart') : t('settings.view.saved'))
    if (restartNeeded) {
      restartModalVisible.value = true
    }
  } catch (error: unknown) {
    const text = error instanceof Error ? error.message : String(error)
    log.addError(t('settings.view.saveFailed', { text }))
    message.error(text)
  }
}

function restartLater(): void {
  restartModalVisible.value = false
}

async function restartNow(): Promise<void> {
  await settings.relaunchApp()
}
</script>

<style src="../styles/SettingsView.css"></style>
