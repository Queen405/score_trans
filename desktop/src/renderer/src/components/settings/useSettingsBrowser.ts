import { engineState, selectedEngine } from '../../stores/engineState'
import { computed, ref, watch } from 'vue'
import { useMessage } from 'naive-ui'
import { useSettingsStore } from '../../stores/settings'
import type { ProviderKind, SettingsDraft } from '../../stores/settingsDraft'
import { useLogStore } from '../../stores/log'
import { present } from '../../i18n'
import { errorNotice, notice } from '../../i18n/notice'
import {
  englishProviderName, isLayoutField, providerKinds, settingsGroups, visibleSettings,
  type EngineTab, type SettingId, type SettingsCategory, type SettingsGroup,
} from './settingsCatalog'
import { useSettingsText } from './useSettingsText'

function engineGroup(group: SettingsGroup) {
  const fields = group.fields.filter(({ id }) => {
    if (id === 'javaHome' || id === 'audiverisPath') return !engineState.value.installed
    return true
  })
  return { ...group, fields }
}

type Settings = ReturnType<typeof useSettingsStore>

function useGroupSearch(settings: Settings) {
  const category = ref<SettingsCategory>('services')
  const chosen = ref<EngineTab>()
  const engineTab = computed<EngineTab>({
    get: () => chosen.value ?? (selectedEngine.value === 'audiveris' ? 'audiveris' : 'copista'),
    set: value => { chosen.value = value },
  })
  const query = ref('')
  const search = computed(() => query.value.trim().toLowerCase())
  const collapsed = ref(new Set<string>())
  const matching = computed(() => {
    const { audiverisPath, javaHome, dataDir, cacheDir, outputDir } = settings.draft
    return visibleSettings(category.value, search.value, kind => [
      settings.draftProviderDetails[kind].model,
      ...settings.providerOptions[kind].flatMap(item => [item.label, englishProviderName(item)]),
    ], { audiverisPath, javaHome, dataDir, cacheDir, outputDir })
      .filter(group => search.value || !group.engineTab || group.engineTab === engineTab.value)
      .map(engineGroup)
      .filter(group => group.fields.length)
  })
  const matches = computed(() => new Map(matching.value.map(g => [g.title, new Set(g.fields.map(f => f.id))])))
  const allCollapsed = computed(() => matching.value.every(g => collapsed.value.has(g.title)))

  function fold(title?: string) {
    const keys = collapsed.value
    if (title) {
      if (!keys.delete(title)) keys.add(title)
    } else if (allCollapsed.value) {
      for (const group of matching.value) keys.delete(group.title)
    } else {
      for (const group of matching.value) keys.add(group.title)
    }
  }

  watch(search, () => collapsed.value.clear())
  return { category, engineTab, query, search, matches, collapsed, allCollapsed, fold }
}

function useFieldValidation(settings: Settings) {
  const issues = ref(new Map<SettingId, string>())
  const revision = ref<Partial<Record<SettingId, number>>>({})
  watch(() => settings.draft.copistaCandidates, enabled => {
    if (!enabled) issues.value.delete('copistaCandidates')
  })
  watch(() => [settings.draft.copistaConfidence, settings.draft.copistaCandidateFloor], ([upper, lower]) => {
    if (lower >= upper) settings.draft.copistaCandidateFloor = upper - 0.1
  })

  watch(() => settings.draftBaseline, () => {
    issues.value.clear()
    revision.value = {}
  })

  function setInvalid(id: SettingId, issue: string) {
    if (issue) issues.value.set(id, issue)
    else issues.value.delete(id)
  }

  const canSave = computed(() => settings.draftDirty && !settings.saving && !issues.value.size &&
    !providerKinds.some(kind => settings.providerDetailLoading[kind] || settings.providerDetailError[kind]))

  function clearIssue(field: SettingId) {
    if (issues.value.delete(field)) revision.value[field] = (revision.value[field] ?? 0) + 1
  }

  return { issues, revision, setInvalid, clearIssue, canSave }
}

