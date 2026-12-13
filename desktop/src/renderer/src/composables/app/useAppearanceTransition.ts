import { inject, nextTick, provide, ref, watch, type InjectionKey, type Ref } from 'vue'
import { locale, type LocaleCode } from '../../i18n'

const settingsLanguage: InjectionKey<Readonly<Ref<LocaleCode>>> = Symbol('settingsLanguage')

export function useSettingsLocale() {
  return inject(settingsLanguage, locale)
}

/** 主题和设置页语言共用一次截图。草稿即时更新，只有显示值等到截图完成后再切换。 */
export function useAppearanceTransition(
  targetDark: Readonly<Ref<boolean>>,
  targetLanguage: Readonly<Ref<LocaleCode>>,
  editing: Readonly<Ref<boolean>>,
) {
  const dark = ref(targetDark.value)
  const language = ref(targetLanguage.value)
  provide(settingsLanguage, language)
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

  function apply() {
    dark.value = targetDark.value
    language.value = targetLanguage.value
  }

  watch([targetDark, targetLanguage], ([nextDark, nextLanguage], _, onCleanup) => {
    const themeChanged = nextDark !== dark.value
    if (!themeChanged && nextLanguage === language.value) return
    if ((!themeChanged && !editing.value) || document.hidden || reducedMotion.matches || !document.startViewTransition) {
      apply()
      return
    }

    const transition = document.startViewTransition({
      types: ['appearance'],
      update: async () => {
        apply()
        await nextTick()
      },
    })
    // 在首帧前切换会取消截图，浏览器此时会拒绝 ready。
    void transition.ready.catch((error: unknown) => {
      if (!(error instanceof DOMException && error.name === 'AbortError')) throw error
    })
    onCleanup(() => transition.skipTransition())
  })
  return dark
}
