<template>
  <n-config-provider
    :theme="naiveTheme"
    :theme-overrides="themeOverrides"
    :locale="naiveLocale"
    :date-locale="naiveDateLocale"
  >
    <n-message-provider>
      <div :class="['app-shell', effectiveDark ? 'theme-dark' : 'theme-light']">
        <div
          class="titlebar"
          role="banner"
        >
          <div class="titlebar-left">
            <img
              class="app-icon-img"
              :class="{ 'app-icon-img--busy': hasActiveTasks }"
              :title="hasActiveTasks ? t('app.log.backgroundProcessing') : undefined"
              src="./assets/icon.png"
              alt="Score Trans"
            >
            <span class="app-title">Score Trans</span>
          </div>
          <div class="titlebar-drag" />
          <div class="titlebar-right">
              <div
                class="window-controls"
                role="group"
                :aria-label="t('app.window.controls')"
              >
              <button
                class="wc-btn"
                type="button"
                :aria-label="t('app.window.minimize')"
                @click="minimizeWindow"
              >
                <svg
                  width="10"
                  height="1"
                  viewBox="0 0 10 1"
                ><rect
                  width="10"
                  height="1"
                  fill="currentColor"
                /></svg>
              </button>
              <button
                class="wc-btn"
                type="button"
                :aria-label="isMaximized ? t('app.window.restore') : t('app.window.maximize')"
                @click="toggleMaximizeWindow"
              >
                <svg
                  v-if="!isMaximized"
                  width="10"
                  height="10"
                  viewBox="0 0 10 10"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.2"
                ><rect
                  x="0.6"
                  y="0.6"
                  width="8.8"
                  height="8.8"
                /></svg>
                <svg
                  v-else
                  width="10"
                  height="10"
                  viewBox="0 0 10 10"
                  fill="none"
                  stroke="currentColor"
                  stroke-width="1.2"
                ><rect
                  x="2"
                  y="0"
                  width="8"
                  height="8"
                /><rect
                  x="0"
                  y="2"
                  width="8"
                  height="8"
                  fill="var(--bg-base)"
                /><rect
                  x="0"
                  y="2"
                  width="8"
                  height="8"
                /></svg>
              </button>
              <button
                class="wc-btn wc-close"
                type="button"
                :aria-label="t('app.window.close')"
                @click="closeWindow"
              >
                <svg
                  width="10"
                  height="10"
                  viewBox="0 0 10 10"
                  stroke="currentColor"
                  stroke-width="1.3"
                ><line
                  x1="0"
                  y1="0"
                  x2="10"
                  y2="10"
                /><line
                  x1="10"
                  y1="0"
                  x2="0"
                  y2="10"
                /></svg>
              </button>
            </div>
          </div>
        </div>

        <div class="app-body">
          <nav class="sidebar">
            <div class="sidebar-nav">
              <button
                v-for="item in navItems"
                :key="item.key"
                :class="['nav-btn', { active: activeTab === item.key }]"
                type="button"
                :title="item.label"
                :aria-label="item.label"
                :aria-current="activeTab === item.key ? 'page' : undefined"
                @click="selectTab(item.key)"
              >
                <svg
                  viewBox="0 0 20 20"
                  aria-hidden="true"
                >
                  <path :d="item.path" />
                </svg>
              </button>
            </div>
            <div class="sidebar-footer">
              <button
                class="update-dot"
                :class="`update-dot--${updateState}`"
                type="button"
                :title="updateTitle"
                :aria-label="updateTitle"
                @click="onUpdateDotClick"
              />
            </div>
          </nav>

          <main class="main-area">
            <div
              class="main-content"
              :class="{
                'panel-active': activeTab === 'settings' || activeTab === 'syntax',
                'workbench-active': activeTab === 'convert',
                'recognition-active': activeTab === 'recognize',
              }"
            >
              <recognize-view
                v-show="activeTab === 'recognize'"
                ref="recognizeViewRef"
                :active="activeTab === 'recognize'"
                @review-publication="reviewPublication"
              />
              <convert-view
                v-show="activeTab === 'convert'"
                ref="convertViewRef"
                @retry-transcription="recognizeViewRef?.retryBatchTranscription()"
              />
              <syntax-view
                v-show="activeTab === 'syntax'"
                :active="activeTab === 'syntax'"
              />
              <settings-view
                v-show="activeTab === 'settings'"
                :active="activeTab === 'settings'"
                @close="leaveSettings"
              />
              <ai-assistant
                v-show="activeTab === 'convert'"
                :workspace-active="activeTab === 'convert'"
              />
            </div>
            <div :class="['log-drawer', { open: logOpen, 'workspace-log-drawer': activeTab === 'convert' }]">
              <button
                class="log-toggle"
                @click="logOpen = !logOpen"
              >
                <svg
                  width="12"
                  height="12"
                  viewBox="0 0 12 12"
                  fill="currentColor"
                ><path d="M2 4l4 4 4-4" /></svg>
                <span>{{ t('app.log.title') }}</span>
                <span
                  v-if="logStore.errorCount"
                  class="log-badge"
                >{{ t('app.log.runErrors', { count: logStore.errorCount }) }}</span>
                <span
                  v-if="syntaxStore.errorCount"
                  class="log-badge"
                >{{ t('app.log.syntaxErrors', { count: syntaxStore.errorCount }) }}</span>
                <span
                  v-if="syntaxStore.warningCount && !syntaxStore.hideWarnings"
                  class="log-badge syntax-badge"
                >{{ t('app.log.durationWarnings', { count: syntaxStore.warningCount }) }}</span>
                <span
                  v-if="appVersion"
                  class="log-version"
                >v{{ appVersion }}</span>
              </button>
              <div class="log-body">
                <div class="log-columns">
                  <section class="log-column">
                    <div class="log-column-head">
                      <h3 class="log-column-title">
                        {{ t('app.log.runLog') }}
                      </h3>
                      <button
                        class="log-clear-btn"
                        type="button"
                        :disabled="!logStore.entries.length"
                        :title="t('common.action.clear')"
                        @click="logStore.clear()"
                      >
                        {{ t('common.action.clear') }}
                      </button>
                    </div>
                    <log-panel />
                  </section>
                  <section class="log-column syntax-column">
                    <div class="log-column-head">
                      <h3 class="log-column-title">
                        {{ t('app.log.syntaxCheck') }}
                      </h3>
                      <div
                        v-if="syntaxStore.errorCount || syntaxStore.warningCount"
                        class="syntax-summary"
                      >
                        <span
                          v-if="syntaxStore.errorCount"
                          class="syntax-summary-count error"
                        >{{ t('app.log.errorsCount', { count: syntaxStore.errorCount }) }}</span>
                        <button
                          v-if="syntaxStore.warningCount"
                          type="button"
                          :aria-pressed="syntaxStore.hideWarnings"
                          :title="syntaxStore.hideWarnings ? t('app.log.showDurationWarnings') : t('app.log.hideDurationWarnings')"
                          :class="['syntax-summary-count', 'warning', 'syntax-summary-toggle', { muted: syntaxStore.hideWarnings }]"
                          @click="syntaxStore.toggleHideWarnings()"
                        >
                          {{ t('app.log.warningsCount', { count: syntaxStore.warningCount }) }}
                        </button>
                      </div>
                    </div>
                    <syntax-diagnostic-panel />
                  </section>
                </div>
              </div>
            </div>
          </main>
        </div>
      </div>

      <n-modal
        v-model:show="discardModalVisible"
        preset="card"
        class="discard-settings-modal"
        :title="t('app.discard.title')"
        :bordered="false"
        :mask-closable="false"
        :closable="false"
        @esc="continueEditingSettings"
      >
        <p class="discard-settings-copy">
          {{ t('app.discard.message') }}
        </p>
        <template #footer>
          <div class="discard-settings-actions">
            <n-button @click="continueEditingSettings">
              {{ t('app.discard.continue') }}
            </n-button>
            <n-button
              type="error"
              secondary
              @click="discardSettingsChanges"
            >
              {{ t('app.discard.confirm') }}
            </n-button>
          </div>
        </template>
      </n-modal>
      <n-modal
        v-model:show="closeConfirmVisible"
        preset="card"
        class="close-confirm-modal"
        :title="closeRequest?.intent === 'relaunch' ? t('app.close.titleRelaunch') : t('app.close.titleClose')"
        :bordered="false"
        :mask-closable="false"
        :closable="false"
        @esc="cancelCloseRequest"
      >
        <p class="close-confirm-copy">
          {{ t('app.close.message') }}
        </p>
        <p
          v-if="saveBeforeCloseBlocked"
          class="close-confirm-warning"
        >
          {{ t('app.close.blocked') }}
        </p>
        <p
          v-if="closeSaveError"
          class="close-confirm-error"
        >
          {{ closeSaveError }}
        </p>
        <template #footer>
          <div class="close-confirm-actions">
            <n-button @click="cancelCloseRequest">
              {{ t('common.action.cancel') }}
            </n-button>
            <n-button
              type="error"
              secondary
              @click="discardAndClose"
            >
              {{ closeRequest?.intent === 'relaunch' ? t('app.close.discardRelaunch') : t('app.close.discardClose') }}
            </n-button>
            <n-button
              type="primary"
              :loading="closeSaving"
              :disabled="saveBeforeCloseBlocked"
              @click="saveAndClose"
            >
              {{ closeRequest?.intent === 'relaunch' ? t('app.close.saveRelaunch') : t('app.close.saveClose') }}
            </n-button>
          </div>
        </template>
      </n-modal>
      <ApiKeyMissingDialog />
    </n-message-provider>
  </n-config-provider>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import type { GlobalThemeOverrides } from 'naive-ui'
