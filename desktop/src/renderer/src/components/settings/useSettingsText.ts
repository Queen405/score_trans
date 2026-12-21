import { translateFor } from '../../i18n'
import { useSettingsLocale } from '../../composables/app/useAppearanceTransition'

export function useSettingsTranslation() {
  const language = useSettingsLocale()
  const t = (key: string, vars?: Parameters<typeof translateFor>[2]) => translateFor(language.value, key, vars)
  return { language, t }
}

export function useSettingsText() {
  return useSettingsTranslation().t
}
