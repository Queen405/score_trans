import { useDialog, useMessage } from 'naive-ui'
import type { DirectoryChoice, DirectoryField } from '../../../../shared/ipc'
import { normalizePath } from '../../stores/settingsDraft'
import { useSettingsStore } from '../../stores/settings'
import { useSettingsText } from './useSettingsText'

const invalid = { dataDir: 'invalidData', cacheDir: 'invalidCache', outputDir: 'invalidExport' }

function describe(field: 'dataDir' | 'cacheDir', choice: DirectoryChoice, t: ReturnType<typeof useSettingsText>) {
  const existing = choice.mode === 'existing'
  const data = field === 'dataDir'
  const title = data ? (existing ? 'openData' : 'copyData') : (existing ? 'openCache' : 'copyCache')
  const body = data ? (existing ? 'useDataBody' : 'copyDataBody') : (existing ? 'useCacheBody' : 'copyCacheBody')
  let content = t('settings.storage.' + body, { path: choice.path })
  if (data && existing) {
    content += ' ' + (choice.cacheDir
      ? t('settings.storage.paired', { cache: choice.cacheDir })
      : t('settings.storage.unpaired'))
  }
  return { title: t('settings.storage.' + title), content }
}

export function useDirectoryChoice() {
  const settings = useSettingsStore()
  const t = useSettingsText()
  const message = useMessage()
  const dialog = useDialog()

  return async function choose(field: DirectoryField, path: string | null) {
    try {
      const choice = await window.api.inspectStoragePath(field, path)
      if (choice.mode === 'invalid') {
        message.error(t('settings.storage.' + invalid[field]))
        return
      }
      if (field === 'outputDir') {
        settings.draft.outputDir = choice.path
        message.info(t('settings.storage.exportHint'))
        return
      }
      if (choice.mode !== 'active') {
        const ok = await new Promise<boolean>(resolve => dialog.warning({
          ...describe(field, choice, t),
          positiveText: t('settings.storage.confirm'),
          negativeText: t('common.action.cancel'),
          onPositiveClick: () => resolve(true),
          onAfterLeave: () => resolve(false),
        }))
        if (!ok) return
      }
      settings.rememberDirectory(field, choice.path, choice.mode === 'existing')
      settings.draft[field] = choice.path
      if (choice.cacheDir) {
        settings.rememberDirectory('cacheDir', choice.cacheDir, normalizePath(settings.activeCacheDir) !== normalizePath(choice.cacheDir))
        settings.draft.cacheDir = choice.cacheDir
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : String(error))
    }
  }
}