import { notice, errorNotice } from './i18n/notice'
import { t, present, naiveDateLocale, naiveLocale } from './i18n'
import { useWorkspaceStore } from './stores/workspace'
import { useLogStore } from './stores/log'
import { useSyntaxDiagnosticsStore } from './stores/syntaxDiagnostics'
import { useSettingsStore } from './stores/settings'
import { historyApi } from './api/history'
import { notifyHistoryUpdated } from './utils/historyEvents'
import { createWorkspacePersistence } from './utils/workspacePersistence'
import type { SyntaxDiagnostic } from './models/types'
import RecognizeView from './views/RecognizeView.vue'
import ConvertView from './views/ConvertView.vue'
import SyntaxView from './views/SyntaxView.vue'
import SettingsView from './views/SettingsView.vue'
import AiAssistant from './components/AiAssistant.vue'
import LogPanel from './components/LogPanel.vue'
import SyntaxDiagnosticPanel from './components/SyntaxDiagnosticPanel.vue'
import ApiKeyMissingDialog from './components/ApiKeyMissingDialog.vue'
import {
  darkTheme,
  NButton,
  NConfigProvider,
  NMessageProvider,
  NModal,
} from 'naive-ui'

type AppTab = 'recognize' | 'convert' | 'syntax' | 'settings'
type WorkspaceTab = Exclude<AppTab, 'settings'>
type PendingNavigation =
  | { kind: 'tab'; tab: AppTab }
  | { kind: 'close'; request: CloseRequest }
