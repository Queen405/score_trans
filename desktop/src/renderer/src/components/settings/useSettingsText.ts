import { locale, translateFor } from '../../i18n'
import { useSettingsStore } from '../../stores/settings'

// Preview the draft language in this page only. Saving still updates the app through setLocale.
export function useSettingsText() {
  const settings = useSettingsStore()
  return (key: string, vars?: Parameters<typeof translateFor>[2]) => translateFor(
    settings.draftReady ? settings.draft.locale : locale.value,
    key, vars,
  )
}
