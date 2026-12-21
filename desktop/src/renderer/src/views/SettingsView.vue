<template>
  <div
    class="settings-view"
    :lang="language"
    :style="{ '--sv-side': sidebar.width + 'px', '--sv-detail': preview.width + 'px' }"
  >
    <aside
      id="settings-navigation"
      class="sv-sidebar"
    >
      <PaneDivider
        class="resize-left"
        :size="sidebar"
        :label="t('settings.view.resizeNav')"
        :direction="1"
        @resize="sideWidth = $event"
      />
      <h1>{{ t('settings.view.title') }}</h1>
      <nav :aria-label="t('settings.view.categoriesAria')">
        <button
          v-for="item in navigation"
          :key="item.key"
          type="button"
          class="sv-category-button"
          :class="{ active: category === item.key }"
          :aria-current="category === item.key ? 'page' : undefined"
          @click="selectCategory(item.key)"
        >
          <NIcon
            :size="18"
            :component="item.icon"
          />
          <span>{{ categoryTitle(item.key) }}</span>
          <i
            v-if="changes.counts.has(item.key)"
            class="sv-change-dot"
          />
        </button>
      </nav>
    </aside>
    <section class="sv-main">
      <header class="sv-toolbar">
        <div
          role="search"
          class="sv-search"
        >
          <NIcon
            :component="SearchOutline"
            :size="18"
          />
          <input
            ref="searchInput"
            v-model="query"
            autocomplete="off"
            spellcheck="false"
            :placeholder="t('settings.view.search')"
            :aria-label="t('settings.view.search')"
          >
          <button
            v-if="query"
            type="button"
            class="sv-icon-button"
            :title="t('settings.view.clearSearch')"
            :aria-label="t('settings.view.clearSearch')"
            @click="clearSearch"
          >
            <NIcon :component="CloseOutline" />
          </button>
          <span v-else><kbd>{{ modifier }}</kbd><kbd>F</kbd></span>
        </div>
        <button
          v-if="matches.size"
          type="button"
          class="sv-icon-button"
          :title="foldTitle"
          :aria-label="foldTitle"
          @click="fold()"
        >
          <svg
            width="18"
            height="18"
            viewBox="0 0 18 18"
            fill="none"
            stroke="currentColor"
            stroke-linecap="round"
            stroke-linejoin="round"
          >
            <path
              :d="allCollapsed ? 'M9 6V1M6 4l3-3 3 3M9 12v5m-3-3 3 3 3-3' : 'M9 1v5M6 3l3 3 3-3M9 17v-5m-3 3 3-3 3 3'"
            />
            <path d="M2 9h14" />
          </svg>
        </button>
        <button
          v-if="inLayout"
          type="button"
          class="sv-icon-button sv-preview-toggle"
          :title="previewTitle"
          :aria-label="previewTitle"
          :aria-pressed="previewOpen"
          @click="previewOpen = !previewOpen"
        >
          <PanelIcon />
        </button>
      </header>
      <div class="sv-body">
        <div
          ref="scroll"
          class="sv-page-body"
          :inert="settings.saving || (compact && showPreview)"
        >
          <div
            v-if="settings.loading"
            class="sv-state-view"
          >
            <NSpin size="small" />
            {{ t('settings.view.loading') }}
          </div>
          <div
            v-else-if="settings.loadError || !settings.loaded"
            class="sv-state-view"
          >
            <NAlert
              type="error"
              :title="t('settings.view.loadFailed')"
            >
              {{ settings.loadError || t('settings.view.notLoaded') }}
            </NAlert>
            <NButton @click="retryLoad">
              {{ t('settings.view.reload') }}
            </NButton>
          </div>
          <template v-else-if="active && settings.draftReady">
            <BackupManager v-if="category === 'tools-storage' && !search" />
            <EngineManager
              v-if="showEngines"
              @configure="configureEngine"
            />
            <div
              v-if="category === 'tools-storage' && !search"
              ref="parameters"
            >
              <SettingsFormRow :label="t('settings.engine.parameters')">
                <SettingsChoice
                  v-model="engineTab"
                  :label="t('settings.engine.parameters')"
                  :options="[
                    { value: 'audiveris', label: 'Audiveris' },
                    { value: 'copista', label: 'Copista-28M' },
                    { value: 'general', label: t('settings.engine.general') },
                  ] as const"
                />
              </SettingsFormRow>
            </div>
            <div
              v-if="!matches.size && !showEngines"
              class="sv-state-view"
              role="status"
            >
              <NIcon
                :component="SearchOutline"
                :size="26"
              />
              {{ t('settings.view.noResults') }}
              <button
                type="button"
                class="sv-action"
                @click="clearSearch"
              >
                {{ t('settings.view.clearSearch') }}
              </button>
            </div>
            <section
              v-for="group in settingsGroups"
              v-show="matches.has(group.title)"
              :key="group.title"
              class="sv-section"
              :data-section="group.title"
            >
              <button
                type="button"
                class="sv-group"
                :aria-expanded="!collapsed.has(group.title)"
                @click="fold(group.title)"
              >
                <NIcon
                  :size="14"
                  :component="collapsed.has(group.title) ? ChevronForwardOutline : ChevronDownOutline"
                />
                <template v-if="search">
                  <span class="sv-crumb">{{ categoryTitle(group.category) }}{{ group.engineTab === 'audiveris' ? ' · Audiveris' : '' }}</span>
                  <NIcon
                    :component="ChevronForwardOutline"
                    :size="12"
                  />
                </template>
                <SyntaxHighlightText
                  :text="t('settings.' + group.title)"
                  :query="search"
                />
                <small>{{ matches.get(group.title)?.size }}</small>
                <span
                  v-if="group.provider"
                  :class="['sv-status', 'is-' + providerStatus(group.provider).tone]"
                >
                  <i />
                  {{ providerStatus(group.provider).label }}
                </span>
              </button>
              <div v-show="!collapsed.has(group.title)">
                <SettingsFormRow
                  v-for="field in group.fields"
                  v-show="matches.get(group.title)?.has(field.id) && (field.id !== 'jianpu_page_fill_percent' || layout.jianpu_balance_systems)"
                  :key="field.id + ':' + (revision[field.id] || 0)"
                  :data-field="field.id"
                  :label="fieldTitle(field)"
                  :query="search"
                  :modified="modified(group, field.id)"
                  :invalid="issues.get(field.id)"
                  :undo-label="t('settings.view.undo')"
                  @reset="reset(group, field.id)"
                >
                  <ServiceSettingControl
                    v-if="group.provider"
                    :kind="group.provider"
                    :field="field.id"
                    :label="fieldTitle(field)"
                  />
                  <StorageSettingControl
                    v-else-if="group.title === 'storage.location'"
                    :field="field.id"
                    :label="fieldTitle(field)"
                  />
                  <ToolSettingControl
                    v-else-if="group.category === 'tools-storage'"
                    :field="field.id"
                    :label="fieldTitle(field)"
                    @invalid="setInvalid(field.id, $event)"
                  />
                  <ConversionSettingControl
                    v-else-if="group.category === 'conversion'"
                    :field="field.id"
                    :label="fieldTitle(field)"
                  />
                  <LayoutSettingControl
                    v-else-if="isLayoutField(field.id)"
                    v-model="layout"
                    :field="field.id"
                    :label="fieldTitle(field)"
                    @invalid="setInvalid(field.id, $event)"
                  />
                  <AppearanceSettingControl
                    v-else
                    :field="field.id"
                    :label="fieldTitle(field)"
                  />
                </SettingsFormRow>
              </div>
            </section>
          </template>
        </div>
        <button
          v-if="showPreview && compact"
          class="sv-curtain"
          type="button"
          :aria-label="t('settings.view.hidePreview')"
          @click="previewOpen = false"
        />
        <aside
          v-if="showPreview"
          class="sv-preview"
        >
          <PaneDivider
            v-if="!compact"
            class="resize-right"
            :label="t('settings.view.resizePreview')"
            :size="preview"
            :direction="-1"
            @resize="previewWidth = $event"
          />
          <SettingsLayoutPreview :layout="layout" />
        </aside>
      </div>
      <footer class="sv-footer">
        <div
          class="sv-footer-status"
          :class="{ changed: settings.draftDirty, error: settings.saveError || issues.size }"
          role="status"
          :title="stateText"
        >
          <NIcon
            :size="16"
            :component="stateIcon"
          />
          <span>{{ stateText }}</span>
        </div>
        <LicenseInfo :active="active" />
        <div class="sv-footer-actions">
          <button
            type="button"
            class="sv-action"
            :disabled="settings.saving"
            @click="cancel"
          >
            {{ t('common.action.cancel') }}
          </button>
          <button
            type="button"
            class="sv-action sv-primary"
            :disabled="!canSave"
            @click="save"
          >
            <NSpin
              v-if="settings.saving"
              :size="13"
            />
            {{ t('settings.view.save') }}
          </button>
        </div>
      </footer>
    </section>

    <NModal
      v-model:show="restartModalVisible"
      preset="card"
      class="sv-modal-card"
      :title="t('settings.view.restartTitle')"
      :bordered="false"
      :mask-closable="false"
    >
      <p>{{ t('settings.view.restartBody') }}</p>
      <template #footer>
        <div class="sv-modal-actions">
          <NButton @click="restartLater">
            {{ t('settings.view.restartLater') }}
          </NButton>
          <NButton
            type="primary"
            @click="restartNow"
          >
            {{ t('settings.view.restartNow') }}
          </NButton>
        </div>
      </template>
    </NModal>
  </div>