function useDraftChanges(settings: Settings) {
  const layout = computed({
    get: () => settings.draft.layout,
    set: value => { settings.draft.layout = { ...value } },
  })
  const savedLayout = computed(() => (settings.draftBaseline ?? settings.draft).layout)

  function modified(group: SettingsGroup, field: SettingId) {
    const saved = settings.draftBaseline
    if (!saved) return false
    const draft = settings.draft
    const kind = group.provider
    if (isLayoutField(field)) return layout.value[field] !== savedLayout.value[field]
    switch (field) {
      case 'copistaCandidates':
        return saved[field] !== draft[field] || saved.copistaCandidateFloor !== draft.copistaCandidateFloor
      case 'provider': return !!kind && saved.providers[kind].provider !== draft.providers[kind].provider
      case 'apiKey': return !!kind && draft.providers[kind].apiKey !== settings.draftProviderDetails[kind].apiKey
      case 'model':
      case 'cacheUsage': return false
      default: return saved[field] !== draft[field]
    }
  }

  const changes = computed(() => {
    const counts = new Map<SettingsCategory, number>()
    let total = 0
    for (const group of settingsGroups) {
      for (const field of group.fields) {
        if (modified(group, field.id)) {
          total++
          counts.set(group.category, (counts.get(group.category) ?? 0) + 1)
        }
      }
    }
    return { total, counts }
  })

  return { layout, savedLayout, modified, changes }
}

function useProviderControls(settings: Settings) {
  const t = useSettingsText()
  const message = useMessage()
  const log = useLogStore()
  async function restoreProvider(kind: ProviderKind, saved: SettingsDraft) {
    settings.draft.providers[kind].provider = saved.providers[kind].provider
    try {
      await settings.loadDraftProviderDetails(kind)
    } catch (error) {
      const text = errorNotice(error)
      log.addError(notice('settings.service.loadFailed', { text }))
      message.error(present(text))
    }
  }

  function providerStatus(kind: ProviderKind) {
    if (settings.providerDetailLoading[kind]) return { tone: 'loading', label: t('settings.service.statusLoading') }
    if (settings.providerDetailError[kind]) return { tone: 'error', label: t('settings.service.statusError') }
    const details = settings.draftProviderDetails[kind]
    const draft = settings.draft.providers[kind]
    if (draft.provider !== settings.draftBaseline?.providers[kind].provider || draft.apiKey !== details.apiKey) {
      return { tone: 'pending', label: t('settings.service.statusPending') }
    }
    return details.apiKeySet
      ? { tone: 'saved', label: t('settings.service.statusSaved') }
      : { tone: 'empty', label: t('settings.service.statusEmpty') }
  }

  return { restoreProvider, providerStatus }
}

export function useSettingsBrowser() {
  const settings = useSettingsStore()
  const search = useGroupSearch(settings)
  const { clearIssue, ...validation } = useFieldValidation(settings)
  const { layout, savedLayout, modified, changes } = useDraftChanges(settings)
  const { restoreProvider, providerStatus } = useProviderControls(settings)

  function restore<K extends keyof SettingsDraft>(field: K, saved: SettingsDraft) {
    settings.draft[field] = saved[field]
  }

  async function reset(group: SettingsGroup, field: SettingId) {
    const saved = settings.draftBaseline
    if (!saved) return
    clearIssue(field)
    if (isLayoutField(field)) {
      const next = { ...layout.value, [field]: savedLayout.value[field] }
      // 未指定的绝对间距由比例换算。撤销时也要恢复字段是否存在。
      if (!(field in savedLayout.value)) Reflect.deleteProperty(next, field)
      layout.value = next
      return
    }
    const kind = group.provider
    switch (field) {
      case 'copistaCandidates':
        restore(field, saved)
        restore('copistaCandidateFloor', saved)
        break
      case 'provider':
        if (kind) await restoreProvider(kind, saved)
        break
      case 'apiKey':
        if (kind) settings.setDraftApiKey(kind, settings.draftProviderDetails[kind].apiKey)
        break
      case 'model':
      case 'cacheUsage': break
      default: restore(field, saved)
    }
  }

  return { ...search, ...validation, layout, changes, reset, modified, providerStatus }
}