interface CloseRequest {
  requestId: number
  intent: 'close' | 'relaunch'
}

const store = useWorkspaceStore()
const logStore = useLogStore()
const syntaxStore = useSyntaxDiagnosticsStore()
const settings = useSettingsStore()
const workspacePersistence = createWorkspacePersistence(historyApi, notifyHistoryUpdated)

const activeTab = ref<AppTab>('recognize')
const previousWorkspaceTab = ref<WorkspaceTab>('recognize')
const discardModalVisible = ref(false)
const pendingNavigation = ref<PendingNavigation | null>(null)
const closeRequest = ref<CloseRequest | null>(null)
const convertViewRef = ref<InstanceType<typeof ConvertView> | null>(null)
const recognizeViewRef = ref<InstanceType<typeof RecognizeView> | null>(null)

async function flushPendingEdits(): Promise<void> {
  if (await convertViewRef.value?.flushPendingEdits('persist') === false) {
    throw new Error(t('convert.editor.measurePreviewFailed'))
  }
}

const closeConfirmVisible = ref(false)
const closeSaving = ref(false)
const closeSaveError = ref('')
const logOpen = ref(false)
const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)')
const systemPrefersDark = ref(mediaQuery.matches)
const isMaximized = ref(false)
let removeMaximizedListener: (() => void) | null = null
let removeCloseRequestedListener: (() => void) | null = null
let updateCheckTimer: ReturnType<typeof setTimeout> | null = null

type UpdateCheckResult = Awaited<ReturnType<typeof window.api.checkForUpdate>>
const updateInfo = ref<UpdateCheckResult | null>(null)

const appVersion = ref('')
onMounted(() => {
  void window.api.getVersion().then((v) => {
    appVersion.value = v
  })
})

type UpdateState = 'idle' | 'update-available' | 'up-to-date' | 'error'
const updateState = computed<UpdateState>(() => {
  const info = updateInfo.value
  if (info === null) return 'idle'
  if (info.error) return 'error'
  if (info.hasUpdate) return 'update-available'
  return 'up-to-date'
})

const updateTitle = computed(() => {
  switch (updateState.value) {
    case 'idle':
      return t('app.update.check')
    case 'update-available':
      return t('app.update.found', { version: updateInfo.value?.latestVersion ?? '' })
    case 'up-to-date':
      return t('app.update.upToDate')
    case 'error':
      return t('app.update.failed', { error: updateInfo.value?.error ?? '' })
    default:
      return t('app.update.check')
  }
})

async function performUpdateCheck(): Promise<void> {
  try {
    updateInfo.value = await window.api.checkForUpdate()
  } catch (err) {
    console.warn('[update] check failed:', err)
    updateInfo.value = null
  }
}