</template>

<script setup lang="ts">
import BackupManager from '../components/settings/BackupManager.vue'
import EngineManager from '../components/settings/EngineManager.vue'
import SettingsChoice from '../components/settings/SettingsChoice.vue'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { NAlert, NButton, NIcon, NModal, NSpin, useMessage } from 'naive-ui'
import {
  CheckmarkOutline, ChevronDownOutline, ChevronForwardOutline, CloseOutline, CloudOutline,
  ColorPaletteOutline, CreateOutline, GridOutline, SearchOutline, SettingsOutline,
  SwapHorizontalOutline, WarningOutline,
} from '@vicons/ionicons5'
import { notice, errorNotice } from '../i18n/notice'
import { useLogStore } from '../stores/log'
import { useSettingsStore } from '../stores/settings'
import { present } from '../i18n'
import LicenseInfo from '../components/settings/LicenseInfo.vue'
import PaneDivider from '../components/PaneDivider.vue'
import PanelIcon from '../components/PanelIcon.vue'
import SyntaxHighlightText from '../components/SyntaxHighlightText.vue'
import AppearanceSettingControl from '../components/settings/AppearanceSettingControl.vue'
import ConversionSettingControl from '../components/settings/ConversionSettingControl.vue'
import LayoutSettingControl from '../components/settings/LayoutSettingControl.vue'
import ServiceSettingControl from '../components/settings/ServiceSettingControl.vue'
import SettingsFormRow from '../components/settings/SettingsFormRow.vue'
import SettingsLayoutPreview from '../components/settings/SettingsLayoutPreview.vue'
import StorageSettingControl from '../components/settings/StorageSettingControl.vue'
import ToolSettingControl from '../components/settings/ToolSettingControl.vue'
import { categories, settingsGroups, isLayoutField, type EngineTab, type Setting, type SettingsCategory } from '../components/settings/settingsCatalog'
import { useSettingsBrowser } from '../components/settings/useSettingsBrowser'
import { useSettingsTranslation } from '../components/settings/useSettingsText'

