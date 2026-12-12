import { notice, errorNotice } from '../../i18n/notice'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { t, present } from '../../i18n'
import { useWorkspaceStore } from '../../stores/workspace'
import { useLogStore } from '../../stores/log'
import { useSettingsStore } from '../../stores/settings'
import { historyApi } from '../../api/history'
import { notifyHistoryUpdated } from '../../utils/historyEvents'
import { createWorkspacePersistence } from '../../utils/workspacePersistence'
import type ConvertView from '../../views/ConvertView.vue'
import type { Ref } from 'vue'

interface AppNavigationOptions {
  convertViewRef: Ref<InstanceType<typeof ConvertView> | null>
}

type AppTab = 'recognize' | 'convert' | 'syntax' | 'settings'
type WorkspaceTab = Exclude<AppTab, 'settings'>
type PendingNavigation =
  | { kind: 'tab'; tab: AppTab }
  | { kind: 'close'; request: CloseRequest }
interface CloseRequest {
  requestId: number
  intent: 'close' | 'relaunch'
}

/** 切页和退出共用设置草稿确认。窗口关闭还需要等待工作区保存。 */
export function useAppNavigation({ convertViewRef }: AppNavigationOptions) {
  const store = useWorkspaceStore()
  const settings = useSettingsStore()
  const logStore = useLogStore()

  const workspacePersistence = createWorkspacePersistence(historyApi, notifyHistoryUpdated)

  const activeTab = ref<AppTab>('recognize')
  const previousWorkspaceTab = ref<WorkspaceTab>('recognize')
  const discardModalVisible = ref(false)
  const pendingNavigation = ref<PendingNavigation | null>(null)
  const closeRequest = ref<CloseRequest | null>(null)

  async function flushPendingEdits(): Promise<void> {
    if (await convertViewRef.value?.flushPendingEdits('persist') === false) {
      throw new Error(t('convert.editor.measurePreviewFailed'))
    }
  }

  const closeConfirmVisible = ref(false)
  const closeSaving = ref(false)
  const closeSaveError = ref('')
  let removeCloseRequestedListener: (() => void) | null = null

  const hasActiveTasks = computed(() => store.isBusy || store.backgroundTaskCount > 0)
  const saveBeforeCloseBlocked = computed(() => !closeSaving.value && hasActiveTasks.value)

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
    if (!request || closeSaving.value || saveBeforeCloseBlocked.value) return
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

  onMounted(() => {
    removeCloseRequestedListener = window.api.onCloseRequested(handleCloseRequested)
    void window.api.notifyCloseListenerReady()
  })
  onUnmounted(() => {
    removeCloseRequestedListener?.()
  })

  return {
    activeTab, discardModalVisible, closeRequest, closeConfirmVisible, closeSaving,
    closeSaveError, hasActiveTasks, saveBeforeCloseBlocked, cancelCloseRequest,
    discardAndClose, saveAndClose, selectTab, leaveSettings, continueEditingSettings,
    discardSettingsChanges,
  }
}