function onUpdateDotClick(): void {
  if (updateState.value === 'update-available') {
    const url = updateInfo.value?.downloadUrl
    if (typeof url === 'string') void window.api.openExternal(url)
    return
  }
  void performUpdateCheck()
}
const hasActiveTasks = computed(() => store.isBusy || store.backgroundTaskCount > 0)
const saveBeforeCloseBlocked = computed(() => !closeSaving.value && hasActiveTasks.value)

const navItems = computed(() => [
  {
    key: 'recognize' as const,
    label: t('app.nav.recognize'),
    path: 'M3 7V4a1 1 0 0 1 1-1h3m6 0h3a1 1 0 0 1 1 1v3m0 6v3a1 1 0 0 1-1 1h-3m-6 0H4a1 1 0 0 1-1-1v-3m.5-3h13',
  },
  {
    key: 'convert' as const,
    label: t('app.nav.convert'),
    path: 'M2.5 6.5h15M14 3l3.5 3.5L14 10m3.5 3.5h-15M6 10l-3.5 3.5L6 17',
  },
  {
    key: 'syntax' as const,
    label: t('app.nav.syntax'),
    path: 'M10 5C7.8 3.3 4.7 3 2 4.1v11.4c2.7-1.1 5.8-.8 8 .9 2.2-1.7 5.3-2 8-.9V4.1c-2.7-1.1-5.8-.8-8 .9v11.4M4.8 9h2.4m5.6 0h2.4',
  },
  {
    key: 'settings' as const,
    label: t('app.nav.settings'),
    path: 'M2.5 6.5h2m5 0h8m-13 0a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0M2.5 13.5h8m5 0h2m-7 0a2.5 2.5 0 1 0 5 0 2.5 2.5 0 1 0-5 0',
  },
])

const effectiveDark = computed(() => {
  const mode = activeTab.value === 'settings' && settings.draftReady
    ? settings.draft.themeMode
    : settings.themeMode
  if (mode === 'system') return systemPrefersDark.value
  return mode === 'dark'
})

function handleThemeChange(event: MediaQueryListEvent): void {
  systemPrefersDark.value = event.matches
}

onMounted(() => {
  if (typeof mediaQuery.addEventListener === 'function') {
    mediaQuery.addEventListener('change', handleThemeChange)
  } else {
    mediaQuery.addListener(handleThemeChange)
  }

  window.api
    .isMaximized()
    .then((value) => {
      isMaximized.value = value
    })
    .catch(() => {
      isMaximized.value = false
    })
  removeMaximizedListener = window.api.onMaximizedChanged((value) => {
    isMaximized.value = value
  })
  removeCloseRequestedListener = window.api.onCloseRequested(handleCloseRequested)
  void window.api.notifyCloseListenerReady()
  updateCheckTimer = setTimeout(() => {
    updateCheckTimer = null
    void performUpdateCheck()
  }, 5000)
})

onUnmounted(() => {
  if (typeof mediaQuery.removeEventListener === 'function') {
    mediaQuery.removeEventListener('change', handleThemeChange)
  } else {
    mediaQuery.removeListener(handleThemeChange)
  }

  if (removeMaximizedListener) {
    removeMaximizedListener()
    removeMaximizedListener = null
  }
  if (removeCloseRequestedListener) {
    removeCloseRequestedListener()
    removeCloseRequestedListener = null
  }
  if (updateCheckTimer) {
    clearTimeout(updateCheckTimer)
    updateCheckTimer = null
  }
})

function minimizeWindow(): void {
  void window.api.minimizeWindow()
}

function toggleMaximizeWindow(): void {
  void window.api.toggleMaximizeWindow().then((value) => {
    isMaximized.value = value
  })
}

function closeWindow(): void {
  void window.api.closeWindow()
}

function handleCloseRequested(request: CloseRequest): void {
  if (closeRequest.value) return
  if (settings.draftDirty) {
    pendingNavigation.value = { kind: 'close', request }
    discardModalVisible.value = true
    return
  }
  processCloseRequest(request)
}

function processCloseRequest(request: CloseRequest): void {
  if (!convertViewRef.value?.hasPendingMeasureEdit() && (!store.hasUnsavedChanges || !store.hasPersistableUnsavedChanges)) {
    window.api.resolveCloseRequest(request.requestId, 'proceed')
    return
  }
  closeRequest.value = request
  closeSaveError.value = ''
  closeConfirmVisible.value = true
}

function cancelCloseRequest(): void {
  const request = closeRequest.value
  closeRequest.value = null
  closeConfirmVisible.value = false
  closeSaveError.value = ''
  if (request) window.api.resolveCloseRequest(request.requestId, 'cancel')
}

function discardAndClose(): void {
  const request = closeRequest.value
  if (!request) return
  closeConfirmVisible.value = false
  window.api.resolveCloseRequest(request.requestId, 'proceed')
}