const props = defineProps<{ active: boolean }>()
const emit = defineEmits<{ close: [] }>()
const settings = useSettingsStore()
const message = useMessage()
const log = useLogStore()
const { language, t } = useSettingsTranslation()
const {
  category, engineTab, query, search, layout, matches, collapsed, allCollapsed, fold, changes,
  reset, modified, issues, setInvalid, revision, canSave, providerStatus,
} = useSettingsBrowser()

const showEngines = computed(() => search.value
  ? /copista|audiveris|引擎|engine/i.test(search.value)
  : category.value === 'tools-storage')
const parameters = ref<HTMLElement>()

async function configureEngine(tab: EngineTab) {
  if (search.value) selectCategory('tools-storage')
  engineTab.value = tab
  for (const group of settingsGroups) {
    if (group.engineTab === tab) collapsed.value.delete(group.title)
  }
  await nextTick()
  parameters.value?.scrollIntoView({ block: 'nearest' })
  parameters.value?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus()
}

const navigation = [
  { key: 'services', icon: CloudOutline },
  { key: 'tools-storage', icon: SettingsOutline },
  { key: 'conversion', icon: SwapHorizontalOutline },
  { key: 'jianpu-layout', icon: GridOutline },
  { key: 'appearance', icon: ColorPaletteOutline },
] as const
const categoryTitle = (key: SettingsCategory) => t('settings.category.' + categories[key])
const fieldTitle = (field: Setting) => t('settings.' + field.label)
const restartModalVisible = ref(false)
const modifier = window.navigator.platform.startsWith('Mac') ? '⌘' : 'Ctrl'
const searchInput = ref<HTMLInputElement>()
const scroll = ref<HTMLElement>()
const width = ref(window.innerWidth)
const compact = computed(() => width.value <= 1070)
const previewOpen = ref(!compact.value)
const sideWidth = ref<number>()
const previewWidth = ref<number>()
const inLayout = computed(() => category.value === 'jianpu-layout' && !search.value)
const showPreview = computed(() => props.active && settings.draftReady && inLayout.value && previewOpen.value)
const foldTitle = computed(() => t(allCollapsed.value ? 'settings.view.expand' : 'settings.view.collapse'))
const previewTitle = computed(() => t(previewOpen.value ? 'settings.view.hidePreview' : 'settings.view.showPreview'))
const scrollPositions = new Map<SettingsCategory, number>()

