import { reactive } from 'vue'
import { requireData } from '../api/client'
import { settingsApi } from '../api/settings'
import {
  emptyProviderDetails, errorMessage, providerDetailsFromResponse, providerKinds, providerQuery,
  type ProviderDraftDetails, type ProviderKind, type SettingsDraft,
} from './settingsDraft'

function createProviderState() {
  const draftProviderDetails = reactive<Record<ProviderKind, ProviderDraftDetails>>({
    ocr: emptyProviderDetails(),
    ai: emptyProviderDetails(),
    assistant: emptyProviderDetails(),
  })
  const providerDetailLoading = reactive<Record<ProviderKind, boolean>>({
    ocr: false,
    ai: false,
    assistant: false,
  })
  const providerDetailError = reactive<Record<ProviderKind, string | null>>({
    ocr: null,
    ai: null,
    assistant: null,
  })
  const providerLoadVersion: Record<ProviderKind, number> = {
    ocr: 0,
    ai: 0,
    assistant: 0,
  }

  return { draftProviderDetails, providerDetailLoading, providerDetailError, providerLoadVersion }
}

type ProviderState = ReturnType<typeof createProviderState>

function useProviderLoader(draft: SettingsDraft, state: ProviderState, keyEdits: Map<string, string>) {
  const { draftProviderDetails, providerDetailLoading, providerDetailError, providerLoadVersion } = state
  return async function loadDraftProviderDetails(kind: ProviderKind): Promise<void> {
    const provider = draft.providers[kind].provider
    const version = providerLoadVersion[kind] + 1
    providerLoadVersion[kind] = version
    draft.providers[kind].apiKey = ''
    Object.assign(draftProviderDetails[kind], emptyProviderDetails(), { provider })
    providerDetailLoading[kind] = true
    providerDetailError[kind] = null

    try {
      const data = await requireData(settingsApi.get(providerQuery(kind, provider)))
      if (
        providerLoadVersion[kind] !== version ||
        draft.providers[kind].provider !== provider
      ) {
        return
      }
      const details = providerDetailsFromResponse(kind, provider, data)
      Object.assign(draftProviderDetails[kind], details)
      draft.providers[kind].apiKey = keyEdits.get(provider) ?? details.apiKey
    } catch (error: unknown) {
      if (providerLoadVersion[kind] !== version) return
      providerDetailError[kind] = errorMessage(error)
      throw error
    } finally {
      if (providerLoadVersion[kind] === version) {
        providerDetailLoading[kind] = false
      }
    }
  }
}

export function useProviderDrafts(draft: SettingsDraft) {
  const state = createProviderState()
  const { draftProviderDetails, providerDetailLoading, providerDetailError, providerLoadVersion } = state
  // Edits (including explicit removals) live only until save or discard.
  const keyEdits = new Map<string, string>()

  function resetProviderDrafts(savedProviders: Record<ProviderKind, ProviderDraftDetails>) {
    keyEdits.clear()
    for (const kind of providerKinds) {
      providerLoadVersion[kind]++
      providerDetailLoading[kind] = false
      Object.assign(draftProviderDetails[kind], savedProviders[kind])
      providerDetailError[kind] = null
    }
  }

  // A profile ID names one key, even when multiple services select it.
  function sharedProviderKinds(kind: ProviderKind): ProviderKind[] {
    const id = draft.providers[kind].provider
    return providerKinds.filter(other => draft.providers[other].provider === id)
  }

  function setDraftApiKey(kind: ProviderKind, value: string): void {
    const id = draft.providers[kind].provider
    if (value === draftProviderDetails[kind].apiKey) keyEdits.delete(id)
    else keyEdits.set(id, value)
    for (const other of sharedProviderKinds(kind)) {
      if (!providerDetailLoading[other]) draft.providers[other].apiKey = value
    }
  }

  return {
    draftProviderDetails, providerDetailLoading, providerDetailError, resetProviderDrafts,
    sharedProviderKinds, setDraftApiKey, loadDraftProviderDetails: useProviderLoader(draft, state, keyEdits),
  }
}