async function saveAndClose(): Promise<void> {
  const request = closeRequest.value
  if (!request || saveBeforeCloseBlocked.value) return
  closeSaving.value = true
  closeSaveError.value = ''
  store.setBusy(true)
  try {
    // 先兑现待执行的异步编辑（自动转调），否则它会在保存的 await 窗口里
    // 把批次重新标脏，导致 saveAllUnsavedBatches 报「保存期间又改了」。
    await flushPendingEdits()
    await workspacePersistence.saveAllUnsavedBatches(store, {
      mode: 'discard',
    })
    closeConfirmVisible.value = false
    window.api.resolveCloseRequest(request.requestId, 'proceed')
  } catch (error: unknown) {
    const action = { key: request.intent === 'relaunch' ? 'app.close.relaunchAction' : 'app.close.closeAction' }
    const item = notice('app.close.saveFailed', { action, detail: errorNotice(error) })
    closeSaveError.value = present(item)
    logStore.addError(item)
  } finally {
    store.setBusy(false)
    closeSaving.value = false
  }
}

async function selectTab(tab: AppTab): Promise<void> {
  if (tab === activeTab.value) return
  if (convertViewRef.value?.hasPendingMeasureEdit() && await convertViewRef.value.flushPendingEdits() === false) return
  if (activeTab.value === 'settings' && settings.draftDirty) {
    pendingNavigation.value = { kind: 'tab', tab }
    discardModalVisible.value = true
    return
  }
  activateTab(tab)
}

async function reviewPublication(diagnostic: SyntaxDiagnostic): Promise<void> {
  const batchId = store.currentBatchId
  const text = store.currentBatchJianpuText
  await selectTab('convert')
  await nextTick()
  if (activeTab.value !== 'convert' || store.currentBatchId !== batchId
      || store.currentBatchJianpuText !== text) return
  logOpen.value = true
  await convertViewRef.value?.selectSyntaxDiagnostic(diagnostic)
}

function activateTab(tab: AppTab): void {
  if (tab === 'settings') {
    if (activeTab.value !== 'settings') {
      previousWorkspaceTab.value = activeTab.value as WorkspaceTab
    }
  } else {
    previousWorkspaceTab.value = tab
  }
  activeTab.value = tab
}

function leaveSettings(): void {
  activateTab(previousWorkspaceTab.value)
}

watch(
  () => settings.pendingOpenSettings,
  (value) => {
    if (!value) return
    settings.pendingOpenSettings = false
    activateTab('settings')
  },
)

function continueEditingSettings(): void {
  const navigation = pendingNavigation.value
  pendingNavigation.value = null
  discardModalVisible.value = false
  if (navigation?.kind === 'close') {
    window.api.resolveCloseRequest(navigation.request.requestId, 'cancel')
  }
}

function discardSettingsChanges(): void {
  const navigation = pendingNavigation.value
  settings.discardDraft()
  pendingNavigation.value = null
  discardModalVisible.value = false
  if (!navigation) return
  if (navigation.kind === 'close') {
    processCloseRequest(navigation.request)
    return
  }
  activateTab(navigation.tab)
}

const naiveTheme = computed(() => (effectiveDark.value ? darkTheme : null))

const lightThemeOverrides: GlobalThemeOverrides = {
  common: {
    primaryColor: '#005fb8',
    primaryColorHover: '#0258a8',
    primaryColorPressed: '#034984',
    primaryColorSuppl: '#005fb8',
    inputColor: '#ffffff',
    actionColor: '#f8f8f8',
    borderColor: '#cecece',
    dividerColor: '#e5e5e5',
    textColor1: '#1f1f1f',
    textColor2: '#3b3b3b',
    textColor3: '#616161',
    placeholderColor: '#767676',
    borderRadius: '8px',
    borderRadiusSmall: '6px',
    fontFamily: "'Segoe UI Variable Text', 'PingFang SC', 'Microsoft YaHei', sans-serif",
  },
  Card: {
    borderRadius: '10px',
    color: '#ffffff',
    borderColor: '#e5e5e5',
    boxShadow: '0 1px 3px rgba(0,0,0,0.06)',
  },
  Input: {
    borderRadius: '8px',
    boxShadowFocus: '0 0 0 2px rgba(0,95,184,0.16)',
  },
  Button: {
    borderRadiusMedium: '8px',
    borderRadiusSmall: '6px',
  },
  Tag: {
    borderRadius: '6px',
  },
  Tabs: {
    tabTextColorLine: '#616161',
    tabTextColorActiveLine: '#1f1f1f',
    tabTextColorHoverLine: '#005fb8',
    barColor: '#005fb8',
  },
}