const sidebar = computed(() => {
  const max = Math.min(390, Math.max(186, width.value - 670))
  const initial = width.value <= 1350 ? 204 : Math.min(244, Math.max(202, Math.round(width.value * 0.14)))
  return { width: Math.min(max, sideWidth.value ?? initial), min: 186, max }
})
const preview = computed(() => {
  const max = Math.min(730, Math.max(300, width.value - sidebar.value.width - 545))
  const initial = Math.min(510, Math.max(335, Math.round(width.value * 0.29)))
  return { width: Math.min(max, previewWidth.value ?? initial), min: 300, max }
})

const stateIcon = computed(() => {
  if (settings.saveError || issues.value.size || settings.storageRestartRequired) return WarningOutline
  return settings.draftDirty ? CreateOutline : CheckmarkOutline
})
const stateText = computed(() => {
  if (settings.saveError) return settings.saveError
  if (issues.value.size) return t('settings.view.invalid')
  const count = changes.value.total
  if (settings.draftDirty) return t(count === 1 ? 'settings.view.oneUnsaved' : 'settings.view.statusUnsaved', { count })
  return t(settings.storageRestartRequired ? 'settings.view.statusStorageRestart' : 'settings.view.statusAllSaved')
})

function measure() {
  width.value = window.innerWidth
}

function selectCategory(target: SettingsCategory) {
  if (!search.value) scrollPositions.set(category.value, scroll.value?.scrollTop ?? 0)
  category.value = target
  query.value = ''
  if (compact.value) previewOpen.value = false
  void nextTick(() => { if (scroll.value) scroll.value.scrollTop = scrollPositions.get(target) ?? 0 })
}

function clearSearch() {
  query.value = ''
  searchInput.value?.focus()
}

function onKey(event: KeyboardEvent) {
  if (!props.active || event.isComposing || event.defaultPrevented || restartModalVisible.value) return
  if (document.querySelector('dialog[open], .n-modal-mask, .n-base-select-menu, .n-popconfirm')) return
  const target = event.target as HTMLElement
  if (target !== document.body && !target.closest('.settings-view, .sidebar')) return
  const key = event.key.toLowerCase()
  if (event.ctrlKey || event.metaKey) {
    if (key === 'f') {
      if (compact.value) previewOpen.value = false
      searchInput.value?.select()
    } else if (key === 's') void save()
    else return
  } else if (key === 'escape') {
    if (compact.value && showPreview.value) previewOpen.value = false
    else if (query.value) clearSearch()
    else if (target === searchInput.value) searchInput.value.blur()
    else return
  } else return
  event.preventDefault()
}

watch(compact, small => { previewOpen.value = !small })
watch(search, (value, previous) => {
  if (!previous && value) scrollPositions.set(category.value, scroll.value?.scrollTop ?? 0)
  void nextTick(() => {
    if (scroll.value) scroll.value.scrollTop = value ? 0 : scrollPositions.get(category.value) ?? 0
  })
})
watch(() => props.active && settings.loaded && matches.value.has('storage.location'), visible => {
  if (visible) void settings.loadCacheSize()
}, { immediate: true })

onMounted(() => {
  window.addEventListener('resize', measure)
  window.addEventListener('keydown', onKey)
})
onUnmounted(() => {
  window.removeEventListener('resize', measure)
  window.removeEventListener('keydown', onKey)
})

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
    if (Object.hasOwn(categories, category)) {
      selectCategory(category as SettingsCategory)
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
  if (!canSave.value) return
  try {
    const restartNeeded = await settings.applyDraft()
    log.addLog(notice('settings.view.saved'))
    message.success(restartNeeded ? t('settings.view.savedRestart') : t('settings.view.saved'))
    if (restartNeeded) {
      restartModalVisible.value = true
    }
  } catch (error: unknown) {
    const text = errorNotice(error)
    log.addError(notice('settings.view.saveFailed', { text }))
    message.error(present(text))
  }
}

function restartLater(): void {
  restartModalVisible.value = false
}

async function restartNow(): Promise<void> {
  await settings.relaunchApp()
}
</script>

<style src="../components/settings/settings.css"></style>
