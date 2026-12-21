<template>
  <n-config-provider
    :theme="naiveTheme"
    :theme-overrides="themeOverrides"
    :locale="naiveLocale"
    :date-locale="naiveDateLocale"
  >
    <n-message-provider>
      <n-dialog-provider>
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
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>

<script setup lang="ts">
import SyntaxDiagnosticPanel from './components/SyntaxDiagnosticPanel.vue'
import LogPanel from './components/LogPanel.vue'
import AiAssistant from './components/AiAssistant.vue'
import SettingsView from './views/SettingsView.vue'
import SyntaxView from './views/SyntaxView.vue'
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { t, naiveDateLocale, naiveLocale } from './i18n'
import { useWorkspaceStore } from './stores/workspace'
import { useLogStore } from './stores/log'
import { useSyntaxDiagnosticsStore } from './stores/syntaxDiagnostics'
import type { SyntaxDiagnostic } from './models/types'
import RecognizeView from './views/RecognizeView.vue'
import ConvertView from './views/ConvertView.vue'
import ApiKeyMissingDialog from './components/ApiKeyMissingDialog.vue'
import { NButton, NConfigProvider, NDialogProvider, NMessageProvider, NModal } from 'naive-ui'
import { useUpdateCheck } from './composables/useUpdateCheck'
import { useAppTheme } from './composables/app/useAppTheme'
import { useWindowControls } from './composables/app/useWindowControls'
import { useAppNavigation } from './composables/app/useAppNavigation'

const store = useWorkspaceStore()
const logStore = useLogStore()
const syntaxStore = useSyntaxDiagnosticsStore()
const convertViewRef = ref<InstanceType<typeof ConvertView> | null>(null)
const recognizeViewRef = ref<InstanceType<typeof RecognizeView> | null>(null)
const {
  activeTab, discardModalVisible, closeRequest, closeConfirmVisible, closeSaving,
  closeSaveError, hasActiveTasks, saveBeforeCloseBlocked, cancelCloseRequest,
  discardAndClose, saveAndClose, selectTab, leaveSettings, continueEditingSettings,
  discardSettingsChanges,
} = useAppNavigation({ convertViewRef })

const logOpen = ref(false)
const { effectiveDark, naiveTheme, themeOverrides } = useAppTheme(activeTab)

const { isMaximized, minimizeWindow, toggleMaximizeWindow, closeWindow } = useWindowControls()

let updateCheckTimer: ReturnType<typeof setTimeout> | null = null
const { appVersion, updateState, updateTitle, performUpdateCheck, onUpdateDotClick } = useUpdateCheck()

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

onMounted(() => {
  updateCheckTimer = setTimeout(() => {
    updateCheckTimer = null
    void performUpdateCheck()
  }, 5000)
})

onUnmounted(() => {
  if (updateCheckTimer) {
    clearTimeout(updateCheckTimer)
    updateCheckTimer = null
  }
})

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
</script>

<style src="./styles/App.css"></style>