const darkThemeOverrides: GlobalThemeOverrides = {
  common: {
    primaryColor: '#75beff',
    primaryColorHover: '#9bceff',
    primaryColorPressed: '#5ca7e8',
    primaryColorSuppl: '#75beff',
    bodyColor: '#1f1f1f',
    cardColor: '#252525',
    modalColor: '#252525',
    popoverColor: '#252525',
    inputColor: '#313131',
    actionColor: '#2a2a2a',
    borderColor: '#454545',
    dividerColor: '#333333',
    textColor1: '#d4d4d4',
    textColor2: '#c0c0c0',
    textColor3: '#9d9d9d',
    placeholderColor: '#969696',
    borderRadius: '8px',
    borderRadiusSmall: '6px',
    fontFamily: "'Segoe UI Variable Text', 'PingFang SC', 'Microsoft YaHei', sans-serif",
  },
  Card: {
    borderRadius: '10px',
    borderColor: '#333333',
    boxShadow: '0 1px 3px rgba(0,0,0,0.2)',
  },
  Input: {
    borderRadius: '8px',
    boxShadowFocus: '0 0 0 2px rgba(117,190,255,0.18)',
  },
  Button: {
    borderRadiusMedium: '8px',
    borderRadiusSmall: '6px',
    colorPrimary: '#085e9e',
    colorHoverPrimary: '#1167a8',
    colorPressedPrimary: '#064d83',
    colorFocusPrimary: '#1167a8',
    colorDisabledPrimary: '#085e9e',
    borderPrimary: '1px solid #085e9e',
    borderHoverPrimary: '1px solid #1167a8',
    borderPressedPrimary: '1px solid #064d83',
    borderFocusPrimary: '1px solid #75beff',
    borderDisabledPrimary: '1px solid #085e9e',
    textColorPrimary: '#f0f0f0',
    textColorHoverPrimary: '#f0f0f0',
    textColorPressedPrimary: '#f0f0f0',
    textColorFocusPrimary: '#f0f0f0',
    textColorDisabledPrimary: '#f0f0f0',
  },
  Tag: {
    borderRadius: '6px',
  },
  Tabs: {
    tabTextColorLine: '#9d9d9d',
    tabTextColorActiveLine: '#d4d4d4',
    tabTextColorHoverLine: '#75beff',
    barColor: '#75beff',
  },
}

const themeOverrides = computed(() => (effectiveDark.value ? darkThemeOverrides : lightThemeOverrides))
</script>

<style>
*,
*::before,
*::after {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}

body {
  overflow: hidden;
  font-family: 'Segoe UI Variable Text', 'PingFang SC', 'Microsoft YaHei', sans-serif;
}

::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}

::-webkit-scrollbar-track {
  background: transparent;
}

::-webkit-scrollbar-thumb {
  background: rgba(0, 0, 0, 0.15);
  border-radius: 3px;
}

::-webkit-scrollbar-thumb:hover {
  background: rgba(0, 0, 0, 0.25);
}

.app-shell {
  height: 100vh;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  --bg-base: #ffffff;
  --bg-surface: #f3f3f3;
  --bg-elevated: #f8f8f8;
  --bg-sidebar: #1a1d23;
  --border: #e5e5e5;
  --border-light: #ededed;
  --text-primary: #1f1f1f;
  --text-secondary: #3b3b3b;
  --text-tertiary: #616161;
  --text-sidebar: #adb5bd;
  --text-sidebar-active: #ffffff;
  --accent: #005fb8;
  --accent-light: rgba(0, 95, 184, 0.09);
  --primary-color: var(--accent);
  --primary-color-hover: #0258a8;
  --danger: #fa5252;
  --success: #40c057;
  --warning: #fab005;
  --diagnostic-warning-accent: #ad6800;
  --diagnostic-warning-fill: rgb(207 143 30 / 12%);
  --diagnostic-error-accent: #c44545;
  --diagnostic-error-fill: rgb(196 69 69 / 10%);
  --radius-sm: 6px;
  --radius-md: 8px;
  --radius-lg: 10px;
}

.app-shell.theme-dark {
  color-scheme: dark;
  --bg-base: #1f1f1f;
  --bg-surface: #181818;
  --bg-elevated: #252525;
  --bg-sidebar: #181818;
  --border: #333333;
  --border-light: #292929;
  --text-primary: #d4d4d4;
  --text-secondary: #c0c0c0;
  --text-tertiary: #9d9d9d;
  --text-sidebar: #9d9d9d;
  --text-sidebar-active: #e0e0e0;
  --accent: #75beff;
  --accent-light: rgba(117, 190, 255, 0.12);
  --primary-color: #085e9e;
  --primary-color-hover: #1167a8;
  --score-preview-paper-level: 219;
  --score-preview-paper: rgb(var(--score-preview-paper-level) var(--score-preview-paper-level) var(--score-preview-paper-level));
  --danger: #ff6b6b;
  --success: #51cf66;
  --warning: #fcc419;
}

