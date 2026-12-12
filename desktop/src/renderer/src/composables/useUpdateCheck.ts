import { computed, onMounted, ref } from 'vue'
import { t } from '../i18n'

/** 更新检查与应用启动互不阻塞。只打开当前平台存在的安装包。 */
export function useUpdateCheck() {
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

  return { appVersion, updateState, updateTitle, performUpdateCheck, onUpdateDotClick }
}
