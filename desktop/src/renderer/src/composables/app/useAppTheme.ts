import { computed, nextTick, onMounted, onUnmounted, ref, watch, type Ref } from 'vue'
import type { GlobalThemeOverrides } from 'naive-ui'
import { useSettingsStore } from '../../stores/settings'
import { darkTheme } from 'naive-ui'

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

/** 保留旧配色直到浏览器完成截图，快速切换时只应用最新的选择。 */
function useDisplayedTheme(target: Readonly<Ref<boolean>>) {
  const displayed = ref(target.value)
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')

  watch(target, (dark, _, onCleanup) => {
    if (dark === displayed.value) return
    if (document.hidden || reducedMotion.matches || !document.startViewTransition) {
      displayed.value = dark
      return
    }

    const transition = document.startViewTransition({
      types: ['theme'],
      update: async () => {
        displayed.value = target.value
        await nextTick()
      },
    })
    // 在首帧前切换会取消截图，浏览器此时会拒绝 ready。
    void transition.ready.catch((error: unknown) => {
      if (!(error instanceof DOMException && error.name === 'AbortError')) throw error
    })
    onCleanup(() => transition.skipTransition())
  })
  return displayed
}

/** 让系统配色的监听和应用主题共享同一生命周期。 */
export function useAppTheme(activeTab: Readonly<Ref<string>>) {
  const settings = useSettingsStore()

  const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)')
  const systemPrefersDark = ref(mediaQuery.matches)

  const targetDark = computed(() => {
    const mode = activeTab.value === 'settings' && settings.draftReady
      ? settings.draft.themeMode
      : settings.themeMode
    if (mode === 'system') return systemPrefersDark.value
    return mode === 'dark'
  })

  function handleThemeChange(event: MediaQueryListEvent): void {
    systemPrefersDark.value = event.matches
  }

  const effectiveDark = useDisplayedTheme(targetDark)
  const naiveTheme = computed(() => (effectiveDark.value ? darkTheme : null))

  const themeOverrides = computed(() => (effectiveDark.value ? darkThemeOverrides : lightThemeOverrides))

  onMounted(() => {
    mediaQuery.addEventListener('change', handleThemeChange)
  })
  onUnmounted(() => {
    mediaQuery.removeEventListener('change', handleThemeChange)
  })

  return { effectiveDark, naiveTheme, themeOverrides }
}