.app-shell.theme-dark ::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.12);
}

.app-shell.theme-dark ::-webkit-scrollbar-thumb:hover {
  background: rgba(255, 255, 255, 0.22);
}

.titlebar {
  height: 38px;
  display: flex;
  align-items: center;
  background: var(--bg-sidebar);
  color: #ced4da;
  font-size: 12px;
  -webkit-app-region: drag;
  app-region: drag;
  flex-shrink: 0;
  user-select: none;
  position: relative;
  z-index: 35;
}

.titlebar-left {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 0 12px;
  flex-shrink: 0;
}

.app-icon-img {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  object-fit: cover;
}

.app-icon-img--busy {
  animation: busy-breathe 1.8s ease-in-out infinite;
}

.app-title {
  margin-left: 6px;
  font-weight: 700;
  font-size: 16px;
  letter-spacing: 0.8px;
  text-transform: uppercase;
}

.theme-dark .app-title {
  color: var(--text-primary);
}

.titlebar-drag {
  flex: 1;
  height: 100%;
}

.titlebar-right {
  flex-shrink: 0;
  -webkit-app-region: no-drag;
  app-region: no-drag;
  display: flex;
  align-items: center;
}

.update-dot {
  width: 12px;
  height: 12px;
  margin-bottom: 6px;
  padding: 0;
  border: 0;
  border-radius: 50%;
  background: var(--text-tertiary);
  cursor: pointer;
  transition: background 0.2s ease, box-shadow 0.2s ease;
}

.update-dot:hover {
  box-shadow: 0 0 0 3px rgba(255, 255, 255, 0.08);
}

.update-dot--idle {
  background: var(--text-tertiary);
}

.update-dot--up-to-date {
  background: var(--success);
  box-shadow: 0 0 4px rgba(64, 192, 87, 0.5);
}

.update-dot--update-available {
  background: var(--warning);
  box-shadow: 0 0 6px rgba(250, 176, 5, 0.7);
  animation: update-pulse 1.6s ease-in-out infinite;
}

.update-dot--error {
  background: var(--danger);
  box-shadow: 0 0 4px rgba(250, 82, 82, 0.5);
}

@keyframes update-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}

.window-controls {
  display: flex;
  height: 38px;
}

.wc-btn {
  width: 46px;
  height: 38px;
  border: 0;
  background: transparent;
  color: #ced4da;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.12s ease;
}

.wc-btn:hover {
  background: rgba(255, 255, 255, 0.08);
  color: #fff;
}

.wc-close:hover {
  background: var(--danger);
  color: #fff;
}

.app-body {
  flex: 1;
  display: flex;
  min-height: 0;
  overflow: hidden;
}

.sidebar {
  width: 52px;
  background: var(--bg-sidebar);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  flex-shrink: 0;
  border-right: 1px solid rgba(255, 255, 255, 0.04);
  position: relative;
  z-index: 35;
}

.sidebar-nav {
  display: flex;
  flex-direction: column;
  padding: 8px 6px;
  gap: 2px;
}

.sidebar-footer {
  padding: 8px 6px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
}

.nav-btn {
  width: 40px;
  height: 40px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-sidebar);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
  font-size: 18px;
  position: relative;
}

.nav-btn:hover:not(.active) {
  background: rgba(255, 255, 255, 0.06);
}

.nav-btn:hover,
.nav-btn.active {
  color: var(--text-sidebar-active);
}

.nav-btn:focus-visible {
  outline: 1px solid var(--accent);
  outline-offset: -1px;
}

.nav-btn.active::before {
  content: '';
  position: absolute;
  inset-inline-start: -6px;
  top: 50%;
  transform: translateY(-50%);
  width: 2px;
  height: 65%;
  background: var(--accent);
}

.nav-btn svg {
  width: 20px;
  height: 20px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.main-area {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--bg-surface);
}

.main-content {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 20px 24px;
}

.main-content.panel-active {
  display: flex;
  overflow: hidden;
  padding: 0;
}

.main-content.workbench-active {
  overflow: hidden;
  padding: 0;
}

.main-content.recognition-active {
  padding: 0;
}

.discard-settings-modal {
  width: min(440px, calc(100vw - 48px));
}

.close-confirm-modal {
  width: min(440px, calc(100vw - 48px));
}

.discard-settings-copy {
  margin: 0;
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.7;
}

.discard-settings-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}

.close-confirm-copy,
.close-confirm-warning,
.close-confirm-error {
  margin: 0;
  font-size: 13px;
  line-height: 1.7;
}

.close-confirm-copy {
  color: var(--text-secondary);
}

.close-confirm-warning {
  margin-top: 8px;
  color: var(--warning);
}

.close-confirm-error {
  margin-top: 8px;
  color: var(--danger);
  overflow-wrap: anywhere;
}

.close-confirm-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  flex-wrap: wrap;
}

.log-drawer {
  flex-shrink: 0;
  border-top: 1px solid var(--border);
  background: var(--bg-elevated);
  max-height: 32px;
  overflow: hidden;
  transition: max-height 0.25s ease;
}

.log-drawer.open {
  max-height: 240px;
}

.workspace-log-drawer:not(.open) {
  max-height: 26px;
}

.log-toggle {
  display: flex;
  align-items: center;
  gap: 6px;
  width: 100%;
  height: 32px;
  padding: 0 16px;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 12px;
  cursor: pointer;
  transition: color 0.15s ease;
}

.log-toggle:hover {
  color: var(--text-secondary);
}

.workspace-log-drawer .log-toggle {
  height: 26px;
  padding-inline: 12px;
  font-size: 11px;
}

.log-drawer.open .log-toggle svg {
  transform: rotate(180deg);
}

.log-toggle svg {
  transition: transform 0.2s ease;
}

.log-badge {
  margin-left: 6px;
  background: var(--danger);
  color: #fff;
  font-size: 10px;
  font-weight: 600;
  padding: 1px 5px;
  border-radius: 9px;
  line-height: 1.3;
}

.log-version {
  margin-left: auto;
  font-size: 11px;
  color: var(--text-tertiary);
  opacity: 0.7;
}

.syntax-badge {
  background: var(--warning);
}

.log-body {
  height: 208px;
  overflow-y: auto;
  border-top: 1px solid var(--border-light);
}

.log-columns {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  height: 100%;
}

.log-column {
  min-width: 0;
  overflow: hidden;
}

.syntax-column {
  border-left: 1px solid var(--border-light);
}

.syntax-column .log-column-head {
  padding-right: 4px;
}

.syntax-summary {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 2px 10px;
}

.syntax-summary-count {
  display: inline-flex;
  align-items: center;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.5;
  padding: 2px 0;
}

.syntax-summary-count.error {
  color: var(--danger);
}

.syntax-summary-count.warning {
  color: var(--warning);
}

.syntax-summary-toggle {
  flex-shrink: 0;
  border: 0;
  background: transparent;
  padding: 2px 8px;
  border-radius: 4px;
  cursor: pointer;
  font-weight: 600;
  transition: background 0.15s ease;
}

.syntax-summary-toggle:hover:not(.muted) {
  background: var(--bg-hover, rgba(128, 128, 128, 0.12));
}

.syntax-summary-count.muted {
  opacity: 0.45;
}

.log-column-title {
  margin: 0;
  padding: 8px 16px 2px;
  color: var(--text-tertiary);
  font-size: 11px;
  font-weight: 600;
}

.log-column-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-right: 8px;
}

.log-column-head .log-column-title {
  padding-right: 0;
}

.log-clear-btn {
  flex-shrink: 0;
  border: 0;
  background: transparent;
  color: var(--text-tertiary);
  font-size: 11px;
  padding: 2px 8px;
  border-radius: 4px;
  cursor: pointer;
  transition: color 0.15s ease, background 0.15s ease;
}

.log-clear-btn:hover:not(:disabled) {
  color: var(--text-secondary);
  background: var(--bg-hover, rgba(128, 128, 128, 0.12));
}

.log-clear-btn:disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.log-column .log-panel {
  height: calc(100% - 28px);
  overflow-y: auto;
  padding: 4px 16px 8px;
}

.syntax-column :deep(.syntax-diagnostic-panel) {
  height: calc(100% - 28px);
}

@keyframes busy-breathe {
  0%, 100% {
    transform: scale(0.96);
    opacity: 0.8;
    box-shadow: 0 0 0 0 transparent;
  }
  50% {
    transform: scale(1.1);
    opacity: 1;
    box-shadow: 0 0 8px 1px color-mix(in srgb, var(--accent) 55%, transparent);
  }
}

@media (prefers-reduced-motion: reduce) {
  .app-icon-img--busy {
    animation: none;
    box-shadow: 0 0 0 2px var(--accent);
  }
}

@media (max-width: 768px) {
  .main-content {
    padding: 16px;
  }

  .log-body {
    height: 320px;
  }

  .log-drawer.open {
    max-height: 352px;
  }

  .log-columns {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(0, 1fr) minmax(0, 1fr);
  }

  .syntax-column {
    border-left: 0;
    border-top: 1px solid var(--border-light);
  }

  .sidebar {
    width: 44px;
  }

  .nav-btn {
    width: 32px;
    height: 36px;
  }
}
</style>
